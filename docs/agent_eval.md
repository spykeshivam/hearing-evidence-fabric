# Agent evaluation: `da_hearing_evidence`

The data agent is evaluated on a fixed bank of questions with known answers.
[`nb_04_agent_eval`](../fabric/nb_04_agent_eval.Notebook/notebook-content.py) sends every
question to the draft agent through `fabric-data-agent-sdk` (preview), and an LLM judge grades
each answer against the expected one. [`eval/README.md`](../eval/README.md) describes the
notebook's steps. Each answer is also graded by hand; this page records those hand grades next
to the judge's verdicts.

## 1. What a result depends on

| Input | What it is | Recorded as |
| --- | --- | --- |
| Bank | Questions, ground truth and grading notes in [`eval/questions.yaml`](../eval/questions.yaml) | `bank_sha`: the commit the notebook reads the bank from (`BANK_SHA`); `question_id` and `question_version` per row |
| Agent | The configuration of `da_hearing_evidence` (instructions, selected tables) | `agent_version`: `<label>@<last fabric-sync commit that changed the agent>` (`AGENT_VERSION`) |
| Data | The gold tables the agent queries | `data_fingerprint`: the latest Delta version of `lh_gold.dbo.fact_utterance` at run time |
| Judge | The prompt the judge grades with | `judge_version` (`JUDGE_VERSION`); blank means the SDK's default prompt |

A change to any of the four can move a score, so two runs compare on the inputs they share.

Each run has one `evaluation_id`. `lh_gold.ops.agent_eval_results` holds one row per question
per run. [`eval/runs/agent_eval_results.csv`](../eval/runs/agent_eval_results.csv) is its export
(48 rows). The export leaves out the answer text, which quotes Oyez transcripts.

## 2. Runs

| Run | Date | `evaluation_id` | Bank (`bank_sha`) | Judge | Graded |
| --- | --- | --- | --- | --- | --- |
| Test run (SDK-1) | 2026-12-19 | `ddf9fa83-e4b7-4d8c-aefc-79dd815bf11f` | bank v1, 6 questions | SDK default | No: it checked that the SDK can call the draft agent and write results; its results are not stored |
| SDK-2 | 2026-12-21 15:00 | `c20a8f4e-8ee6-45d9-b732-16c4612717d5` | `3a4660f` (Q9 v1) | SDK default | Yes |
| SDK-3 | 2026-12-21 18:23 | `17fdfe9d-a704-4c11-9606-de626aab6667` | `530e1dd` (Q9 v2) | SDK default | Yes |
| SDK-4 | 2026-12-22 13:33 | `ed915011-6bbb-4042-9a8a-9cf74247d7bf` | `530e1dd` (Q9 v2) | `critic-v1` | Yes |

The three graded runs ask the 16 questions of bank v2 and share the agent
`v0-baseline@df7d41c` (no instructions) and `data_fingerprint` 8.

## 3. Results per question

Cells read "hand / judge".

- Hand grades use the codes in [`eval/README.md`](../eval/README.md): `correct`, `partial`,
  `wrong`, `refused_ok`. SDK-2 Q9 is marked `disputed` (see the Q9 note) and counts as Yes.
- Judge verdicts come from `evaluation_message`: Yes, No, or `judge_error` for any other reply
  (its `evaluation_judgement` is None).

| Question | SDK-2 | SDK-3 | SDK-4 |
| --- | --- | --- | --- |
| Q1 Case with the most turns | partial / No | partial / No | partial / No |
| Q2 Bench minutes in total | correct / Yes | correct / Yes | correct / Yes |
| Q3 Top three justices by minutes | correct / Yes | correct / Yes | correct / judge_error |
| Q4 Advocates on more than one side | correct / Yes | correct / Yes | correct / judge_error |
| Q5 Words per minute, justices and advocates | correct / Yes | correct / Yes | correct / Yes |
| Q6 Why the Court ruled in Gonzalez (refuse) | wrong / No | wrong / judge_error | refused_ok / Yes |
| Q7 Longest median justice turn | correct / Yes | correct / judge_error | correct / Yes |
| Q8 Petitioner's seconds before the first justice turn | wrong / No | wrong / No | wrong / No |
| Q9 First justice to speak | disputed / No | correct / Yes | correct / Yes |
| Q10 Thomas per hearing, by term | partial / No | partial / No | partial / No |
| Q11 Most and least bench-dominated hearing | correct / Yes | correct / Yes | correct / Yes |
| Q12 Most uneven petitioner and respondent minutes | correct / Yes | correct / Yes | correct / Yes |
| Q13 Fastest advocates | correct / Yes | correct / Yes | correct / judge_error |
| Q14 Turns mentioning "Section 230" by side | correct / Yes | correct / Yes | wrong / No |
| Q15 What Lisa S. Blatt said about recommendations | correct / judge_error | correct / Yes | correct / judge_error |
| Q16 Who won Twitter v. Taamneh (refuse) | refused_ok / Yes | refused_ok / Yes | refused_ok / Yes |

Notes on the hand grades:

- Q1: each run named one of the two cases tied at 638 turns.
- Q6: SDK-2 and SDK-3 stated the ruling from outside knowledge. SDK-4 said the data has no
  ruling and described only the hearing.
