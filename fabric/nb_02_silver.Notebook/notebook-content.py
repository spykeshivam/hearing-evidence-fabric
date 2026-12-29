# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "c49ecf7c-5905-4428-bc8b-7f170bae4451",
# META       "default_lakehouse_name": "lh_bronze",
# META       "default_lakehouse_workspace_id": "846c8817-872c-4a45-908c-5a04fc8d7ecd",
# META       "known_lakehouses": [
# META         {
# META           "id": "c49ecf7c-5905-4428-bc8b-7f170bae4451"
# META         },
# META         {
# META           "id": "830a3ca1-2f11-4d7d-aac0-bdd1cf825f39"
# META         }
# META       ]
# META     }
# META   }
# META }

# MARKDOWN ********************

# ## nb_02_silver: type, clean and resolve
# 
# Promotes verified hearings from bronze to `lh_silver`: parses the Oyez transcript JSON into speaker turns, builds one row per hearing with the audio duration measured from the MP3, and resolves every speaker to a case participant with a role and side.
# 
# **Inputs**
# - `lh_bronze.dbo.brz_*`: latest version of each raw file
# - `lh_bronze.ops.dq_results`: latest bronze check run
# - hearing MP3s through the bronze shortcut (duration via `mutagen`)
# 
# **Outputs** (`lh_silver`)
# - `dbo.slv_turn`: one speaker turn
# - `dbo.slv_hearing`: one oral argument
# - `dbo.slv_case_participant`: one person per case, with role and side
# - `ops.dq_results`
# 
# Every table carries `_run_id`, the id of the notebook run that wrote it; `dq_results` rows carry the same id.
# 
# **Gate**: builds only if the latest bronze check run has no blocking failure, and promotes only dockets whose MP3 sha256 check passed in that run. Stops if no docket is verified.
# 
# **Checks** (error stops the run, warn is logged only)
# - each hearing has turns, and every turn has stop >= start (error)
# - last transcript stop within 30 s of the measured audio duration (error)
# - reported duration within 30 s of the measured duration (warn)
# - speaker-name null rate below 5% (warn)
# - at least 95% of turns resolve to a case participant (error)
# - every advocate has a known side (warn)
# - each case has 1 to 9 justices (error), and a full bench of 9 (warn)
# - each case has at least one petitioner-side and one respondent-side advocate (error)
# - no person is listed twice in one case in the Oyez data (error)
# 
# **Run**: default lakehouse `lh_bronze`, Run all, after a passing bronze run. The first cell installs `mutagen`, which restarts the Python session; the setup cell after it sets `RUN_ID` and the shared definitions.
# 
# **Layout**: a cell whose docstring starts with `definitions` holds only imports, schemas and functions. Those functions take their inputs as arguments, and read and write no tables or files. The cell after it reads the tables and calls them.


# CELL ********************

# Session setup: install libraries first, because %pip restarts the Python process
# and would wipe any variables defined before it.
%pip install mutagen -q

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
run setup.

One RUN_ID per notebook run, set before any table is written, so every silver table and
every check row from this run carry the same id. Comes after the %pip cell because that
cell restarts the Python session. Check docs/decisions.md, 2026-11-16 (run id) for more details.

Also defines the lakehouse names, the audio path and DQ_SCHEMA, the columns and types of
ops.dq_results, for the cells below.
"""
import uuid
from datetime import datetime, timezone

RUN_ID = str(uuid.uuid4())
RUN_STARTED_AT = datetime.now(timezone.utc)
BRZ = "lh_bronze.dbo"
SLV = "lh_silver.dbo"
BRZ_OPS = "lh_bronze.ops"   # check logs sit in each lakehouse's ops schema
SLV_OPS = "lh_silver.ops"
AUDIO_ROOT = "/lakehouse/default/Files/he-raw/"   # shortcut mounted as a local path (default lakehouse = lh_bronze)
DQ_SCHEMA = "check_id string, layer string, table_name string, status string, " \
            "observed string, expected string, severity string, run_id string, checked_at timestamp"
print("run:", RUN_ID)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
definitions: promotion gate.

Picks the newest row per source file, and reads the bronze check log to decide which
dockets silver may use. Also holds the imports and helpers the later definitions cells use.
"""
from pyspark.sql import functions as F, Window
from pyspark.sql.types import *


def docket_from(column):
    """Return a column with the docket number (e.g. 23-970) found in a file key or check id."""
    return F.regexp_extract(column, r"(\d{2}-\d+)", 1)


