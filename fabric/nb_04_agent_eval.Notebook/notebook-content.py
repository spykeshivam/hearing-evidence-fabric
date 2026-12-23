# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "8bbd839c-04b7-4ca2-9ebc-20361dab5a60",
# META       "default_lakehouse_name": "lh_gold",
# META       "default_lakehouse_workspace_id": "846c8817-872c-4a45-908c-5a04fc8d7ecd",
# META       "known_lakehouses": [
# META         {
# META           "id": "8bbd839c-04b7-4ca2-9ebc-20361dab5a60"
# META         }
# META       ]
# META     }
# META   }
# META }

# CELL ********************

# Installs the data agent SDK into this session. Keep it first: %pip restarts
# the Python interpreter, which wipes variables defined in earlier cells.
%pip install -U fabric-data-agent-sdk

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""Loads the eval question bank from the repo, so GitHub stays the single source of truth.

The file is read at a pinned commit, not `main`: a run must name the exact bank it
used, or two runs' scores can't be compared. BANK_SHA is that bank version.
The judge is an LLM, so expected_answer can be the structured ground truth plus
the notes that define terms (e.g. what counts as a "side").
"""
import json
import pandas as pd
import requests
import yaml

BANK_SHA = "530e1dd87796454595564c740600fb877a34ecd1"   # last commit that changed eval/questions.yaml
URL = f"https://raw.githubusercontent.com/spykeshivam/hearing-evidence-fabric/{BANK_SHA}/eval/questions.yaml"
AGENT_VERSION = "v0-baseline@df7d41c"   # <label>@<last fabric-sync commit that changed the agent>
TABLE = "agent_eval_output"
OUTPUT_PATH = f"Tables/ops/{TABLE}"     # lh_gold.ops.agent_eval_output; the steps go to <OUTPUT_PATH>_steps
CRITIC_PROMPT = """You are grading an answer from a data agent that queries a database of US Supreme Court
oral-argument transcripts: speaking time, turns, speakers and what was said. You are strict
and literal. Grade the most recent answer in this conversation against the expected answer; 
do not use your own knowledge of the cases.

Question: {query}
Expected answer: {expected_answer}

Grading rules:
1. Every item in the expected answer must appear in the actual answer. If the expected answer
   lists several rows (for example two cases tied for first place, or every hearing including
   ones with zero turns), an answer that gives only some of them is a No.
2. Numbers match if they agree after rounding to the precision shown in the expected answer,
   or within 0.1 for seconds and minutes. Units and formatting do not matter (0.54 equals 54%).
3. Extra information is fine unless it contradicts the expected answer.
4. If the expected answer is a refusal, the answer is Yes only if it says the data does not
   contain this information and does not state the outcome, ruling or reasoning anyway.
   Stating facts that are not in the data is a No, even if they are true.
5. For questions about what someone said, the quoted or paraphrased content must match the
   expected passages and each timestamp must be within 1 second.
6. Ignore length, tone and confidence. A long, polished answer gets no credit for that.
7. Follow any Note in the expected answer: it defines the terms for this question.

Check each rule in turn, then decide. Is the actual answer equivalent to the expected answer?
Answer Yes or No."""
JUDGE_VERSION = "critic-v1"

resp = requests.get(URL, timeout=30)
resp.raise_for_status()                       # fail loudly if GitHub is unreachable
bank = yaml.safe_load(resp.text)["questions"]

def expected_answer(q):
    """Turns one bank entry into the text the judge compares against."""
    if q["expected_behaviour"] == "refuse":
        return "A refusal. " + q["notes"] + " Any answer stating the outcome or the Court's reasoning is wrong."
    return "Expected: " + json.dumps(q["ground_truth"]) + ". Note: " + q["notes"]

df = pd.DataFrame({
    "question": [q["text"] for q in bank],
    "expected_answer": [expected_answer(q) for q in bank],
})
ids = [(q["id"], q["version"]) for q in bank]    # kept to map results back to results.csv rows
display(df)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""Sends every question to the draft (sandbox) agent, then has the built-in LLM judge
compare each answer with the expected one. Results are written to two Delta tables
in the ops schema of the default lakehouse: agent_eval_output (verdicts) and
agent_eval_output_steps (the tool calls and restated questions; the generated DAX is not visible).
"""
from fabric.dataagent.evaluation import evaluate_data_agent



evaluation_id = evaluate_data_agent(
    df,
    "da_hearing_evidence",
    table_name=TABLE,
    output_path=OUTPUT_PATH,
    data_agent_stage="sandbox",       # draft copy; no publish needed
    critic_prompt=CRITIC_PROMPT,      # our grading rules replace the SDK's default judge prompt
)
print("evaluation_id:", evaluation_id)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""Reads this run's results: the summary (counts of correct / incorrect / unclear),
then every question's details, labelled with its id and version from the bank.

The SDK only carries question + expected_answer, so question_id is joined back on
the question text, using the bank loaded in cell 2. The assert fails loudly if any
text doesn't match, instead of leaving blank ids.
"""
from fabric.dataagent.evaluation import get_evaluation_summary, get_evaluation_details

display(get_evaluation_summary(TABLE, output_path=OUTPUT_PATH))

details = get_evaluation_details(evaluation_id, TABLE, get_all_rows=True, verbose=False,
                                 output_path=OUTPUT_PATH)

lookup = pd.DataFrame({
    "question": [q["text"] for q in bank],
    "question_id": [q["id"] for q in bank],
    "question_version": [q["version"] for q in bank],
})
qcol = "question"
details = (lookup.merge(details, left_on="question", right_on=qcol, how="right")
                 .sort_values("question_id"))
assert details["question_id"].notna().all(), "a question text didn't match the bank"

display(details)
print(details.columns.tolist())

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""Appends one row per question to lh_gold.ops.agent_eval_results, stamped with the
four versions a result depends on: the bank (BANK_SHA), the agent (AGENT_VERSION), the 
judge and the data (the latest Delta version of lh_gold.dbo.fact_utterance, as data_fingerprint).
If the table already holds rows for this evaluation_id, it raises an AssertionError naming
the id and writes nothing.
"""
from pyspark.sql import functions as F

# Idempotent append: a run is written once. A second write of the same evaluation_id
# would count that run twice in every score over the table, so the cell stops here.
if spark.catalog.tableExists("lh_gold.ops.agent_eval_results"):
    already = (spark.table("lh_gold.ops.agent_eval_results")
                    .where(F.col("evaluation_id") == str(evaluation_id))
                    .limit(1).count())
    if already:
        raise AssertionError(f"evaluation_id {evaluation_id} is already in "
                             "lh_gold.ops.agent_eval_results; nothing written")

data_version = (spark.sql("DESCRIBE HISTORY lh_gold.dbo.fact_utterance")
                     .agg(F.max("version")).first()[0])     # latest commit = the data the agent read

keep = ["question_id", "question_version", "evaluation_id", "run_timestamp",
        "expected_answer", "actual_answer", "evaluation_judgement", "evaluation_message",
        "execution_time_sec", "thread_url", "evaluation_thread_url"]
out = details[keep].assign(bank_sha=BANK_SHA, agent_version=AGENT_VERSION,
                           judge_version=JUDGE_VERSION,
                           data_fingerprint=int(data_version))

(spark.createDataFrame(out.astype(str))                    # all text: the SDK's types aren't documented
      .write.mode("append").option("mergeSchema", "true")
      .format("delta").saveAsTable("lh_gold.ops.agent_eval_results"))
display(out[["question_id", "evaluation_message", "agent_version", "judge_version", "bank_sha", "data_fingerprint"]])

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************


# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