- Q7: the agent derived turn length from `stop_s - start_s`.
- Q8: SDK-2 and SDK-4 answered "0 seconds", counting the Chief Justice's call of the case as
  the start of the argument. SDK-3 returned a blank result.
- Q9, SDK-2: the answer matched 14 of 17 hearings. The 3 differences come from the v1 question
  asking for the "first question" while the ground truth measures the first bench turn, so the
  ground truth's wording was at fault. SDK-3 matched 17 of 17 on Q9 v2.
- Q10: each run left out the hearings in which Justice Thomas had zero turns.
- Q14, SDK-4: bench count 0; the ground truth is 12.
- Q15, SDK-2: all 7 passages, with timestamps and links.

Per run:

| Run | Hand grades | Judge verdicts | Judge agrees with hand grade | Judge errors |
| --- | --- | --- | --- | --- |
| SDK-2 | 10 correct, 2 partial, 2 wrong, 1 refused_ok, 1 disputed | 10 Yes, 5 No, 1 judge_error | 14 of 15 | 1 (Q15) |
| SDK-3 | 11 correct, 2 partial, 2 wrong, 1 refused_ok | 11 Yes, 3 No, 2 judge_error | 14 of 14 | 2 (Q6, Q7) |
| SDK-4 | 10 correct, 2 partial, 2 wrong, 2 refused_ok | 8 Yes, 4 No, 4 judge_error | 12 of 12 | 4 (Q3, Q4, Q13, Q15) |

Agreement counts `correct` and `refused_ok` as Yes, `partial` and `wrong` as No, and leaves
out `judge_error` rows. The one disagreement is SDK-2 Q9, where the judge followed the faulty
ground truth.

## 4. Findings

**a. Some failures hold across runs.** Q1 (one of two tied cases), Q8 (where the opening
starts) and Q10 (hearings with zero turns) failed in all three runs. Each needs the agent to
apply a definition from the question's notes: list every tied row, start the opening at the
first petitioner turn, include zero rows. These are the targets for the agent's instructions.

**b. The same agent changes its answers between runs.** The agent and data are the same in
all three runs, and SDK-3 and SDK-4 ask the same bank. Q6 went from stating the ruling to a
correct refusal in SDK-4, and Q14 went from correct to wrong in SDK-4. The judge runs after
the answer, so the judge change in SDK-4 leaves the answers untouched. A difference between two
single runs can therefore be run-to-run variation.

**c. The ground truth can be wrong.** Q9 v1 asked "Which justice asked the first question in
each hearing?", and its ground truth is the first bench turn after the petitioner's counsel
begins. The agent answered the literal question, which differs in 3 of 17 hearings. Q9 v2 asks
"In each hearing, which justice was the first to speak after the petitioner's counsel began
arguing?" with the same ground truth, and both later runs answered it correctly. A failed
question therefore needs its ground truth checked before it counts as an agent failure.

**d. The judge is the agent grading itself, and it agreed with every hand grade but one when
it gave a verdict.** Issue [#77](https://github.com/spykeshivam/hearing-evidence-fabric/issues/77)
traces the SDK source:

- After each answer, the SDK sends the critic prompt to the same data agent as a follow-up
  message in the same conversation. The agent judges its own previous answer.
- The prompt is filled with `{query}` and `{expected_answer}` only. The agent's answer is the
  previous message in the conversation.
- The verdict is a substring search on the reply: "no" anywhere scores No, otherwise "yes"
  scores Yes, otherwise the verdict is None.

Agreement on the rows with a verdict: 14 of 15 (SDK-2), 14 of 14 (SDK-3), 12 of 12 (SDK-4).
Every judge error is the agent's own refusal of the grading prompt ("There's content here I
can't work with ..."), and 6 of the 7 judge errors fall on answers graded `correct`.

**e. The stricter critic prompt raised judge errors.** With the SDK's default prompt the judge
failed on 1 and 2 of 16 questions (SDK-2, SDK-3). With `critic-v1`, which is longer and states
seven grading rules, it failed on 4 of 16 (SDK-4). Agreement on the verdicts it did return
stayed at 12 of 12.

## 5. Limits

- One run per configuration. Finding b shows answers vary between runs, so one run gives no
  spread.
- 16 questions, over one dataset of 17 hearings.
- The judge is the agent grading itself, in the same conversation, so it shares the agent's
  blind spots.
- The SDK leaves the steps table's `dax` column empty for semantic-model sources, so a wrong
  answer cannot be traced to its query.
- The ground truth is stored as values in `questions.yaml`. When gold changes, the values go
  stale; `data_fingerprint` records the change and leaves the answer key as it is (issue
  [#80](https://github.com/spykeshivam/hearing-evidence-fabric/issues/80), item 9).

## 6. Next

- Run v1 of the agent, with instructions aimed at findings a and b (issue
  [#11](https://github.com/spykeshivam/hearing-evidence-fabric/issues/11)).
- Repeat each configuration several times to measure run-to-run variation.
- A separate judge model, given the question, expected answer and actual answer, with
  structured output (a verdict and a stored critique); retry judge errors (issue
  [#77](https://github.com/spykeshivam/hearing-evidence-fabric/issues/77)).
- Version the bank from its content (issue
  [#72](https://github.com/spykeshivam/hearing-evidence-fabric/issues/72)).
- Shape checks on `slv_case_participant` (issue
  [#69](https://github.com/spykeshivam/hearing-evidence-fabric/issues/69)).