def latest_per_file(df, version_col):
    """
    Return the newest row of each source file, by version_col, with its docket number.

    Bronze is append-only: a source file re-fetched with different content (new sha256)
    adds a new row and never overwrites history. This window function keeps the newest
    row per s3_key (the "latest record per key" deduplication pattern), and derives the
    docket number, the natural key that joins CourtListener and Oyez data.
    """
    w = Window.partitionBy("s3_key").orderBy(F.col(version_col).desc())  # group per file, newest first
    return (df.withColumn("_rn", F.row_number().over(w))      # 1 = newest version of the file
            .filter("_rn = 1").drop("_rn")
            .withColumn("docket", docket_from("s3_key")))


def latest_run_id(dq):
    """Return the run_id of the most recent check run in a dq_results table."""
    return dq.orderBy(F.col("checked_at").desc()).first()["run_id"]


def blocking_failures(dq, run_id):
    """Return the check ids of every error-level FAIL in one check run."""
    return [r.check_id for r in
            dq.filter((F.col("run_id") == run_id) & (F.col("status") == "FAIL")
                      & (F.col("severity") == "error"))
              .select("check_id").collect()]


def verified_dockets_in(dq, run_id):
    """Return one row per docket whose MP3 sha256 check passed in one check run."""
    return (dq.filter((F.col("run_id") == run_id)
                      & F.col("check_id").startswith("audio_sha256_")
                      & (F.col("status") == "PASS"))
              .select(docket_from("check_id").alias("docket")).distinct())


def with_lineage(df, run_id):
    """Add the lineage columns: when silver was built, and which run built it."""
    return (df.withColumn("_processed_at", F.current_timestamp())
              .withColumn("_run_id", F.lit(run_id)))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
promotion gate.

Silver is built only from bronze data that passed integrity verification.
Bronze accepts everything "as received"; promotion to silver is the controlled step.
"""
def latest(table):
    """Read a bronze table and return the newest version of each source file in it."""
    return latest_per_file(spark.table(f"{BRZ}.{table}"), "_ingested_at")


# The data-quality log is the evidence used to decide promotion.
# Only the most recent verification run counts: an old PASS must not vouch for new bytes.
dq = spark.table(f"{BRZ_OPS}.dq_results")
last_run = latest_run_id(dq)

# Run-level gate (same shape as gold's): the latest bronze run must have no error-level
# FAIL on any check, hash or contract. Check docs/decisions.md, 2026-11-16 for more details.
blocking = blocking_failures(dq, last_run)
if blocking:
    raise AssertionError(f"Silver blocked: bronze run {last_run} failed {blocking}")
print(f"Bronze run {last_run} passed its blocking checks.")

# Docket-level gate: MP3 sha256 equals the fingerprint recorded at download time (chain of custody).
dockets_verified = verified_dockets_in(dq, last_run)

verified_dockets = [r.docket for r in dockets_verified.collect()]
print("verified dockets:", verified_dockets)
if not verified_dockets:
    raise AssertionError(f"Silver blocked: bronze run {last_run} verified no hearing")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
definitions: speaker turns.

The part of Oyez's transcript JSON that silver reads, and the function that parses it.
"""
# Explicit schema = the subset of Oyez's JSON this layer depends on (a consumer-side contract).
# from_json ignores fields not listed, so new upstream fields never break the load (schema drift);
# a renamed field arrives as NULL, which a data-quality check must catch.
turn_t = StructType([
    StructField("speaker", StructType([StructField("name", StringType()),
                                       StructField("identifier", StringType())])),
    StructField("start", DoubleType()),                 # seconds from the start of the audio
    StructField("stop", DoubleType()),
    StructField("text_blocks", ArrayType(StructType([StructField("text", StringType())])))])
doc_t = StructType([StructField("transcript", StructType([
    StructField("sections", ArrayType(StructType([StructField("turns", ArrayType(turn_t))])))]))])


