# Hearing Evidence (Microsoft Fabric POC)

[![ci](https://github.com/spykeshivam/hearing-evidence-fabric/actions/workflows/ci.yml/badge.svg)](https://github.com/spykeshivam/hearing-evidence-fabric/actions/workflows/ci.yml)

A governed data product that turns court oral-argument recordings and transcripts into searchable, attributable evidence for litigation teams preparing for hearings. It answers questions like "what did counsel say about Section 230, and at what second of the recording?" and "how much of the hearing did the bench take?".

The transcripts and speaker labels come from Oyez; this project does not transcribe audio. The pipeline verifies each MP3, measures its length, checks that the transcript fits it, and links every turn to its second in the recording.

Every one of 6,061 speaker turns is attributed to a person and a side (petitioner, respondent, amicus or bench) and links to that second of the audio. Automated checks confirm that gold holds exactly the turns silver parsed.

## Data sources

Seventeen tech-related US Supreme Court oral arguments, drawn from the 29 candidate hearings listed in [`config/hearings.yaml`](config/hearings.yaml).

Inclusion rule: a case is included when it has exactly one oral argument, not shared with another docket, with one audio file linked on CourtListener.

How the 29 candidates become 17 hearings:

| Stage | Hearings | What happens |
| --- | --- | --- |
| Fetch | 29 | `fetch_and_stage.py` stages the CourtListener docket JSON for every candidate. It stages audio metadata, the MP3 and the Oyez files only for dockets with one linked audio file: 17. |
| Bronze | 29 dockets, 17 with audio | Loads every staged file as received: 29 rows in `brz_docket`, 17 in each audio and Oyez table. |
| Silver | 17 | Promotes only dockets whose MP3 passes the sha256 check. |

| Source | Provides | Licence |
| --- | --- | --- |
| [CourtListener](https://www.courtlistener.com/) (Free Law Project) | MP3 audio, docket record, audio metadata | Public court records; attribution requested |
| [Oyez](https://www.oyez.org/) | Speaker-labelled, timestamped transcripts; case data (parties, advocates, justices) | CC BY-NC 4.0 |

Raw Oyez files are not stored in this repository.

Transcripts and case data © Oyez (oyez.org), licensed under CC BY-NC 4.0; parsed and restructured for this project, which is not endorsed by Oyez. Audio and docket data from CourtListener, a project of the Free Law Project.

## Architecture

```mermaid
flowchart LR
    A[CourtListener + Oyez] -->|fetch_and_stage.py| B[S3 he-raw]
    B -->|OneLake shortcut| C[lh_bronze]
    C -->|gate: no blocking failure, and sha256 passed| D[lh_silver]
    D -->|gate: no blocking failure| E[lh_gold]
    E -->|Direct Lake| F[sm_hearing_evidence semantic model]
    F --> G[Power BI report]
    F --> H[Data agent]
```

A medallion pipeline in Microsoft Fabric: bronze keeps data as received with provenance, silver parses and validates it, gold serves a star schema and an evidence index. Each layer runs data-quality checks, and the next layer builds only when they pass.

## Getting started

### 1. Stage the data to S3

Requirements: Python 3.11+, [uv](https://docs.astral.sh/uv/), the AWS CLI with a profile named `he-uploader`, and a CourtListener API token.

```powershell
uv sync
copy .env.example .env      # set CL_TOKEN and HE_BUCKET
uv run python scripts/fetch_and_stage.py --no-upload   # dry run: fetch and build the manifest locally
uv run python scripts/fetch_and_stage.py               # fetch, upload to S3 and verify
uv run pytest                                          # validate staged files against the data contracts
```

- `CL_TOKEN`: a free CourtListener API token. Sign in at [courtlistener.com](https://www.courtlistener.com/), then get your token from your [profile's API page](https://www.courtlistener.com/profile/api/).
- `HE_BUCKET`: the name of your own private S3 bucket (region `eu-north-1`), with an IAM profile named `he-uploader` configured in the AWS CLI (`aws configure --profile he-uploader`) that has write access to it.

The script calls CourtListener's rate-limited API (5 calls a minute, 125 a day) and paces itself.

Data is staged in S3 to demonstrate reading external storage in place through a OneLake shortcut. The same files can be uploaded straight into the lakehouse `Files` area instead; the notebooks only need the path changed.

### 2. What lands in S3

Five files per hearing, plus one manifest per upload batch. A candidate with no linked audio lands as its docket JSON only.

| Path | Contents |
| --- | --- |
| `courtlistener/audio/` | Oral-argument MP3 |
| `courtlistener/dockets/` | CourtListener docket JSON |
| `courtlistener/audio_meta/` | CourtListener audio metadata JSON |
| `oyez/cases/` | Oyez case JSON |
| `oyez/transcripts/` | Oyez transcript JSON |
| `_manifests/batch=<UTC timestamp>/objects.csv` | Every file's sha256, size, source URL, licence and verified upload status |

Each run writes a new batch; the latest manifest row per file is the one to trust. Source contracts live in [`contracts/`](contracts/).

### 3. Build the pipeline in Fabric

Create a workspace on a Fabric capacity, three lakehouses with schemas enabled (`lh_bronze`, `lh_silver`, `lh_gold`), and an Amazon S3 shortcut in `lh_bronze` at `Files/he-raw`. Then run the notebooks in order:

| Layer | Notebook | What it does |
| --- | --- | --- |
| Bronze | [`nb_01_bronze_ingest`](fabric/nb_01_bronze_ingest.Notebook/notebook-content.py) | Loads the manifest and one row per source file (JSON kept verbatim, with provenance and lineage columns), incrementally. Verifies every MP3's sha256 against the manifest. |
| Silver | [`nb_02_silver`](fabric/nb_02_silver.Notebook/notebook-content.py) | Promotes only verified hearings. Builds speaker turns, hearings (with audio duration measured from the MP3) and case participants with their side. Checks timing, cross-source agreement and speaker resolution. |
| Gold | [`nb_03_gold`](fabric/nb_03_gold.Notebook/notebook-content.py) | Builds only from a passing silver run. Star schema at turn grain (`fact_utterance`, `dim_case`, `dim_hearing`, `dim_speaker`) plus `gold_evidence_index` for search. Checks keys, referential integrity and reconciliation. |

Each layer writes its check results to `ops.dq_results` in its own lakehouse, apart from the business tables in `dbo`, and stops on any blocking failure. Silver's gate reads `lh_bronze.ops.dq_results`; gold's gate reads `lh_silver.ops.dq_results`.

### 4. Power BI and data agent

[`sm_hearing_evidence`](fabric/sm_hearing_evidence.SemanticModel) is a Direct Lake semantic model over gold, with measures (Speaking Minutes, Turns, Words per Minute, Share of Hearing) and a row-level-security role for restricted matters. [`rpt_hearing_evidence`](fabric/rpt_hearing_evidence.Report) shows speaking time by case, side and speaker.

[`docs/semantic_model.md`](docs/semantic_model.md) documents the model's relationships, measures and the row-level-security role (`GeneralCounsel`).

[`da_hearing_evidence`](fabric/da_hearing_evidence.DataAgent) is a Fabric data agent (preview) over the semantic model that answers questions about speaking time, turns and speakers in natural language. It uses Azure OpenAI with cross-geo processing (check [`docs/decisions.md`](docs/decisions.md), 2026-11-12). It runs with no instructions; its first instructions are tracked in issue [#92](https://github.com/spykeshivam/hearing-evidence-fabric/issues/92). [`nb_04_agent_eval`](fabric/nb_04_agent_eval.Notebook/notebook-content.py) runs the question bank in [`eval/`](eval/) against the agent, with an LLM judge, and writes the results to `lh_gold.ops`.

In three identical runs, with every answer graded by hand, the agent passed 12, 13 and 11 of the 16 questions. Two questions failed in all three runs, and two others were regraded because their wording was at fault. [`docs/agent_eval.md`](docs/agent_eval.md) reports the runs, the hand grades and what they found.

## Limitations

- Seventeen hearings: findings are indicative only.
- Public data; the restricted matters are simulated.
- Outputs are research artefacts, not evidence. Oyez data is non-commercial.
- Timing is checked per hearing: the transcript's end must fall within 30 seconds of the audio's length. The alignment of single turns is not checked.
- No check compares silver's turn count with the turns in the source transcripts.
- The justices did not all sit in the same hearings, so total speaking time does not compare them fairly.
- 12 of the 29 candidates have no audio linked on CourtListener. All were argued between 2014 and 2021, so that period is thin.
- The check `restricted_flag_consistent` compares two tables built from the same list, so it cannot catch a wrong list ([#80](https://github.com/spykeshivam/hearing-evidence-fabric/issues/80)).
- CI skips the four tests that validate the raw files against the contracts, because the raw data is not in the repo. Those contracts are also checked in bronze.
- The Fabric items hold this workspace's ids, so a copy needs its own connections.
- The notebooks are run by hand; no pipeline orchestrates them ([#40](https://github.com/spykeshivam/hearing-evidence-fabric/issues/40)).
- The restricted-matter list is set in the gold notebook ([#38](https://github.com/spykeshivam/hearing-evidence-fabric/issues/38)).
- The rule that assigns an advocate's side has no unit tests.
- The `GeneralCounsel` role was tested by querying the semantic model as that role; it has not been tested with a real restricted user. Its filter on speaker names has not yet been tested ([#97](https://github.com/spykeshivam/hearing-evidence-fabric/issues/97)). It hides the audio links in the model, but the MP3s are public CourtListener files, so anyone who has a URL can play it.
- The data agent has not been tested with a restricted user; row-level security does not apply to the workspace account the evaluation runs used ([#89](https://github.com/spykeshivam/hearing-evidence-fabric/issues/89)).
- The evaluation has few runs, its ground truth is stored as values, and its judge is the agent itself ([#77](https://github.com/spykeshivam/hearing-evidence-fabric/issues/77)).

## What's next

- Run the three notebooks as a Fabric pipeline with alerting ([#40](https://github.com/spykeshivam/hearing-evidence-fabric/issues/40)).
- Reword eval questions Q8 and Q10 so that each states every rule its answer key depends on ([#88](https://github.com/spykeshivam/hearing-evidence-fabric/issues/88)).
- Test a shorter judge prompt to reduce missing verdicts ([#91](https://github.com/spykeshivam/hearing-evidence-fabric/issues/91)).
- Test the data agent and the `GeneralCounsel` role with a restricted user ([#89](https://github.com/spykeshivam/hearing-evidence-fabric/issues/89)).
- Record the model behind the agent and the judge in the eval results ([#90](https://github.com/spykeshivam/hearing-evidence-fabric/issues/90)).

Design choices and their reasons are logged in [`docs/decisions.md`](docs/decisions.md); the semantic model is documented in [`docs/semantic_model.md`](docs/semantic_model.md).

## Licence

The code is licensed under the [MIT licence](LICENSE). The licence covers the code only. Oyez transcripts and case data stay under CC BY-NC 4.0, and CourtListener data under CourtListener's own terms. The repository holds no Oyez source files; `eval/questions.yaml` and `eval/results.csv` quote a few transcript passages, which stay under CC BY-NC 4.0.
