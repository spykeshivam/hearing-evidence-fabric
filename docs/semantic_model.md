# Semantic model: `sm_hearing_evidence`

This page describes the TMDL files in
[`fabric/sm_hearing_evidence.SemanticModel/definition/`](../fabric/sm_hearing_evidence.SemanticModel/definition/).

## 1. What it is

`sm_hearing_evidence` is a Power BI semantic model in Direct Lake mode over the lakehouse
`lh_gold`. `expressions.tmdl` defines the source `DirectLake - lh_gold` (the OneLake path of
`lh_gold`), and every table's partition is `mode: directLake` on that source, schema `dbo`.

Direct Lake reads the gold Delta tables in OneLake directly, with no import copy.

## 2. Tables

| Table | Role | Grain |
| --- | --- | --- |
| `fact_utterance` | Fact | One speaker turn. Holds the keys, `side`, `is_amicus`, timings, `word_count` and the transcript `text`. |
| `dim_case` | Dimension | One case (docket). Holds `is_restricted`, the RLS flag. |
| `dim_hearing` | Dimension | One oral argument, with its MP3 link and durations. The dataset has one hearing per case. |
| `dim_speaker` | Dimension | One person (justice or advocate), case-independent, plus an `Unknown` row with key -1. |
| `gold_evidence_index` | Serving table | One utterance, denormalised for search: text, speaker, side, a timestamped `audio_link` and an `evidence_hash` (sha2-256 of docket, speaker id, side, start, stop and text). |

The grain of each table is set in [`nb_03_gold`](../fabric/nb_03_gold.Notebook/notebook-content.py).

## 3. Relationships

| From | To | Cardinality | Filter direction |
| --- | --- | --- | --- |
| `fact_utterance[case_key]` | `dim_case[case_key]` | Many-to-one | Single |
| `fact_utterance[speaker_key]` | `dim_speaker[speaker_key]` | Many-to-one | Single |
| `fact_utterance[hearing_key]` | `dim_hearing[hearing_key]` | Many-to-one | Single |
| `gold_evidence_index[docket]` | `dim_case[docket]` | Many-to-one | Single |

`relationships.tmdl` sets only the columns, so every relationship uses the TMDL defaults:
many-to-one, single direction, active.

Filters flow from the dimensions to the fact: a slicer on `dim_case` filters `fact_utterance`
and `gold_evidence_index`.

## 4. Measures

All five measures live on `fact_utterance`.

**Speaking Minutes**: total speaking time of the turns in the current filter, in minutes.

```dax
DIVIDE ( SUM ( fact_utterance[duration_s] ), 60 )
```

**Turns**: number of speaker turns in the current filter.

```dax
COUNTROWS ( fact_utterance )
```

**Share of Hearing** (format `0.00%`): the current selection's speaking minutes as a share of
all speaking minutes in the same case. `REMOVEFILTERS ()` clears every filter (speaker, side,
role) and `VALUES ( dim_case[docket] )` restores the case, so the denominator is the whole
hearing. The model has one hearing per case, so the case total is the hearing total.

```dax
DIVIDE (
    [Speaking Minutes],
    CALCULATE (
        [Speaking Minutes],
        REMOVEFILTERS (),
        VALUES ( dim_case[docket] )
    )
)
```

**Words per Minute**: words spoken divided by speaking minutes, for the current filter.

```dax
DIVIDE ( SUM ( fact_utterance[word_count] ), [Speaking Minutes] )
```

**Audio Link** (data category Web URL): the recording's MP3 link at the second the turn starts,
for example `...mp3#t=6827`. It returns a value when exactly one turn is in the current filter,
and blank otherwise. `RELATED` reads the link from the turn's row in `dim_hearing`.

```dax
IF (
    COUNTROWS ( fact_utterance ) = 1,
    MAXX (
        fact_utterance,
        RELATED ( dim_hearing[mp3_url] ) & "#t=" & FORMAT ( INT ( fact_utterance[start_s] ), "0" )
    )
)
```

## 5. Hidden columns