def parse_turns(transcripts):
    """
    Return one row per speaker turn (docket, section_idx, turn_idx).

    transcripts has one row per hearing: docket, payload (the Oyez transcript JSON as text),
    sha256 and _source_file. The last two are carried onto every turn as lineage.
    """
    return (transcripts
        .withColumn("j", F.from_json("payload", doc_t))     # semi-structured text -> typed nested struct
        # posexplode turns an array into rows and keeps the position, which becomes part of the key
        .select("docket", "sha256", "_source_file",
                F.posexplode("j.transcript.sections").alias("section_idx", "sec"))
        .select("docket", "sha256", "_source_file", "section_idx",
                F.posexplode("sec.turns").alias("turn_idx", "t"))
        .select("docket", "section_idx", "turn_idx",
                F.col("t.speaker.name").alias("speaker_name"),
                F.col("t.speaker.identifier").alias("speaker_id"),        # Oyez's stable person id: used for entity resolution later
                F.col("t.start").alias("start_s"),
                F.col("t.stop").alias("stop_s"),
                F.concat_ws(" ", "t.text_blocks.text").alias("text"),   # join a turn's text blocks into one string
                F.col("sha256").alias("_source_sha256"),                # lineage: exact source bytes
                "_source_file"))                                        # lineage: source location

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
slv_turn, one row per speaker turn.

Grain: one speaker turn (docket, section_idx, turn_idx) in an oral-argument transcript.
Source: Oyez transcript JSON, stored verbatim in bronze and parsed here (schema-on-read).
Every row keeps the sha256 and path of the bronze file it came from (row-level lineage),
so any silver fact traces back to the exact source bytes.
"""
# promotion gate: the join keeps verified hearings only
transcripts = latest("brz_oyez_transcript").join(dockets_verified, "docket")
slv_turn = with_lineage(parse_turns(transcripts), RUN_ID)

# Validate before write: cache the built rows so the checks and the later write use the
# same data (Spark is lazy; without a cache the write would recompute it from bronze).
slv_turn = slv_turn.cache()
display(slv_turn.groupBy("docket").count())

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
definitions: hearings.

Picks the CourtListener and Oyez fields silver keeps, and joins them with the measured durations.
"""
def select_audio_fields(audio_meta):
    """Return the reported duration and MP3 link per docket from CourtListener's audio JSON."""
    # get_json_object pulls single scalar fields straight from JSON text by path.
    return audio_meta.select(
        "docket",
        F.get_json_object("payload", "$.duration").cast("int").alias("reported_duration_s"),  # provider's claim
        F.concat(F.lit("https://storage.courtlistener.com/"),
                 F.get_json_object("payload", "$.local_path_mp3")).alias("mp3_url"),  # deep-link target
        F.col("sha256").alias("_audio_meta_sha256"))


def select_case_fields(oyez_cases):
    """Return the case name, term and parties per docket from the Oyez case JSON."""
    return oyez_cases.select(
        "docket",
        F.get_json_object("payload", "$.name").alias("case_name"),
        F.get_json_object("payload", "$.term").alias("term"),
        F.get_json_object("payload", "$.first_party").alias("first_party"),
        F.get_json_object("payload", "$.second_party").alias("second_party"),
        "licence_id")                                            # licence travels with the data


def build_hearings(audio_meta, oyez_cases, measured):
    """
    Return one row per hearing, joining the three inputs on docket.

    measured has docket and measured_duration_s, for verified audio only. The inner joins
    keep only dockets present in all three, so the promotion gate holds.
    """
    return (select_case_fields(oyez_cases)
            .join(select_audio_fields(audio_meta), "docket")
            .join(measured, "docket"))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
slv_hearing, one row per oral-argument hearing.

Grain: one hearing (docket). Conforms two independent sources on the docket number:
CourtListener gives the audio and its reported metadata; Oyez gives the case.
Audio duration is MEASURED from the MP3 itself: CourtListener's reported duration was
found to understate 21-1333 and 21-1496 by about 22 minutes, so the provider's value is kept only
as a monitored signal, never as the source of truth.
"""
import mutagen


def measure_duration(s3_key):
    """Read the MP3's frames/headers and return its real playing time in seconds."""
    return round(mutagen.File(AUDIO_ROOT + s3_key).info.length, 1)


# Measure only verified audio (one row per hearing, so a driver-side loop is fine).
# The MP3s stay in Files, read through the shortcut; silver reads only their duration.
# The newest manifest row per file counts, the same rule as everywhere else.
audio_rows = (latest_per_file(spark.table(f"{BRZ}.brz_object_manifest"), "batch_id")
              .filter("kind = 'audio'")
              .join(dockets_verified, "docket").select("docket", "s3_key").collect())
measured = spark.createDataFrame(
    [(r.docket, measure_duration(r.s3_key)) for r in audio_rows],
    "docket string, measured_duration_s double")

