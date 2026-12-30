# Decisions

Running log of choices made on this project and what we measured or observed as a
result. Add an entry whenever a non-obvious call is made on the code, data, or
process, so we can trace back *why* when something breaks later. Newest entries on
top.

Template:

```
## YYYY-MM-DD: <short title>

**Decision:** what we chose to do.

**Why:** the reasoning / constraint that drove it.

**Alternatives considered:** what else we looked at, and why not.

**Result:** (fill in later) what actually happened once this shipped.
```

---

## 2026-12-30: Agent instructions, clearer questions and a shorter judge prompt (issues #92, #88, #91)

**Decision:** Before the eval on more hearings:

- `da_hearing_evidence` gets agent instructions (answer only from the data, refuse outcomes,
  name ties, state coverage) and data source instructions (what `side` and `role` hold, which
  measure to use, keep ties at the cut-off).
- Two questions (Q8 and Q10) get a version 2 that states the rule its answer key uses.
- The judge prompt becomes `critic-v2`, and the expected answer leaves out transcript text.
- `nb_04_agent_eval` runs each `ground_truth_dax` at the start of a run and grades against the
  result. It also records the SDK version.

**Why:** Six graded runs show faults in all three parts (`docs/agent_eval.md`, section 4). The
query rules sit in the data source instructions because Microsoft's page on
[semantic model sources](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-semantic-model)
(updated 2026-12-11) says those guide the DAX step; the feature is in preview. An
[older page](https://learn.microsoft.com/en-us/fabric/data-science/semantic-model-best-practices)
says semantic models do not support them and points to Prep data for AI. Reading the ground
truth at run time keeps the answer key in step with the data (issue #80, item 9).

**Alternatives considered:** Example queries on the agent; rejected because the agent runs a
matching example as written, so examples close to the bank would answer the test for it.
Prep data for AI; rejected because the data source instructions are versioned with the agent.
Changing one part at a time; it would show what each change does, at three runs per part.

**Result:** Not yet run in Fabric.

---

## 2026-12-30: Silver removes repeated participants that agree

**Decision:** `nb_02_silver` removes a repeated participant when the entries agree on `docket`,
`speaker_id`, `role`, `side` and `is_amicus`, and prints who was removed. Repeats that disagree
stay, and `participant_listed_once_per_case` stops the run on them.

**Why:** Oyez lists Ginger D. Anders twice in 10-1219. Both descriptions name the petitioner, so
either entry gives the same row in gold. Bronze keeps both entries as Oyez sent them, so the
file still matches its hash. The comparison leaves out `role_description`, which stays in silver
for audit.

**Alternatives considered:** Editing the source file, which breaks the link to what Oyez
published. Holding the hearing back, which loses a valid hearing. Logging the repeat as a
warning, which takes a second check.

**Result:** Not yet run in Fabric.

---

## 2026-12-30: The data agent reads the star schema only

**Decision:** `da_hearing_evidence` has the fact and the three dimensions selected, and
`gold_evidence_index` unselected. The index stays in gold and in the model for search and for
`evidence_hash`.

**Why:** With one place for the text, the agent has one path to an answer, and it can filter
quotes by speaker, side, term and hearing.

**Result:** Not yet run in Fabric. In the question bank, the ground-truth DAX of Q14 and Q15
reads `gold_evidence_index`, which stays in the model.

---

## 2026-12-30: `fact_utterance` holds the transcript text and the audio link

**Decision:** `nb_03_gold` writes each turn's `text` and `audio_link` as columns of
`fact_utterance`. `base` builds `audio_link` once, from the hearing's `mp3_url` and the second
the turn starts, and both `fact_utterance` and `gold_evidence_index` select it.

**Why:** Both have the fact's grain, one value per speaker turn. On the fact they can be
filtered and grouped through `dim_speaker`, `dim_hearing` and `dim_case`; the evidence index
relates only to `dim_case`. They go in before the next hearings are loaded, so gold and the
model change once. The `GeneralCounsel` role filters `fact_utterance` through `dim_case`, so
the text and link of restricted turns are filtered with their rows.

**Alternatives considered:** A text dimension; rejected because it would have one row per
turn, the same size as the fact, and add a join. A DAX measure for the link; rejected because
a link belongs to one turn, and a measure would be blank for any other selection.

**Result:** Not yet run in Fabric.

---

## 2026-12-28: Add 24 tech-related candidates to reach about 30 hearings

**Decision:** `config/hearings.yaml` gains 24 candidates, bringing it to 53. In 18 the
dispute is about technology, data or biotech; in 6 a tech company is a party and the
question is a legal one (securities law, arbitration, jurisdiction), as in 23-970 and
23-980. The 2026-11-13 scope rule applies: one oral argument, not shared with another docket.

**Why:** The dataset holds 17 hearings. In the 2026-11-13 fetch 12 of 25 dockets had no
audio linked on CourtListener, so the list holds more candidates than the 13 needed. All 12
were argued between 2014 and 2021, so the new candidates are argued outside those years.

**Alternatives considered:** General copyright and trademark cases; rejected to keep the
dataset about technology.

**Result:** Checked with a `--no-upload` fetch on 2026-12-28 (results in the comments on
PR #105). 17 of the 24 pass. 5 have no audio linked on CourtListener (10-1195, 12-815, 12-873,
12-398, 12-1036). 2 fail the scope rule and are removed from the config: 22-277 and 22-555
(the NetChoice pair), which Oyez lists as additional dockets of each other. The config holds
51 candidates.

---

## 2026-12-28: Bronze loads only files the manifest confirms as uploaded (issue #59)

**Decision:** `nb_01_bronze_ingest` loads or hashes a file only if its latest manifest row
has `upload_status = 'uploaded'`. Every other file (`size_mismatch`, `missing`,
`not_attempted`, an empty status, or a file in the shortcut that no manifest lists) is
skipped and written to `ops.dq_results` as an error-level FAIL named
`upload_status_<s3_key>`. The run loads the good files, hashes the good MP3s, then stops.

**Why:** The manifest records whether S3 holds each file at the expected size, so a file
without that confirmation may be partial. The FAIL makes the skip visible and blocks
silver through its run-level gate, so a hearing never disappears from the platform silently.

**Alternatives considered:** Stopping before any file loads; rejected since bronze is
append-only and skips files already loaded, so keeping the good files is safe. Severity
`warn`; rejected since silver would then build with a hearing missing.

**Result:** Not yet run in Fabric.

---

## 2026-12-28: Silver checks the participants of every case (issue #69)

**Decision:** `nb_02_silver` adds three checks on `slv_case_participant`:

| check_id | Passes when | On failure |
| --- | --- | --- |
| `case_has_bench_<docket>` | 9 justices | error at 0 or more than 9, warn at 1 to 8 |
| `case_has_both_sides_<docket>` | at least one petitioner-side and one respondent-side advocate | error |
| `participant_listed_once_per_case` | no `(docket, speaker_id)` repeats before `dropDuplicates` | error |

The per-case checks run over the verified dockets, so a case with no participants fails.
An amicus counts towards the side they support, as in the `side` column.

**Why:** A missing Oyez field can remove a bench or a side while speaker names still look
valid. `dropDuplicates` keeps an arbitrary row, so a person listed twice with different
descriptions could lose a side without a trace. Recusals and vacancies make a bench of
fewer than 9 legitimate, so that is a warning.

**Alternatives considered:** Blocking below a fixed number of justices; rejected since it
would stop the run on a legitimate recusal.

**Result:** Not yet run in Fabric.

---

## 2026-12-24: The GeneralCounsel role also filters dim_speaker (issue #97)

**Decision:** `roles/GeneralCounsel.tmdl` adds a third table filter, on `dim_speaker`:
`NOT ISEMPTY(FILTER(RELATEDTABLE(fact_utterance), RELATED(dim_case[is_restricted]) == FALSE()))`.
A speaker stays visible only if they have at least one turn in an unrestricted case.

**Why:** The names of advocates who appear only in a restricted case show who is acting in
it. `dim_speaker` sits on the "one" side of a single-direction relationship from
`fact_utterance`, so the `dim_case` filter does not reach it.

**Alternatives considered:** Leaving the names visible and documenting it.

**Result:** Tested on 2026-12-28 by querying `sm_hearing_evidence` from a notebook with
`sempy.fabric.evaluate_dax`, with and without `role="GeneralCounsel"`. The role sees 47 of the
52 `dim_speaker` rows. The five hidden rows are the four advocates whose turns are all in
21-1496 or 23-970, and the `Unknown` row, which has no turns. The role still sees 15 hearings,
15 cases, 5,005 turns and 5,005 evidence rows.

## 2026-12-23: The GeneralCounsel role also filters dim_hearing (issue #47)

**Decision:** `roles/GeneralCounsel.tmdl` keeps its `dim_case` filter and adds a table
filter on `dim_hearing`:
`LOOKUPVALUE(dim_case[is_restricted], dim_case[docket], dim_hearing[docket]) == FALSE()`.
A hearing row stays visible only when its case is unrestricted. `mp3_url` stays visible
for unrestricted hearings.

**Why:** `dim_hearing` sits on the "one" side of a single-direction relationship from
`fact_utterance`, so the `dim_case` filter does not reach it. Without its own filter, a
General Counsel user could see a restricted case's docket and open its full recording
through `mp3_url`, the same evidence the role hides as text.

**Alternatives considered:** Hiding `mp3_url` in the model; it would remove the audio link
for everyone, unrestricted hearings included.

**Result:** Tested on 2026-12-24 by querying `sm_hearing_evidence` from a notebook with
`sempy.fabric.evaluate_dax`, with and without `role="GeneralCounsel"` ("Test as role" in the
Fabric UI does not support this model's Single Sign-On). The role hides 21-1496 and 23-970:

| | Owner | GeneralCounsel |
| --- | --- | --- |
| Hearings | 17 | 15 |
| Cases | 17 | 15 |
| Speaker turns | 6,061 | 5,005 |
| Evidence index rows | 6,061 | 5,005 |

The test cell was not kept in a notebook (issue #47).

## 2026-12-23: Eval Q8 and Q10 are graded on the question as asked (issues #87, #88)

**Decision:** Answers to Q8 and Q10 (v1 wording) are graded on the question as asked, and
the answer key does not decide them where it expects a rule the question does not state.
Q8 "0 seconds" is `correct`; SDK-3's blank result stays `wrong`. Q10 is `correct` in every
run. The regrade covers every graded run, SDK-2 to SDK-7. The judge's verdicts stay as
recorded.

**Why:** Q8 asks how many seconds the petitioner's counsel speaks before the first justice
turn. The Chief Justice opens every hearing by calling the case, so he has the first justice
turn, and counsel has spoken for 0 seconds before it. The key (99.16) starts the clock when
counsel begins, and only the bank's note says so. In SDK-6 the agent's own Q9 table gives the
same 99.16 average gap, so the agent makes the intended calculation when the question asks
for it. Q10 does not ask for the hearings where Justice Thomas has no turns, and a hearing
with no turn does not show that he was absent: the data records who spoke. Grading against
the key would count the bank's fault as the agent's.

**Alternatives considered:** Keeping the first grades (`wrong` for Q8, `partial` for Q10)
against the key; they mark answers that are right for the question as failures. Rewording
both questions (v2) and rerunning before the write-up; tracked in #88, and results on v1 keep
their version number.

**Result:** Judge agreement on the rows with a verdict, after the regrade: 12 of 15 (SDK-2),
13 of 14 (SDK-3), 10 of 12 (SDK-4), 11 of 15 (SDK-5), 6 of 10 (SDK-6), 9 of 9 (SDK-7). The
judge followed the key, so its No on these answers counts as a disagreement caused by the
bank. Details in `docs/agent_eval.md`.

## 2026-12-23: Silver and gold check their tables before writing them (issue #80)

**Decision:** `nb_02_silver` and `nb_03_gold` build every table as a cached DataFrame, run
the checks on those DataFrames, and write the tables in a separate publish cell. The publish
cell runs only if the checks cell raised nothing, so a failing run leaves the previous
tables in place. `dq_results` is written before the checks cell raises, so the next
layer's gate sees the failure.

**Why:** The Direct Lake semantic model and the data agent read gold directly. Checking
after the write would publish a failing build to them before the run stops (issue #80,
item 1).

**Alternatives considered:** Full write-audit-publish with staging tables and a swap; it
adds a second set of tables to manage. `RESTORE TABLE ... TO VERSION AS OF` after a failed
check; readers can see the failing build until the restore runs.

**Result:** A normal run passed on 2026-12-23: silver wrote 6,061 turns, 17 hearings and 195
participants; gold wrote 6,061 utterances. A forced check failure has not been tested.
Limit: each table is written separately,
so a failure during the publish cell can leave some tables new and some previous.

## 2026-12-23: A judge failure is recorded as judge_error, never as a fail (issues #77, #78)

**Decision:** When the eval judge replies with neither Yes nor No (`evaluation_judgement` is
None in `lh_gold.ops.agent_eval_results`), the row is recorded as `judge_error` in
`docs/agent_eval.md`. A `judge_error` row is left out of judge agreement and of any score,
and never counts as a failed answer. For agreement, the hand grades `correct` and
`refused_ok` map to Yes, and `partial` and `wrong` map to No.

**Why:** A judge error says nothing about the answer. The SDK reads the verdict by substring
search and returns None when the reply holds neither word (issue #77). Every None in the
three graded runs is the data agent refusing the grading prompt ("There's content here I
can't work with ..."), and 6 of the 7 fall on answers graded `correct` by hand. Counting
them as fails would mark correct answers as failures.

**Alternatives considered:** Counting a judge error as a fail, as a strict score would; it
penalises the agent for the judge's failure. Retrying the judge on each error; nb_04 has no
retry step yet, and it is listed under Next in `docs/agent_eval.md`.

**Result:** Judge errors per graded run: 1 (SDK-2), 2 (SDK-3), 4 (SDK-4), 1 (SDK-5), 6
(SDK-6), 7 (SDK-7).

## 2026-12-23: evidence_hash includes the speaker and the side (issue #80)

**Decision:** `nb_03_gold` builds `gold_evidence_index.evidence_hash` as the sha2-256 of
`docket`, `speaker_id`, `side`, `start_s`, `stop_s` and `text`, joined with `|`.

**Why:** A piece of evidence is a quote plus who said it and for which side. The hash is
the snippet's fingerprint, so re-attributing a quote to another speaker, or a speaker to
another side, must change it, as a change to the words or the timing does.

**Alternatives considered:** `speaker_key` in place of `speaker_id`; `speaker_key` is -1 for
every unresolved speaker, so two unresolved speakers would hash alike. `speaker_id` is the
Oyez id and stays distinct.

**Result:** Every existing `evidence_hash` value changes on the next gold build. This is
expected, because the hash has two more inputs. The quotes, timings and speakers stay the
same.

## 2026-12-22: Deduplicate agent_eval_results once; cell 5 refuses a repeated run (issues #78, #80)

**Decision:** `lh_gold.ops.agent_eval_results` held run
`c20a8f4e-8ee6-45d9-b732-16c4612717d5` twice, because cell 5 of `nb_04_agent_eval` ran
twice (64 rows, expected 48). The table was deduplicated once in Fabric with
`dropDuplicates` and an overwrite; the earlier version stays in Delta history. Cell 5
refuses to append an `evaluation_id` that is already in the table: it raises an
`AssertionError` naming the id and writes nothing.

**Why:** Each run must count once in any score over the table, and a re-run of the last
cell is an easy mistake in a notebook run by hand.

**Result:** 48 rows, one per question per run.

## 2026-12-22: The eval judge grades with our own rules, versioned as JUDGE_VERSION (issue #11)

**Decision:** `nb_04_agent_eval` passes `CRITIC_PROMPT` to `evaluate_data_agent` as
`critic_prompt`, replacing the SDK's default judge prompt. The prompt states seven strict
grading rules: every expected row must appear, numbers match within the shown precision
or 0.1 s/min, a refusal is Yes only if it states no outside facts, quotes match within
1 second, tone and length earn nothing, and the bank's notes define terms. Each row in
`lh_gold.ops.agent_eval_results` carries `judge_version` (`critic-v1`).

**Why:** The rules encode what the human read of the 2026-12-21 run checked: partial
answers (Q1 tied cases, Q10 zero-turn hearings) and refusals (Q6, where the default judge
gave no verdict). A judge change shifts scores as much as an
agent change, so results record the judge version beside the bank, agent and data
versions.

**Alternatives considered:** The SDK's default judge prompt; it has none of the bank's
grading rules.

**Result:** First `critic-v1` run, SDK-4 (2026-12-22, `ed915011`): the judge agreed with the
hand grades on 12 of 12 verdicts and failed to give a verdict on 4 of 16 questions (Q3, Q4,
Q13, Q15), against 1 and 2 in the two runs with the default prompt. Details in
`docs/agent_eval.md`.

## 2026-12-21: Q9 reworded to version 2 to match its ground truth (issues #73, #78)

**Decision:** Q9 v1 asked "Which justice asked the first question in each hearing?". Q9 v2
asks "In each hearing, which justice was the first to speak after the petitioner's counsel
began arguing?". The ground truth and its DAX stay the same, and the notes say the turn
counts whether or not it is phrased as a question. The bank at `530e1dd` holds v2.

**Why:** The ground truth is the first bench turn after the first petitioner turn (the same
opening rule as Q8). In run SDK-2 the agent answered the v1 wording literally and matched 14
of 17 hearings; the 3 differences came from the question asking for a "question". The
question and its ground truth disagreed, so the answer key was at fault, and the judge's No
on Q9 was the run's one disagreement with the hand grades.

**Alternatives considered:** Changing the ground truth to the first bench turn phrased as a
question; that needs a rule for what counts as a question, and the turns hold no such label.

**Result:** SDK-3 matched 17 of 17 on Q9 v2; SDK-4 also answered it correctly.

## 2026-12-20: Agent evals run in a notebook with an LLM judge, on a pinned bank (issue #11)

**Decision:** `nb_04_agent_eval` runs the eval bank through `fabric-data-agent-sdk`
(preview): `evaluate_data_agent` asks the draft (sandbox) agent every question, and the
SDK's built-in LLM judge grades each answer against an expected answer built from
`ground_truth` and `notes`. The notebook reads `eval/questions.yaml` from GitHub at a
pinned commit (`BANK_SHA`). The SDK writes to `lh_gold.ops.agent_eval_output` and
`lh_gold.ops.agent_eval_output_steps` through `output_path`, apart from the `dbo` tables
the agent reads (same rule as the 2026-12-19 ops entry). A last cell appends one row per
question to `lh_gold.ops.agent_eval_results` with the bank, agent and data versions, which
the SDK's own tables do not record.

**Why:** Asking and grading by hand takes a session per run and grows with every
question; the bank is growing to about 16 (issue #73). Pinning the bank to a commit
makes each run name the exact questions it used, so two runs' scores compare. GitHub
stays the one home of the questions. An LLM judge can read the notes that define terms
(for example what counts as a side), which an exact-match check cannot.

**Alternatives considered:** Hand-graded runs logged in `eval/results.csv` (run-001);
kept for the record, too slow to repeat after every instruction change. Reading the bank
from `main`; rejected because a run would not say which bank it used. Grading by
comparing numbers in code; rejected for now because answers are free text.

**Result:** Two runs of nb_04 on bank v2 on 2026-12-21. The first (bank `3a4660f`) showed
the agent reading Q9's "asked the first question" literally, so Q9 became version 2. The
second run:

- `evaluation_id` `17fdfe9d-a704-4c11-9606-de626aab6667`, bank `530e1dd`, agent
  `v0-baseline@df7d41c` (the SDK reports `instructions=None`), 16 questions.
- Judge: 11 yes (Q2-Q5, Q9, Q11-Q16), 3 no (Q1, Q8, Q10), 2 unclear (Q6, Q7: the judge
  returned a content error, no verdict).
- Human read: 12 correct, 2 partial (Q1 names one of two tied cases; Q10 drops the
  zero-turn hearings), 2 wrong (Q6 states the outcome and reasoning from outside the data
  instead of refusing; Q8 returns blank). Q7 is correct: the agent derived turn length from
  `stop_s - start_s`.

Agreement between the judge and the hand grades, over the three graded runs (partial counts
as No; judge errors left out; per-question grid in `docs/agent_eval.md`):

- SDK-2 (`c20a8f4e`, default judge): 14 of 15, 1 judge error. The disagreement is Q9 v1,
  where the ground truth's wording was at fault.
- SDK-3 (`17fdfe9d`, default judge): 14 of 14, 2 judge errors.
- SDK-4 (`ed915011`, `critic-v1`): 12 of 12, 4 judge errors.

SDK notes:

- `sandbox` runs the draft agent with no publish.
- `table_name` takes no schema; `output_path="Tables/ops/<table>"` sets it.
- Without `output_path`, the SDK writes to its own `eval_result` schema.
- The steps table's `dax` is empty for semantic-model sources.

The judge's Yes, No and judge_error map onto the verdict codes as set in the 2026-12-23
judge_error entry.

## 2026-12-19: Every layer writes its checks to an ops schema (issue #56)

**Decision:** Bronze, silver and gold each write their check results to
`ops.dq_results` in their own lakehouse (`lh_bronze.ops`, `lh_silver.ops`, `lh_gold.ops`),
creating the schema on first run. Silver's gate reads `lh_bronze.ops.dq_results`; gold's
gate reads `lh_silver.ops.dq_results`.

**Why:** Gold already kept its checks in `ops`; bronze and silver wrote them to `dbo` next
to the business tables. One rule for all three layers keeps operational tables apart from
the tables the SQL endpoint, semantic model and data agent read.

**Alternatives considered:** Keeping `dq_results` in `dbo` for bronze and silver; rejected
as inconsistent with gold. Copying the earlier rows from `dbo.dq_results` into
`ops.dq_results`: open, decided after the first run on the new schema. Until then, rows
from runs before this change stay in `lh_bronze.dbo.dq_results` and
`lh_silver.dbo.dq_results`, and the gates read only `ops`.

**Result:** The silver and gold runs on 2026-12-23 passed their gates, which read
`ops.dq_results`.

## 2026-11-16: One run id per notebook run, set in a setup cell (issue #37)

**Decision:** `nb_02_silver` and `nb_03_gold` set `RUN_ID` and `RUN_STARTED_AT` in a setup
cell before any table is written, as `nb_01_bronze_ingest` does. Every table each notebook
writes carries `_run_id`, and the checks cell tags its `dq_results` rows with the same id.
Silver stops if the bronze run verified no docket; gold records `fact_nonempty` as a
blocking check.

**Why:** Silver and gold created their run id inside the checks cell, so the tables written
earlier in the same run carried no id: a check row could not be tied to the rows it judged,
and a table row could not be tied to the run that built it. An empty silver or gold build
passed its checks because no per-docket check ran.

**Alternatives considered:** Deriving the run id from the Fabric session or a pipeline
parameter; deferred to the rest of #37, where a pipeline run id is passed in.

**Result:** The first silver run stopped at the `slv_turn` write: Delta rejected the new
`_run_id` column on an overwrite without `overwriteSchema`. `slv_turn` now overwrites with
`overwriteSchema`, as the other silver and gold tables do (#53). On the rerun (2026-11-16),
`slv_turn` holds one `_run_id` (`c726aa52…`) equal to silver's latest `dq_results` run, and
`fact_utterance` holds one `_run_id` (`7326ab3a…`) equal to gold's latest `ops.dq_results`
run (#65).

---

## 2026-11-16: Silver gates on the bronze run, then on the docket

**Decision:** `nb_02_silver` first requires the latest bronze check run to have no
error-level FAIL on any check (hash or contract), raising otherwise, and only then takes
the dockets whose `audio_sha256_` check passed in that run. Both gates now have the same
shape: find the latest upstream run, raise on any blocking failure, then take what that
run vouches for.

**Why:** Bronze writes its hash results before its contract cell runs, and both cells
share one `run_id`. A bronze run where every hash passed and one payload failed its
contract stopped bronze but left sha256 PASS rows in `dq_results`; silver read only
those rows and promoted data bronze had rejected. Gold already gated on the whole
silver run.

**Alternatives considered:** A docket-level gate that also reads contract failures per
docket; rejected since checks not tied to a docket would be missed, and the run-level
check is the one gold already uses.

**Result:** Bronze, silver and gold ran on 2026-11-16 with every check passing; silver
passed the run-level gate before promoting the verified dockets (#53, #65).

---

## 2026-11-13: Contracts are strict only for fields silver reads

**Decision:** In `contracts/*.yaml`, fields that silver reads keep a strict type
(audio_meta `duration`, `local_path_mp3`; Oyez case `name`, `term`, `first_party`,
`second_party`, `advocates`, `heard_by`; transcript turns with `start`, `stop`,
`speaker.name`, `speaker.identifier`, `text_blocks[].text`). Every other listed field
may be null. Every listed field must still be present.

**Why:** The contracts were drawn from four 2022-2024 hearings. Adding 2010-2017 hearings
gave nine bronze contract failures, all on nulls in fields no layer reads: docket
`date_argued`, `date_filed`, `appeal_from`, `original_court_info` (only on the five dockets
with no linked audio) and transcript `unavailable`, `damaged` (Oyez leaves both null for
2010-2012 recordings). A blocking failure should mean the pipeline cannot use the data.

**Alternatives considered:** Per-field `warn` severity in the contract; rejected for now
since the bronze cell has no per-field severity and nullability alone covers every
observed failure. Dropping unread fields from `properties`; rejected since listing them
documents the source shape.

**Result:** All 49 staged files (11 hearings, 5 audio-less dockets) validate locally.

## 2026-11-13: Scope: one oral argument per case

**Decision:** Scope: tech-related SCOTUS cases with exactly one oral argument not shared
with another docket; multi-argument cases are out of scope (see issue #39). Candidates are
checked on the Oyez API first (one `oral_argument_audio` entry, no
`additional_docket_numbers`). `fetch_and_stage.py` also skips any docket whose
CourtListener record links no audio, or more than one audio file.

**Why:** Gold's `dim_case` assumes one hearing per case (2026-11-11). Keeping that true
in the data adds cases without new modelling.

**Alternatives considered:** Model multi-argument and consolidated cases; tracked in
issue #39.

**Result:** 27 candidates checked on Oyez: 25 passed, 2 dropped (13-132 Riley v.
California, two arguments shared with 13-212; 24-656 TikTok v. Garland, argued with
24-657). Fetched in two batches (12, then 13): 13 staged, 12 skipped with no audio linked
on CourtListener (13-298, 13-461, 13-983, 13-1339, 16-402, 16-712, 17-2, 19-631, 18-956,
19-783, 19-511, 20-297). No docket linked more than one audio file. The dataset holds 17
hearings.

## 2026-11-12: Azure OpenAI cross-geo processing enabled for the Fabric data agent

Enabled cross-geo processing and storage for Azure OpenAI so the Fabric data agent works on a
UK West capacity; prompts and chat history may be processed and stored outside the UK, which is
acceptable for public data but would need legal sign-off for a firm handling client data.

---

## 2026-11-11: dim_case assumes one hearing per case

**Decision:** Gold's `dim_case` is built from `slv_hearing`, not a case-level table. Leave
this as-is for now.

**Why:** Every case in the current four-hearing dataset has exactly one oral argument, so
case attributes (name, term, parties) sitting on the hearing row works today. It stops
working the moment a case with more than one hearing is added, since `dim_case` would then
get duplicate or inconsistent rows for that case.

**Alternatives considered:** Building a case-grain `slv_case` table now, parsed from the
Oyez case JSON already in bronze. Tracked as issue #33 instead of building it now, since no
case in the current dataset needs it.

**Result:** Revisit when a multi-hearing case is added to the dataset. See issue #33.

Still true at 17 hearings: the 2026-11-13 scope rule admits only cases with one argument.

---

## 2026-10-30: fetch_and_stage.py loads CL_TOKEN/HE_BUCKET from .env automatically

**Decision:** Added `src/hearing_evidence/env.py` (`load_dotenv_file`), a thin
wrapper over `python-dotenv`'s `load_dotenv(path, override=False)`, that fills in
`os.environ` from `.env` without overwriting a value already exported in the
shell. `fetch_and_stage.py` calls it at the top of `main()`, before reading
`CL_TOKEN`/`HE_BUCKET`.

**Why:** `.env` already held both values but nothing read it — `uv run` does not
auto-load `.env` by default (confirmed: `uv run python -c "..."` came back with
the var unset), and the script only called `os.environ.get`. Every run required
re-exporting both vars by hand in the current shell. `override=False` matches the
twelve-factor convention (environment is the source of truth; `.env` is a local
fallback) and keeps CI's injected secrets from ever being shadowed by a stray
local file — `.env` is gitignored and never ships.

**Alternatives considered:** `uv run --env-file .env ...` on every invocation;
rejected since it has to be remembered and typed each time. A hand-rolled
`KEY=VALUE` parser; rejected in favor of `python-dotenv` since it already handles
quoting, multiline values and `export` prefixes that the `.env` file might need
later, for one small, dependency-free package rather than code we'd have to keep
correct and tested ourselves.

---

## 2026-10-29: Contracts ride the S3 -> OneLake sync; bronze gates on schema conformance

**Decision:** `fetch_and_stage.py` reads `licence.id` out of `contracts/*.yaml`
(`load_contract`) instead of a hardcoded dict, and copies `contracts/*.yaml` into
`data/stage/_contracts/` (`stage_contracts`) on every run, so they sync to S3 and
through the OneLake shortcut alongside the evidence, landing at
`Files/he-raw/_contracts/*.yaml`. `nb_01_bronze_ingest` loads those two files and
validates every raw JSON payload (`brz_docket`, `brz_audio_meta`, `brz_oyez_case`,
`brz_oyez_transcript`) against its contract's JSON Schema, appending a PASS/FAIL
per file to `dq_results` and raising on an `error`-severity FAIL.

**Why:** The `required_provenance_fields` and licence values in the YAML contracts
were being hand-copied into `fetch_and_stage.py` (a literal `LICENCE` dict) with no
way to catch drift if the contract changed, and the contract's JSON Schema
(`schema.docket`, `schema.audio_meta`, `schema.case`, `schema.transcript`) was
validated only in a test skipped outside local dev (`tests/test_contract_schema.py`)
and never checked against what actually lands in bronze.

**Alternatives considered:** Validating in `fetch_and_stage.py` before upload
instead of in bronze; rejected for now since catching a schema break earlier is
a future improvement, not a measured gap today. Duplicating the YAML as a Fabric
notebook built-in resource (`fabric/nb_01_bronze_ingest.Notebook/builtin/`);
rejected because it would need a second, hand-kept copy of the same contract,
the exact drift risk this decision removes. `jsonschema` is not confirmed present
in the default Fabric Spark runtime, so the notebook cell installs it with
`%pip install jsonschema -q`; unverified until run in Fabric.

**Result:** Done. Bronze validates every raw payload against its contract; the 2026-11-13
entry records the failures it found, and the 2026-11-16 run passed.

---

## 2026-10-24: `duration_match` must check measured MP3 duration, not CourtListener's `duration` field (issue [#19](https://github.com/spykeshivam/hearing-evidence-fabric/issues/19))

**Decision:** The silver `duration_match` check blocks on the measured MP3 duration, not CourtListener's reported `duration`; the CourtListener value becomes a warn-level monitored check instead.

**Why:** 21-1333 and 21-1496 failed `duration_match` by ~22 min. Measured duration (mutagen, sha256-verified files) agrees with the Oyez transcript's last stop to within 2s for all four hearings; CourtListener's `duration` field is wrong for these two, not the audio.

**Result:** Done. Silver blocks on the measured duration (`duration_match`) and warns on the
reported one (`reported_duration`).

---

## 2026-10-23: Silver promotes only sha256-verified hearings, rebuilds idempotently

**Decision:** Silver promotes only hearings whose MP3 `sha256` check passed in the
latest bronze verification run. Silver tables use fully qualified names
(`lh_silver.dbo.*`) and rebuild idempotently by overwrite.

**Why:** `sha256` is the check that matches all four served MP3s (see the
`sha1`/`sha256` decision below), so it's the correct gate for whether a
hearing's audio artefact is trustworthy enough to promote. Fully qualified
table names and overwrite rebuilds make the Silver notebook safe to rerun
without first deleting output or depending on which lakehouse is the current
default context.

**Alternatives considered:** Gating promotion on `sha1` as well as `sha256`;
rejected since `sha1` doesn't match any of the four served MP3s. Appending to
Silver tables on each run instead of overwriting; rejected because overwrite
from source gives a deterministic, idempotent rebuild.

**Result:** Done, and extended on 2026-11-16 with the run-level gate (see that entry).

---

## 2026-10-23: Bronze verification checks carry a severity, error or warn

**Decision:** Bronze verification checks carry a severity, `error` or `warn`.
A verification run fails only on `error`-level FAILs. The `sha1` check is
`warn`. Rows written before severity existed carry `NULL` for it; a backfill
fills them in by `check_id`.

**Why:** CourtListener's served `sha1` doesn't match any of the four served
MP3s, while `sha256` matches all four — the `sha1` on the docket describes a
different artefact (hypothesis: the original court file; unverified). A
mismatch on a field describing a different artefact isn't a sign the served
MP3 is wrong, so it shouldn't fail the run.

**Alternatives considered:** Dropping the `sha1` check entirely; rejected
because keeping it at `warn` keeps the discrepancy visible instead of hiding
it.

**Result:** Done: the `sha1` check (`audio_sha1_*`) is `warn`. The hypothesis that
CourtListener's `sha1` describes the original court file is still unverified.

---

## 2026-10-23: Fabric Git integration tenant settings enable cross-region GitHub sync

**Decision:** The Fabric tenant has "sync with Git repositories", "sync with
GitHub repositories", and "export items to Git repositories in other
geographical locations" enabled. Only notebook code and other item
definitions commit to Git; no data moves this way.

**Why:** GitHub hosts repositories outside the capacity region (UK West), so
committing workspace items moves their definitions out of region. In a
regulated firm this is a data-residency decision that belongs to the tenant
admin.

**Alternatives considered:** Leaving cross-geography export off and keeping
Git sync limited to repositories inside the capacity's region; not available
as a separate tenant setting from the general Git/GitHub sync toggles.

**Result:** In use. Workspace commits reach GitHub through `fabric-sync`.

---

## 2026-10-22: Contract `required` lists name only what downstream code depends on

**Decision:** Dropped five fields from `required` in `courtlistener_audio.yaml`
(`docket.case_name_short`; `audio_meta.case_name_short`, `stt_transcript`,
`filepath_ia`, `stt_source`, `ia_upload_failure_count`) and five in
`oyez_transcripts.yaml` (`case.decided_by`, `decisions`, `opinion_announcement`;
`speaker.roles`, `thumbnail`). They stay modelled under `properties` with their
existing types; `stt_source` and `ia_upload_failure_count` already allowed
`null` there and still do.

**Why:** These fields are legitimately empty or null for some of the four
staged hearings — e.g. `case_name_short` is `''` for 23-980, `stt_transcript`
is `''` for the two 2022-term hearings, and `decided_by` / `decisions` /
`opinion_announcement` are `null` for the two cases dismissed as improvidently
granted. A field that can legitimately be missing must not be `required`, or a
hearing with a different gap than the four we've seen fails validation for a
reason that doesn't matter.

**Alternatives considered:** Add `"null"` to the type of every dropped field;
rejected for `case_name_short`, `stt_transcript`, and `filepath_ia` since the
actual gap in the data is an empty string, not JSON `null` — adding `null`
there would accept a value the source never produces.

**Result:** The project's scope is fixed at these four hearings, so the
`required` lists are final: no further hearings will be staged that could
surface a gap in a field still marked `required`.

Replaced on 2026-11-13: the dataset grew to 17 hearings and the contracts were revised.

---

## 2026-10-20: Verify S3 uploads against the bucket, not the sync exit code

**Decision:** `fetch_and_stage.py` writes its manifest *after* the S3 sync, not
before. It checks every file against S3 itself via `aws s3api head-object`
(`src/hearing_evidence/s3_verify.py`), records a per-file `upload_status`
(`uploaded`, `size_mismatch`, or `missing`) in `objects.csv`, and only then pushes
that manifest up. The script exits non-zero if anything isn't confirmed uploaded.

**Why:** A real run hit `AWS_IO_SOCKET_TIMEOUT` on two of four MP3s. The sync
still exited non-zero, but because the manifest had already been written and
synced *before* that failure, the batch sitting in S3 looked identical to a
successful one — there was no way to tell from the bucket alone which files were
actually there. Moving towards Fabric, bronze needs to be able to tell a corrupt
or missing object from a legitimate one without re-deriving it from local state.

**Alternatives considered:** Trust `aws s3 sync`'s own exit code and skip
per-file verification; rejected because sync's exit code is run-level, not
per-object, so it can't say *which* files failed. Comparing content hashes
(sha256) against S3's ETag instead of size; rejected for now since ETag isn't a
plain MD5 once a file is multipart-uploaded (true for our larger MP3s), so a
clean hash comparison needs more than a one-line check — size mismatch is a
reasonable confirmation that a complete file arrived in the bucket.

**Result:** Done. All 17 MP3s matched the manifest's sha256 when bronze read them.

---

## 2026-10-20: Pre-push git hook mirroring CI

**Decision:** Added `.githooks/pre-push` (ruff check, ruff format --check, pytest)
and pointed git at it with `git config core.hooksPath .githooks`. It's checked into
the repo so it's visible and reusable, but `core.hooksPath` itself is a local git
config, not something a clone picks up automatically — anyone (including a fresh
clone of this machine) has to run that `git config` line once.

**Why:** A PR was pushed and only failed CI after the fact (ruff lint errors that
had been sitting in the first commit). Pushing doesn't run anything by itself;
this hook catches the same checks CI runs, locally, before the push leaves the
machine.

**Alternatives considered:** A local-only `.git/hooks/pre-push` (not versioned,
invisible to anyone else, lost on re-clone) and a hook-management tool like
pre-commit or husky (unjustified weight for a solo repo with three checks).

**Result:** Done and in use: the hook runs ruff check, ruff format --check and pytest
before every push.

---

## 2026-10-20: Branch + PR workflow, with CI gating merges to main

**Decision:** Stop committing straight to `main`. All work happens on a branch, goes
through a pull request, and merges only once CI (`.github/workflows/ci.yml`: ruff
lint, ruff format check, pytest) is green. Branch protection is enabled on `main` to
enforce this (no direct pushes, required status checks).

**Why:** This is evidence-handling code — the commit history and PR history need to
hold up as a record of what changed, why, and that it passed checks, not just a
log of pushes.

**Alternatives considered:** Keep pushing to `main` directly and relying on
discipline alone; rejected because it leaves no enforced record and it's easy to
skip CI by accident.

**Result:** Done and in use. `main` is protected: a pull request merges only when the CI
check (`checks`) passes and the branch is up to date with `main`.

## 2026-10-20: Secrets via `.env`, with `.env.example` committed

**Decision:** Real credentials (`CL_TOKEN`, `HE_BUCKET`) live in a local `.env` file
(already in `.gitignore`). A `.env.example` with only variable names — no values —
is committed so anyone cloning the repo knows what to set.

**Why:** GitHub's secret scanning is on by default for public repos, and this repo
is public. Listing variable names only in the committed example avoids ever risking
a real token in git history.

**Alternatives considered:** Document the required env vars only in the README;
rejected since a `.env.example` is the convention tooling (and contributors)
expect, and it's self-documenting next to the actual `.env`.

**Result:** Done and in use: `.env` is gitignored, and `.env.example` lists the variable
names.

## 2026-10-19: Defer the audio-lookup fallback

**Decision:** `fetch_and_stage.py` resolves hearing audio only from the
CourtListener docket's own `audio_files` field. The earlier fallback to a
hardcoded `audio_id` per hearing was removed for now (left as a `TODO`).

**Why:** Wanted to see how often the primary lookup path (docket -> audio_files)
actually succeeds before building a fallback for the cases where it doesn't —
building the fallback first risked masking a lookup bug.

**Alternatives considered:** Keep the hardcoded `audio_id` fallback immediately;
rejected since it was one data point (the NVIDIA hearing) and not yet validated
against the other dockets in `HEARINGS`.

**Result:** All four original hearings resolve through `audio_files`. Of the 25
dockets added on 2026-11-13, 12 fell through with no audio linked (every one argued
between 2014 and 2021); the list is in the 2026-11-13 scope entry.
