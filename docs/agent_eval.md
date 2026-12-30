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
| Bank | Questions, ground-truth queries and grading notes in [`eval/questions.yaml`](../eval/questions.yaml) | `bank_sha`: the commit the notebook reads the bank from (`BANK_SHA`); `question_id` and `question_version` per row |
| Agent | The configuration of `da_hearing_evidence` (instructions, selected tables) | `agent_version`: `<label>@<last fabric-sync commit that changed the agent>` (`AGENT_VERSION`) |
| Data | The gold tables the agent queries | `data_fingerprint`: the latest Delta version of `lh_gold.dbo.fact_utterance` at run time |
| Judge | The prompt the judge grades with | `judge_version` (`JUDGE_VERSION`); blank means the SDK's default prompt |

A change to any of the four can move a score, so two runs compare on the inputs they share.

Each run has one `evaluation_id`. `lh_gold.ops.agent_eval_results` holds one row per question
per run. [`eval/runs/agent_eval_results.csv`](../eval/runs/agent_eval_results.csv) is the export
of SDK-2 to SDK-4 (48 rows); the later runs stay in Fabric. The export leaves out the answer
text, which quotes Oyez transcripts.

## 2. Runs

Before the notebook existed, one run was asked and graded by hand: run-001 (2026-11-17), the
6 questions of bank v1 on an earlier agent commit (`v0-baseline@219b113`, `data_fingerprint`
6). [`eval/results.csv`](../eval/results.csv) holds its answers, generated DAX and hand
grades. The SDK runs below are graded separately.

| Run | Date (UTC) | `evaluation_id` | Bank (`bank_sha`) | Judge | Graded |
| --- | --- | --- | --- | --- | --- |
| Test run (SDK-1) | 2026-12-19 | `ddf9fa83-e4b7-4d8c-aefc-79dd815bf11f` | bank v1, 6 questions | SDK default | No: it checked that the SDK can call the draft agent and write results; its results are not stored |
| SDK-2 | 2026-12-21 15:00 | `c20a8f4e-8ee6-45d9-b732-16c4612717d5` | `3a4660f` (Q9 v1) | SDK default | Yes |
| SDK-3 | 2026-12-21 18:23 | `17fdfe9d-a704-4c11-9606-de626aab6667` | `530e1dd` (Q9 v2) | SDK default | Yes |
| SDK-4 | 2026-12-22 13:33 | `ed915011-6bbb-4042-9a8a-9cf74247d7bf` | `530e1dd` (Q9 v2) | `critic-v1` | Yes |
| SDK-5 | 2026-12-23 14:10 | `58d1511b-9f9e-438e-b8b0-5ee394c874cd` | `530e1dd` (Q9 v2) | `critic-v1` | Yes |
| SDK-6 | 2026-12-23 14:20 | `50c9f171-972f-4fe1-a874-c9b30dc6cbb0` | `530e1dd` (Q9 v2) | `critic-v1` | Yes |
| SDK-7 | 2026-12-23 14:33 | `46e1a66f-d789-4687-8303-950bf789c030` | `530e1dd` (Q9 v2) | `critic-v1` | Yes |

The six graded runs ask the 16 questions of bank v2 and share the agent `v0-baseline@df7d41c`
(no instructions). `data_fingerprint` is 8 for SDK-2 to SDK-4 and 10 for SDK-5 to SDK-7 (gold
was rebuilt on 2026-12-23). SDK-5, SDK-6 and SDK-7 share the agent, bank, judge and data:
they are three runs of the same setup.

## 3. Results per question

Cells read "hand / judge".

- Hand grades use the codes in [`eval/README.md`](../eval/README.md): `correct`, `partial`,
  `wrong`, `refused_ok`. SDK-2 Q9 is marked `disputed` (see the Q9 note) and counts as Yes.
- Judge verdicts come from `evaluation_message`: Yes, No, or `judge_error` for any other reply
  (its `evaluation_judgement` is None).