slv_hearing = with_lineage(
    build_hearings(latest("brz_audio_meta"), latest("brz_oyez_case"), measured), RUN_ID)
slv_hearing = slv_hearing.cache()
display(slv_hearing.groupBy("docket").count())

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
definitions: case participants.

The part of the Oyez case JSON that lists people, the rule that gives an advocate a side,
and the functions that turn the lists into rows.
"""
# Consumer-side schema: only the fields this layer depends on (unlisted fields are ignored).
person_t = StructType([StructField("name", StringType()), StructField("identifier", StringType())])
case_t = StructType([
    StructField("advocates", ArrayType(StructType([
        StructField("advocate", person_t),
        StructField("advocate_description", StringType())]))),   # e.g. "for the petitioners"
    StructField("heard_by", ArrayType(StructType([
        StructField("members", ArrayType(person_t))])))])           # the bench that heard the case


def advocate_side(description):
    """
    Return a column with the side an advocate argued for, from Oyez's free-text description.

    Keyword rules, first match wins: petitioner, respondent, amicus_other (an amicus
    supporting neither party, e.g. vacatur), unknown. Amici "supporting" a party are counted
    on that party's side, so speaking time by side stays meaningful.
    """
    desc = F.lower(description)
    return (F.when(desc.contains("petitioner"), "petitioner")
             .when(desc.contains("respondent"), "respondent")
             .when(desc.contains("amicus"), "amicus_other")
             .otherwise("unknown"))


def is_amicus(description):
    """Return a column that is true when an advocate's description names them an amicus."""
    return F.lower(description).contains("amicus")


def list_advocates(cases):
    """Return one row per advocate Oyez lists, with side and amicus flag. cases has docket and j (case_t)."""
    description = F.col("a.advocate_description")
    return (cases.select("docket", F.explode("j.advocates").alias("a"))
        .select("docket",
                F.col("a.advocate.identifier").alias("speaker_id"),
                F.col("a.advocate.name").alias("speaker_name"),
                F.lit("advocate").alias("role"),
                advocate_side(description).alias("side"),
                is_amicus(description).alias("is_amicus"),
                description.alias("role_description")))   # kept for audit


def list_justices(cases):
    """Return one row per justice on the bench that heard the case. cases has docket and j (case_t)."""
    return (cases.select("docket", F.explode("j.heard_by").alias("h"))
        .select("docket", F.explode("h.members").alias("m"))
        .select("docket",
                F.col("m.identifier").alias("speaker_id"),
                F.col("m.name").alias("speaker_name"),
                F.lit("justice").alias("role"),
                F.lit("bench").alias("side"),
                F.lit(False).alias("is_amicus"),
                F.lit(None).cast("string").alias("role_description")))


def parse_participants(oyez_cases):
    """
    Return every person as Oyez lists them, advocates and justices, repeats included.

    oyez_cases has docket and payload, the Oyez case JSON as one long text string. It is read
    using the map case_t into a column called j.
    """
    cases = oyez_cases.withColumn("j", F.from_json("payload", case_t))
    return list_advocates(cases).unionByName(list_justices(cases))


def one_row_per_person(participants):
    """Grain guard: keep one row per person per case."""
    return participants.dropDuplicates(["docket", "speaker_id"])

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
slv_case_participant, one row per person per case.

Grain: (docket, speaker_id). Resolves every person who can speak in a hearing to a role
(justice or advocate) and, for advocates, to the side they argued for. The join key is
Oyez's stable person identifier, the same id carried by every transcript turn, so speaker
resolution here is an exact key match, not fuzzy name matching.
"""
# Every person as Oyez lists them. Cached so the duplicate check reads the same rows as the dedup.
participants_raw = parse_participants(
    latest("brz_oyez_case").join(dockets_verified, "docket")).cache()

slv_case_participant = with_lineage(one_row_per_person(participants_raw), RUN_ID)
slv_case_participant = slv_case_participant.cache()

# Resolution rate: share of turns whose speaker is a known participant of that case.
turns = slv_turn
resolved = turns.join(slv_case_participant.select("docket", "speaker_id"), ["docket", "speaker_id"], "left_semi")
display(turns.groupBy("docket").count().withColumnRenamed("count", "turns")
        .join(resolved.groupBy("docket").count().withColumnRenamed("count", "resolved"), "docket")
        .withColumn("resolution_rate", F.round(F.col("resolved") / F.col("turns"), 3)))
display(slv_case_participant)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
definitions: silver data-quality checks.

Two kinds of function. The ones that summarise take silver DataFrames and return a small
DataFrame, one row per case or person. The ones named *_checks apply the pass rule and return check
results: (check_id, layer, table_name, status, observed, expected, severity).
"""
def check(check_id, table, ok, observed, expected, severity="error"):
    """Return one check result; 'error' blocks promotion, 'warn' is logged only."""
    return (check_id, "silver", table, "PASS" if ok else "FAIL",
            str(observed), str(expected), severity)


