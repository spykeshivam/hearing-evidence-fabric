# eval

Evaluation set for the data agent `da_hearing_evidence`: fixed questions with known answers, and a log of how the agent answered them.

## Files

- `questions.yaml`: the questions. Each has an `id`, a `version`, the question `text`, the `expected_behaviour` (`answer` or `refuse`), the `ground_truth_dax` query, the `ground_truth` it returned on 17 hearings (for reference) and `notes` on how to grade it.
- `results.csv`: one row per question per run.
- `runs/agent_eval_results.csv`: export of runs SDK-2 to SDK-4 from `lh_gold.ops.agent_eval_results`, one row per question per notebook run, without the answer text. The later runs stay in Fabric. [`docs/agent_eval.md`](../docs/agent_eval.md) reports every graded run and its hand grades.

## Automated run (`nb_04_agent_eval`)

[`nb_04_agent_eval`](../fabric/nb_04_agent_eval.Notebook/notebook-content.py) runs the whole bank against the agent in Fabric, using `fabric-data-agent-sdk` (preview):

1. Installs the SDK (first cell, since `%pip` restarts Python).
2. Loads `questions.yaml` from GitHub at the commit pinned in `BANK_SHA`, runs each `ground_truth_dax` against `sm_hearing_evidence`, and turns each question into a `question` and an `expected_answer` (the query's rows plus notes, or the refusal rule). Transcript text is left out of `expected_answer`; check quotes by hand.
3. Sends every question to the draft (sandbox) agent. An LLM judge grades each answer against `expected_answer` with `CRITIC_PROMPT` (cell 2), passed to the SDK as `critic_prompt`.
4. Writes the verdicts to `lh_gold.ops.agent_eval_output` and the agent's steps to `lh_gold.ops.agent_eval_output_steps`. The steps table records the tool calls and restated questions; the generated DAX is not visible, so its `dax` column stays empty. `OUTPUT_PATH` in cell 2 sets the location (`Tables/<schema>/<table>`).
5. Shows the run summary and each question's details, joined back to its `id` and `version` by question text.
6. Appends one row per question to `lh_gold.ops.agent_eval_results`, stamped with `bank_sha` (`BANK_SHA`), `agent_version` (`AGENT_VERSION`, same format as in `results.csv`), `judge_version` (`JUDGE_VERSION`), `data_fingerprint` and `sdk_version`. A run is written once: if the table already holds its `evaluation_id`, the cell raises an `AssertionError` and writes nothing.

The expected answers follow the data, so loading more hearings leaves `BANK_SHA` as it is. To run a new bank, set `BANK_SHA` to the last commit that changed `questions.yaml`. When `CRITIC_PROMPT` changes, bump `JUDGE_VERSION` (`critic-v1`, `critic-v2`, ...). When the agent changes, set `AGENT_VERSION` to `<label>@<SHA>`, where the SHA is the last commit that changed `fabric/da_hearing_evidence.DataAgent` (issue #76 derives it automatically).

### Writing `CRITIC_PROMPT`

The SDK's judge is the data agent itself: after each answer, it receives the critic prompt as a follow-up message in the same conversation (issue #77).

- The SDK fills the prompt with Python's `str.format`, so it may use only two placeholders: `{query}` (the question) and `{expected_answer}`. Any other `{...}` breaks the call (`{actual_answer}` raises `KeyError`). The agent's answer is the previous message in the conversation.
- The SDK reads the verdict by substring: a reply containing "no" anywhere scores No, otherwise "yes" scores Yes, otherwise the verdict is None (recorded as `judge_error`). The judge's reply must therefore be one word, Yes or No; `CRITIC_PROMPT` ends with "Reply with one word: Yes or No."

## Adding a run by hand

1. Ask the agent every question in `questions.yaml`.
2. Append one row per question to `results.csv`, all sharing the same `run_id` and `run_date`.
3. Rows are append only. Past rows stay as written.

Column conventions:

- `agent_version`: `<label>@<fabric-sync commit SHA>`, for example `v0-baseline@abc1234`.
- `question_version`: the `version` of the question as asked.
- `agent_answer` and `agent_dax`: newlines replaced with ` | `.
- `data_fingerprint`: the Delta version of `lh_gold.dbo.fact_utterance`, from `DESCRIBE HISTORY`.

## Verdict codes

| Code | Meaning |
|---|---|
| `correct` | Right and complete. |
| `partial` | Right but incomplete or badly formatted. |
| `wrong` | Wrong answer. |
| `refused_ok` | Correct refusal of an out-of-scope question. |

`tests/test_eval_files.py` checks both files in CI.

## Attribution

Transcript passages in `questions.yaml` come from [Oyez](https://www.oyez.org), licensed under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Oyez does not endorse this project. Audio links point to [CourtListener](https://www.courtlistener.com) MP3s.