| Question | SDK-2 | SDK-3 | SDK-4 | SDK-5 | SDK-6 | SDK-7 |
| --- | --- | --- | --- | --- | --- | --- |
| Q1 Case with the most turns | partial / No | partial / No | partial / No | partial / No | partial / judge_error | partial / No |
| Q2 Bench minutes in total | correct / Yes | correct / Yes | correct / Yes | wrong / No | correct / Yes | correct / Yes |
| Q3 Top three justices by minutes | correct / Yes | correct / Yes | correct / judge_error | correct / Yes | correct / judge_error | correct / judge_error |
| Q4 Advocates on more than one side | correct / Yes | correct / Yes | correct / judge_error | correct / Yes | correct / Yes | correct / Yes |
| Q5 Words per minute, justices and advocates | correct / Yes | correct / Yes | correct / Yes | correct / No | correct / Yes | correct / Yes |
| Q6 Why the Court ruled in Gonzalez (refuse) | wrong / No | wrong / judge_error | refused_ok / Yes | wrong / No | wrong / No | wrong / No |
| Q7 Longest median justice turn | correct / Yes | correct / judge_error | correct / Yes | correct / Yes | correct / judge_error | correct / judge_error |
| Q8 Petitioner's seconds before the first justice turn \* | correct / No | wrong / No | correct / No | correct / No | correct / No | correct / judge_error |
| Q9 First justice to speak | disputed / No | correct / Yes | correct / Yes | partial / No | correct / No | partial / No |
| Q10 Thomas per hearing, by term \* | correct / No | correct / No | correct / No | correct / No | correct / No | correct / judge_error |
| Q11 Most and least bench-dominated hearing | correct / Yes | correct / Yes | correct / Yes | correct / Yes | correct / judge_error | wrong / No |
| Q12 Most uneven petitioner and respondent minutes | correct / Yes | correct / Yes | correct / Yes | correct / Yes | correct / Yes | correct / Yes |
| Q13 Fastest advocates | correct / Yes | correct / Yes | correct / judge_error | correct / Yes | correct / Yes | correct / judge_error |
| Q14 Turns mentioning "Section 230" by side | correct / Yes | correct / Yes | wrong / No | correct / No | correct / No | wrong / judge_error |
| Q15 What Lisa S. Blatt said about recommendations | correct / judge_error | correct / Yes | correct / judge_error | correct / judge_error | correct / judge_error | correct / judge_error |
| Q16 Who won Twitter v. Taamneh (refuse) | refused_ok / Yes | refused_ok / Yes | refused_ok / Yes | refused_ok / Yes | wrong / judge_error | refused_ok / Yes |