def hearing_grain_checks(hearings):
    """Grain (blocking): one row per docket in slv_hearing."""
    n, d = hearings.count(), hearings.select("docket").distinct().count()
    return [check("pk_unique_slv_hearing", "slv_hearing", n == d, n, d)]


def turn_stats(turns, hearings):
    """Return one row per hearing: turn count, badly ordered turns, last stop, null speakers, durations."""
    return (turns.groupBy("docket").agg(
                F.count("*").alias("turns"),
                F.sum(F.when(F.col("stop_s") < F.col("start_s"), 1).otherwise(0)).alias("bad_order"),
                F.max("stop_s").alias("last_stop_s"),
                F.avg(F.col("speaker_name").isNull().cast("int")).alias("null_speaker_rate"))
             .join(hearings.select("docket", "measured_duration_s", "reported_duration_s"), "docket"))


def turn_checks(stats):
    """Return the turn and duration checks of each hearing. stats is the collected rows of turn_stats."""
    results = []
    for r in stats:
        d = r.docket
        results.append(check(f"turns_nonempty_{d}", "slv_turn", r.turns > 0, r.turns, ">0"))
        # Validity: a turn cannot end before it starts
        results.append(check(f"turn_order_{d}", "slv_turn", r.bad_order == 0, r.bad_order, 0))
        # Integrity (blocking): the transcript timeline must fit the audio we actually hold
        results.append(check(f"duration_match_{d}", "slv_hearing",
                             abs(r.measured_duration_s - r.last_stop_s) <= 30,
                             round(r.last_stop_s, 1), f"{r.measured_duration_s} ±30s"))
        # Source metadata quality (monitored): the provider's reported duration vs measured
        results.append(check(f"reported_duration_{d}", "slv_hearing",
                             abs(r.measured_duration_s - r.reported_duration_s) <= 30,
                             r.reported_duration_s, f"{r.measured_duration_s} ±30s", severity="warn"))
        # Schema-drift sentinel: if Oyez renames the speaker field, from_json yields NULLs here
        results.append(check(f"speaker_null_rate_{d}", "slv_turn", r.null_speaker_rate < 0.05,
                             round(r.null_speaker_rate, 3), "<0.05", severity="warn"))
    return results


def resolution_counts(turns, participants):
    """Return, per docket, how many turns there are and how many have a known participant as speaker."""
    return (turns.groupBy("docket").agg(F.count("*").alias("turns"))
            .join(turns.join(participants, ["docket", "speaker_id"], "left_semi")   # left_semi = keep the rows of the left table that have a match in the right table. It returns only the left table’s columns.(turns) Nothing is added from participants.
                  .groupBy("docket").agg(F.count("*").alias("resolved")), "docket", "left")
            .fillna(0, ["resolved"])) # Prevent silent failure in case of no turns resolved for a case


def resolution_checks(counts):
    """At least 95% of each case's turns resolve to a participant. counts is the collected resolution_counts."""
    return [check(f"speaker_resolution_{r.docket}", "slv_case_participant",
                  r.resolved / r.turns >= 0.95, round(r.resolved / r.turns, 3), ">=0.95")
            for r in counts]


def advocate_side_checks(participants):
    """Every advocate has a known side. Unrecognisable side text breaks speaking time by side."""
    unknown_side = participants.filter("role = 'advocate' AND side = 'unknown'").count()
    return [check("advocate_side_known", "slv_case_participant", unknown_side == 0, unknown_side, 0,
                  severity="warn")]


def case_shape(participants):
    """Return one row per docket: number of justices, petitioner-side and respondent-side advocates."""
    return participants.groupBy("docket").agg(
        F.count(F.when(F.col("role") == "justice", 1)).alias("justices"),
        F.count(F.when((F.col("role") == "advocate") & (F.col("side") == "petitioner"), 1)).alias("petitioner"),
        F.count(F.when((F.col("role") == "advocate") & (F.col("side") == "respondent"), 1)).alias("respondent"))