| Table | Hidden columns |
| --- | --- |
| `fact_utterance` | `utterance_key`, `case_key`, `speaker_key`, `hearing_key`, `duration_s` |
| `dim_case` | `case_key` |
| `dim_hearing` | `hearing_key`, `case_key` |
| `dim_speaker` | `speaker_key` |

Surrogate keys and the raw `duration_s` are plumbing: the keys exist for relationships and
`duration_s` feeds the measures. Report users work with names (case, speaker, side) and with
the measures.

## 6. Security

The role `GeneralCounsel` (`roles/GeneralCounsel.tmdl`) has read permission and three table filters:

```dax
dim_case: [is_restricted] == false()
dim_hearing: LOOKUPVALUE(dim_case[is_restricted], dim_case[docket], dim_hearing[docket]) == FALSE()
dim_speaker: NOT ISEMPTY(FILTER(RELATEDTABLE(fact_utterance), RELATED(dim_case[is_restricted]) == FALSE()))
```

How the filter flows:

- `dim_case` shows unrestricted cases only.
- `fact_utterance` follows through `case_key`, so restricted turns, with their
  `text`, drop out of every query and measure, including the denominator of Share of Hearing.
- `gold_evidence_index` follows through `docket`, so restricted snippets drop out of search.
- `dim_hearing` sits on the "one" side of a single-direction relationship to the fact, so the
  `dim_case` filter does not reach it. Its own filter looks up each hearing's case and keeps
  only unrestricted ones, so restricted hearings' `docket` and `mp3_url` (the full recording)
  are hidden. If the lookup finds no case row, it returns blank, and `==` treats blank as
  unequal to `FALSE()`, so the hearing stays hidden.
- `dim_speaker` keeps a speaker only if they have at least one turn in an unrestricted case,
  so advocates who appear only in a restricted case are hidden. A speaker who also appears in
  an unrestricted case, such as a justice, stays visible. Every turn of a hidden speaker is
  already restricted, so this filter removes no further turns.

The role has no members. It was tested on 2026-12-28 by querying `sm_hearing_evidence` from a
notebook with `sempy.fabric.evaluate_dax`, with and without `role="GeneralCounsel"` (issue
[#97](https://github.com/spykeshivam/hearing-evidence-fabric/issues/97)). "Test as role" in the
Fabric UI does not work for this model, because it does not support Single Sign-On.

| | Owner | GeneralCounsel |
| --- | --- | --- |
| Hearings | 17 | 15 |
| Cases | 17 | 15 |
| Speaker turns | 6,061 | 5,005 |
| Evidence index rows | 6,061 | 5,005 |
| `dim_speaker` rows | 52 | 47 |

The role hides 21-1496 and 23-970, the two restricted matters, from `dim_case` and
`dim_hearing`, and their turns and evidence rows follow from `dim_case`. From `dim_speaker` it hides
five rows: the four advocates whose turns are all in the restricted matters, and the `Unknown`
row, which has no turns. These are exactly the speakers with no turn in an unrestricted case.

Limit: RLS applies to users with Viewer access or read permission on the model. Workspace
Admin, Member and Contributor users see every row.

## 7. Version control

The semantic model is version-controlled as TMDL, so measures, relationships and RLS rules are
reviewed in pull requests like any other code. The model's logic isn't hidden inside a UI.

| File | Holds |
| --- | --- |
| `tables/*.tmdl` | One file per table: columns, types, hidden flags, measures, Direct Lake partition |
| `relationships.tmdl` | The relationships between tables |
| `roles/GeneralCounsel.tmdl` | The RLS role and its table filters |
| `expressions.tmdl` | The Direct Lake source: OneLake path of `lh_gold` |
| `model.tmdl` | Model settings and the list of tables and roles |
| `database.tmdl` | Compatibility level |

Changes flow: Fabric workspace -> `fabric-sync` (workspace commit through Source control) ->
pull request -> `main`. After the merge, `fabric-sync` is fast-forwarded to `main` and the
workspace pulls the update.

## 8. How to inspect it in Fabric

- Open the semantic model, choose **Open data model**, and browse the **Data** pane. Measures
  carry a calculator icon.
- Or open **DAX query view** and run:

```dax
EVALUATE INFO.VIEW.MEASURES()
```