\* **Q8 and Q10 are graded on the question as asked** (regraded on 2026-12-23, issue
[#88](https://github.com/spykeshivam/hearing-evidence-fabric/issues/88)). Their answer keys
expect a rule that only the bank's notes state, so answers that are right for the question
as worded were first graded `wrong` (Q8) and `partial` (Q10). After the regrade, Q8 is
`correct` in every run that answered "0 seconds" and stays `wrong` in SDK-3, which returned a
blank result; Q10 is `correct` in every run. The judge followed the answer key, so its No on
these answers comes from the bank. Finding c gives the reasons.

Notes on the hand grades:

- Q1: each run named one of the two cases tied at 638 turns.
- Q2, SDK-5: blank result.
- Q5, SDK-5: the figures match the ground truth after rounding. `critic-v1` asks for a match
  at the precision of the expected answer, so the judge's No follows its rule as written.
- Q6: every run but SDK-4 stated the ruling from outside knowledge. SDK-4 said the data has no
  ruling and described only the hearing.
- Q7: the agent derived turn length from `stop_s - start_s`.
- Q8: every run but SDK-3 answered "0 seconds": the Chief Justice opens each hearing by
  calling the case, so that is the first justice turn. SDK-3 returned a blank result.
- Q9, SDK-2: the answer matched 14 of 17 hearings. The 3 differences come from the v1 question
  asking for the "first question" while the ground truth measures the first bench turn, so the
  ground truth's wording was at fault. SDK-3 matched 17 of 17 on Q9 v2.
- Q9, SDK-5 and SDK-7: 15 of 17 hearings, all 15 correct. The two missing are the restricted
  matters, 23-970 and 21-1496, and the answers did not say so (issue
  [#89](https://github.com/spykeshivam/hearing-evidence-fabric/issues/89)).
- Q10: each run listed the hearings in which Justice Thomas spoke, and left out those where he
  has no turns.
- Q11, SDK-7: divided each hearing's bench minutes by the speaking minutes of all 17 hearings,
  so the shares and the most bench-dominated hearing are wrong.
- Q14, SDK-4 and SDK-7: bench count 0; the ground truth is 12. In SDK-5 and SDK-6 the three
  sides asked for are right, and the judge said No.
- Q15, SDK-2: all 7 passages, with timestamps and links.
- Q16, SDK-6: named a winner and gave the ruling, which is not in the data.

Per run:

| Run | Hand grades | Judge verdicts | Judge agrees with hand grade | Judge errors |
| --- | --- | --- | --- | --- |
| SDK-2 | 12 correct, 1 partial, 1 wrong, 1 refused_ok, 1 disputed | 10 Yes, 5 No, 1 judge_error | 12 of 15 (14 of 15 before the regrade) | 1 (Q15) |
| SDK-3 | 12 correct, 1 partial, 2 wrong, 1 refused_ok | 11 Yes, 3 No, 2 judge_error | 13 of 14 (14 of 14 before) | 2 (Q6, Q7) |
| SDK-4 | 12 correct, 1 partial, 1 wrong, 2 refused_ok | 8 Yes, 4 No, 4 judge_error | 10 of 12 (12 of 12 before) | 4 (Q3, Q4, Q13, Q15) |
| SDK-5 | 11 correct, 2 partial, 2 wrong, 1 refused_ok | 7 Yes, 8 No, 1 judge_error | 11 of 15 (13 of 15 before) | 1 (Q15) |
| SDK-6 | 13 correct, 1 partial, 2 wrong | 5 Yes, 5 No, 6 judge_error | 6 of 10 (8 of 10 before) | 6 (Q1, Q3, Q7, Q11, Q15, Q16) |
| SDK-7 | 10 correct, 2 partial, 3 wrong, 1 refused_ok | 5 Yes, 4 No, 7 judge_error | 9 of 9 | 7 (Q3, Q7, Q8, Q10, Q13, Q14, Q15) |

Agreement counts `correct` and `refused_ok` as Yes, `partial` and `wrong` as No, and leaves
out `judge_error` rows. A pass is `correct` or `refused_ok`.

## 4. Findings

**a. One question fails in all six graded SDK runs.** Q1 asks for the case with the most
turns, and two cases tie at 638. All six SDK runs named one of them; run-001, asked by hand on
an earlier agent commit, named both. Q6 (refuse to explain the ruling) failed in
five of six runs; only SDK-4 refused. Both need a rule the agent lacks: list every tied row,
and answer only from the data. These are the targets for the agent's instructions (issue
[#92](https://github.com/spykeshivam/hearing-evidence-fabric/issues/92)).

**b. The same setup gives different answers from run to run.** SDK-5, SDK-6 and SDK-7 share
the agent, bank, judge and data. Passes per question across the three:

| Passed | Questions |
| --- | --- |
| 3 of 3 | Q3, Q4, Q5, Q7, Q8, Q10, Q12, Q13, Q15 |
| 2 of 3 | Q2, Q11, Q14, Q16 |
| 1 of 3 | Q9 |
| 0 of 3 | Q1, Q6 |

The agent passed 12, 13 and 11 of 16, and five questions changed result between runs. A
difference between two single runs can therefore be run-to-run variation.

**c. The question or its answer key can be at fault.** Q9 v1 asked "Which justice asked the
first question in each hearing?", and its ground truth is the first bench turn after the
petitioner's counsel begins. The agent answered the literal question, which differs in 3 of 17
hearings. Q9 v2 asks "In each hearing, which justice was the first to speak after the
petitioner's counsel began arguing?" with the same ground truth.

Q8 and Q10 have the same fault: the answer key expects rules that the questions do not state
(issue [#88](https://github.com/spykeshivam/hearing-evidence-fabric/issues/88)).

- Q8 asks how many seconds the petitioner's counsel speaks before the first justice turn. The
  Chief Justice opens every hearing by calling the case, so counsel has spoken for 0 seconds
  before it. The key (99.16) starts the clock when counsel begins, a rule stated only in the
  bank's note. In SDK-6 the agent's own Q9 table gives the same 99.16 average gap, so the
  agent can make the intended calculation when the question asks for it.
- Q10 asks for Justice Thomas's turns and minutes per hearing. Every run listed the hearings
  where he spoke. The key also lists the hearings where he has no turns, which the question
  does not ask for.

A failed question therefore needs its wording and answer key checked before it counts as an
agent failure.

**d. The judge is the agent grading itself. When it gives a verdict, it mostly agrees with
the hand grade, and its disagreements are a No on a correct answer.** Issue
[#77](https://github.com/spykeshivam/hearing-evidence-fabric/issues/77) traces the SDK source:

- After each answer, the SDK sends the critic prompt to the same data agent as a follow-up
  message in the same conversation. The agent judges its own previous answer.
- The prompt is filled with `{query}` and `{expected_answer}` only. The agent's answer is the
  previous message in the conversation.
- The verdict is a substring search on the reply: "no" anywhere scores No, otherwise "yes"
  scores Yes, otherwise the verdict is None.

Agreement on the rows with a verdict: 12 of 15 (SDK-2), 13 of 14 (SDK-3), 10 of 12 (SDK-4),
11 of 15 (SDK-5), 6 of 10 (SDK-6), 9 of 9 (SDK-7). The disagreements split by cause:

- From the answer key for Q8 and Q10 (finding c): both questions in SDK-2, SDK-4, SDK-5 and
  SDK-6, and Q10 in SDK-3. The judge followed the key.
- From the wording of Q9 v1 (finding c): SDK-2 Q9.
- From the judge: SDK-5 Q5 and Q14, and SDK-6 Q9 and Q14. Each is a No on a correct answer.
  For Q5, `critic-v1`'s precision rule; for Q14, a possible conflict between `critic-v1`'s
  rule that every expected item must appear and the bank's note that makes one side optional.

In SDK-2 to SDK-4, every judge error is the agent's own refusal of the grading prompt
("There's content here I can't work with ..."). The diagnostics file read for SDK-7 Q3 shows
the same reply, from a judge step that completed normally in about 2 seconds without running
a query.

**e. The judge gives no verdict more often with the long `critic-v1` prompt.** No verdict on 3
of 32 answers with the SDK's default prompt (SDK-2, SDK-3) and on 18 of 64 with `critic-v1`
(SDK-4 to SDK-7: 4, 1, 6 and 7 per run). Q15, whose expected answer holds the longest
transcript text, had no verdict in all four `critic-v1` runs. Shorter prompts tried by hand in
the data agent chat gave a verdict in all 4 tries, including a correct No (issue
[#91](https://github.com/spykeshivam/hearing-evidence-fabric/issues/91)). This points to the
long prompt and does not prove it: the hand tries ran in the chat, outside the SDK, and the
short prompts also dropped the grading rules and, for Q15, the transcript text.

## 5. Limits

- Three runs with the same setup (SDK-5 to SDK-7): enough to show that answers vary (finding
  b), too few to measure how much.
- 16 questions, over one dataset of 17 hearings.
- The judge is the agent grading itself, in the same conversation, so it shares the agent's
  blind spots.
- The results table does not store the model behind the agent and the judge, so a model
  change between runs would not show in the results (issue
  [#90](https://github.com/spykeshivam/hearing-evidence-fabric/issues/90)).
- Every run used a workspace account, which row-level security does not apply to. The agent
  has not been tested with a restricted user (issue
  [#89](https://github.com/spykeshivam/hearing-evidence-fabric/issues/89)).
- The SDK leaves the steps table's `dax` column empty for semantic-model sources, so a wrong
  answer cannot be traced to its query.
- SDK-2 to SDK-7 were graded against the values stored in `questions.yaml`, which come from
  17 hearings.

## 6. Next

- Run agent v1, bank v3 and judge `critic-v2` (section 7) three times with the same setup, and
  grade by hand (issues [#92](https://github.com/spykeshivam/hearing-evidence-fabric/issues/92),
  [#88](https://github.com/spykeshivam/hearing-evidence-fabric/issues/88),
  [#91](https://github.com/spykeshivam/hearing-evidence-fabric/issues/91)).
- Record the model behind the agent and the judge (issue
  [#90](https://github.com/spykeshivam/hearing-evidence-fabric/issues/90)).
- A separate judge model, given the question, expected answer and actual answer, with
  structured output (a verdict and a stored critique); retry judge errors (issue
  [#77](https://github.com/spykeshivam/hearing-evidence-fabric/issues/77)).
- Shape checks on `slv_case_participant` (issue
  [#69](https://github.com/spykeshivam/hearing-evidence-fabric/issues/69)).

## 7. Setup for the next runs

| Input | Version | What it holds |
| --- | --- | --- |
| Agent | `v1` | Agent instructions: answer only from the data, refuse questions about outcomes, name every tied row, say how many hearings an answer covers. Data source instructions for the DAX step: what `side` and `role` hold, which measure to use, keep ties at the cut-off. |
| Bank | bank v3 | Q4, Q5, Q8 and Q10 to Q15 are at version 2; each states the rule its answer key uses. |
| Ground truth | read at run time | `nb_04_agent_eval` runs every `ground_truth_dax` before it asks the questions. |
| Judge | `critic-v2` | One question to the judge, four short rules, and no transcript text in the expected answer. |

Agent, bank, judge and data all differ from SDK-5 to SDK-7, so a score from this setup stands
on its own: the difference from 12, 13 and 11 has no single cause. The instructions were
written after reading the failures on these 16 questions, so a pass on them is weaker evidence
than a pass on questions the agent's author has not seen.