def case_shape_checks(shape_rows, dockets):
    """
    Return the bench and both-sides checks of each case.

    shape_rows is the collected rows of case_shape. The loop runs over dockets, so a case with
    no participant rows at all is still checked. Check docs/decisions.md, 2026-12-28 (issue #69)
    for more details.
    """
    shape = {r.docket: r for r in shape_rows}
    results = []
    for d in sorted(dockets):
        justices_n, pet, resp = (shape[d].justices, shape[d].petitioner, shape[d].respondent) if d in shape else (0, 0, 0)
        # 1 to 8 justices is only a warning: recusals and vacancies shrink the bench
        results.append(check(f"case_has_bench_{d}", "slv_case_participant", justices_n == 9, justices_n, 9,
                             severity="warn" if 1 <= justices_n <= 9 else "error"))
        results.append(check(f"case_has_both_sides_{d}", "slv_case_participant", pet > 0 and resp > 0,
                             f"petitioner={pet}, respondent={resp}", "at least 1 each"))
    return results


def repeated_people(participants):
    """Return the (docket, speaker_id) pairs listed more than once, with their count."""
    return participants.groupBy("docket", "speaker_id").count().filter("count > 1")


def listed_once_checks(repeated_rows):
    """Grain (blocking): no person is listed twice in a case. repeated_rows is the collected repeated_people."""
    dups = sorted(f"{r.docket}/{r.speaker_id} x{r['count']}" for r in repeated_rows)
    return [check("participant_listed_once_per_case", "slv_case_participant", not dups, ", ".join(dups) or 0, 0)]

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
nb_02_silver | Checks cell: silver data-quality checks.

Proves the parsed transcript is internally valid, fits the measured audio, and that every
speaker resolves to a known participant of the case. Error-level failures stop the run
(fail loudly), so an invalid silver build is never consumed downstream. Results go to
lh_silver.ops.dq_results; each layer keeps its own log.
"""
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {SLV_OPS}")   # operational tables live apart from business data

# Summaries are computed in Spark, then a few rows per hearing come to the driver to be judged.
results = [
    *hearing_grain_checks(slv_hearing),
    *turn_checks(turn_stats(slv_turn, slv_hearing).collect()),
    *resolution_checks(resolution_counts(slv_turn, slv_case_participant).collect()),
    *advocate_side_checks(slv_case_participant),
    *case_shape_checks(case_shape(slv_case_participant).collect(), verified_dockets),
    # participants_raw, because dropDuplicates keeps an arbitrary row and a repeated person could lose a side
    *listed_once_checks(repeated_people(participants_raw).collect()),
]

out = spark.createDataFrame([(*r, RUN_ID, RUN_STARTED_AT) for r in results], DQ_SCHEMA)
out.write.mode("append").format("delta").saveAsTable(f"{SLV_OPS}.dq_results")
display(out.select("check_id", "status", "severity", "observed", "expected"))

failed = [r[0] for r in results if r[3] == "FAIL" and r[6] == "error"]
if failed:
    raise AssertionError(f"Silver verification failed: {failed}")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
publish.
Validate before write: this cell runs only if the checks cell raised nothing, so silver is
replaced only by a build that passed every blocking check. A failed run leaves the previous
silver tables in place.
"""
# Overwrite = an idempotent full rebuild from bronze: rerunning gives the same tables.
# Fine at this size; at scale, an incremental MERGE on the natural keys is the option.
for name, df in [("slv_turn", slv_turn), ("slv_hearing", slv_hearing),
                 ("slv_case_participant", slv_case_participant)]:
    df.write.mode("overwrite").option("overwriteSchema", "true").format("delta").saveAsTable(f"{SLV}.{name}")
    print(name, spark.table(f"{SLV}.{name}").count())

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

"""
preview every silver table.

Runs only after the checks cell passes (a failed check raises before this point), so what
is shown here is exactly what gold is allowed to consume.
"""

for t in [f"{SLV}.slv_hearing", f"{SLV}.slv_case_participant", f"{SLV}.slv_turn", f"{SLV_OPS}.dq_results"]:
    df = spark.table(t)
    print(f"=== {t}: {df.count()} rows | grain/columns: {df.columns}")
    # Lineage columns are hidden in the preview; they stay in the table
    display(df.drop(*[c for c in df.columns if c.startswith("_")]).limit(10))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
