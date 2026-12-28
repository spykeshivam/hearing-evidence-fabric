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
# META         }
# META       ]
# META     }
# META   }
# META }

# MARKDOWN ********************

# ## nb_01_bronze_ingest: land raw files in bronze
# 
# Loads every staged source file into `lh_bronze` as received: one row per file, JSON kept verbatim in `payload`, plus provenance (sha256, source URL, licence) and lineage columns (`_run_id`, `_ingested_at`). Tables are append-only.
# 
# **Inputs** (`Files/he-raw/`, the read-only S3 shortcut)
# - `_manifests/batch=*/objects.csv`: sha256 manifest of each fetch run
# - `courtlistener/dockets/`, `courtlistener/audio_meta/`, `oyez/cases/`, `oyez/transcripts/`: raw JSON
# - `courtlistener/audio/`: hearing MP3s
# - `_contracts/*.yaml`: data contracts
# 
# **Outputs** (`lh_bronze`)
# - `dbo.brz_object_manifest`, `dbo.brz_docket`, `dbo.brz_audio_meta`, `dbo.brz_oyez_case`, `dbo.brz_oyez_transcript`
# - `ops.dq_results`: one row per check
#
# Every table carries `_run_id`, the id of the notebook run that wrote it; `dq_results` rows carry the same id.
# 
# **Gate**: a file is loaded or hashed only if its latest manifest row has `upload_status = 'uploaded'`. Every other file is skipped and recorded as a FAIL. The run loads the remaining files, then stops at the audio check cell, so silver stays blocked.
# 
# **Checks** (error stops the run, warn is logged only)
# - every file is listed in the manifest and confirmed uploaded (error)
# - MP3 sha256 equals the manifest sha256 (error)
# - MP3 sha1 equals CourtListener's sha1 (warn)
# - each raw JSON payload matches its data contract (error)
# 
# **Run**: default lakehouse `lh_bronze`, Run all. Safe to rerun: batches and files already loaded (same `s3_key` and sha256) are skipped. The first cell sets `RUN_ID`.


# CELL ********************

"""
run setup.

One RUN_ID per notebook run, set before any table is written, so every bronze table and
every check row from this run carry the same id. Check docs/decisions.md, 2026-11-16
(run id) for more details.
"""
import uuid
from datetime import datetime, timezone

RUN_ID = str(uuid.uuid4())
RUN_STARTED_AT = datetime.now(timezone.utc)
print("run:", RUN_ID)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

df = (spark.read.option("header", True)
      .csv("Files/he-raw/_manifests/batch=*/objects.csv"))
print(df.count())
df.printSchema()
display(df)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# --- upload_status -------------------------------------
# Set by fetch_and_stage.py per file per batch (every batch re-lists all files):
#   uploaded       after syncing, the script checked S3 and found the file at the
#                  expected size: the only status that proves the file is in S3
#   size_mismatch  the file is in S3 but its size differs: partial or wrong upload
#   missing        the script checked S3 and did not find the file
#   not_attempted  dry run (--no-upload): manifest built, nothing sent. Its manifest
#                  still reaches S3 when a later real run syncs the stage folder
#   NULL           batch written before the upload_status column existed
# Rule: trust only the latest row per file with upload_status = 'uploaded'.
# Several sha256 values for one s3_key = the file's content changed between batches:
# normal if explained (deliberate re-fetch), an alarm if not.
# -------------------------------------------------------------------------------

from pyspark.sql import functions as F

print("batches:", df.select("batch_id").distinct().count())
print("distinct files:", df.select("s3_key").distinct().count())
df.groupBy("upload_status").count().show()
# Change detection: a file listed here has had more than one sha256, so its content changed.
df.groupBy("s3_key").agg(F.countDistinct("sha256").alias("n_hashes")).filter("n_hashes > 1").show()

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# For each changed file: every distinct version, when it was fetched, and which batches saw it
# it gives one row per distinct combination of hash, fetch time and size, not one row per hash.
changed = (df.groupBy("s3_key").agg(F.countDistinct("sha256").alias("n"))
             .filter("n > 1").select("s3_key"))
(df.join(changed, "s3_key")
   .groupBy("s3_key", "sha256", "retrieved_at", "bytes")
   .agg(F.min("batch_id").alias("first_batch"), F.max("batch_id").alias("last_batch"))
   .orderBy("s3_key", "first_batch")
   .show(truncate=False))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# =====================================================================
# nb_01_bronze_ingest | cell: load the S3 manifests into a bronze table
# Source : Files/he-raw/_manifests/batch=*/objects.csv  (one CSV per fetch run)
# Target : dbo.brz_object_manifest in lh_bronze (append-only history)
# Rule   : bronze keeps data as received. Allowed changes: typing two
#          columns and adding lineage columns.
# Safe to rerun: batches already in the table are skipped.
# =====================================================================
from pyspark.sql import functions as F

TABLE = "dbo.brz_object_manifest"  # schema.table (dbo = default schema)

new = (
    # Read every batch's CSV at once; the * matches each batch=<timestamp> folder.
    # A CSV has no types, so every column arrives as text.
    spark.read.option("header", True)
    .csv("Files/he-raw/_manifests/batch=*/objects.csv")
    # Typing: bytes text -> whole number, retrieved_at text -> timestamp.
    .withColumn("bytes", F.col("bytes").cast("long"))
    .withColumn("retrieved_at", F.to_timestamp("retrieved_at"))
    # Lineage columns (the _ prefix marks pipeline-added columns):
    .withColumn("_source_file", F.input_file_name())    # exact CSV the row came from
    .withColumn("_ingested_at", F.current_timestamp())  # when Fabric loaded the row
    .withColumn("_run_id", F.lit(RUN_ID))               # which notebook run loaded it
)

# Skip batches already loaded: a left_anti join keeps only rows whose batch_id
# is NOT in the existing table. First run: no table yet, so keep everything.
if spark.catalog.tableExists(TABLE):
    loaded = spark.table(TABLE).select("batch_id").distinct()
    new = new.join(loaded, "batch_id", "left_anti")

n = new.count()
print("rows to append:", n)

# append = add rows, never overwrite (bronze is history).
# Delta = Parquet data files + a transaction log; the append is all-or-nothing.
if n:
    new.write.mode("append").format("delta").saveAsTable(TABLE)

print("table rows:", spark.table(TABLE).count())

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# =====================================================================
# nb_01_bronze_ingest | cell: upload gate
# Source : dbo.brz_object_manifest, plus the files present in the shortcut
# Rule   : a file enters bronze only if its latest manifest row has
#          upload_status = 'uploaded'. Check docs/decisions.md, 2026-12-28.
# Output : `vouched` (the manifest rows the next cells load and hash) and
#          one FAIL per skipped file in ops.dq_results. The audio check cell
#          stops the run if anything was skipped.
# =====================================================================
import os
from pyspark.sql import functions as F
from pyspark.sql import Window

BASE = "/lakehouse/default/Files/he-raw/"   # the shortcut as a local folder

# Latest manifest row per file. The manifest repeats every file in every batch,
# so row_number() = 1 over batch_id DESC picks the most recent listing.
w = Window.partitionBy("s3_key").orderBy(F.col("batch_id").desc())
latest = (
    spark.table("dbo.brz_object_manifest")
    .withColumn("_rn", F.row_number().over(w))
    .filter("_rn = 1").drop("_rn")
)
vouched = latest.filter("upload_status = 'uploaded'")

# Every skipped file and the reason: its status, NULL included, or not listed at all.
status = {r.s3_key: r.upload_status for r in latest.select("s3_key", "upload_status").collect()}
skipped = {k: str(v) for k, v in status.items() if v != "uploaded"}
for source in ("courtlistener", "oyez"):
    for folder, _, names in os.walk(BASE + source):
        for name in names:
            key = os.path.relpath(os.path.join(folder, name), BASE)
            if key not in status:
                skipped[key] = "not in manifest"

spark.sql("CREATE SCHEMA IF NOT EXISTS lh_bronze.ops")   # operational tables live apart from business data
upload_failed = [f"upload_status_{k}" for k in sorted(skipped)]
if skipped:
    schema = "check_id string, layer string, table_name string, status string, " \
             "observed string, expected string, severity string, run_id string, checked_at timestamp"
    out = spark.createDataFrame(
        [(f"upload_status_{k}", "bronze", "brz_object_manifest", "FAIL", skipped[k],
          "uploaded", "error", RUN_ID, RUN_STARTED_AT) for k in sorted(skipped)], schema)
    out.write.mode("append").option("mergeSchema", "true").format("delta").saveAsTable("lh_bronze.ops.dq_results")
    out.select("check_id", "observed", "expected").show(truncate=False)
print(f"{len(status)} files in the manifest, {len(skipped)} skipped")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# =====================================================================
# nb_01_bronze_ingest | cell: load the raw JSON files into bronze tables
# Source : Files/he-raw/{courtlistener,oyez}/... *.json  (via S3 shortcut)
# Target : dbo.brz_docket, brz_audio_meta, brz_oyez_case, brz_oyez_transcript
# Rule   : one row per FILE. The whole JSON text is stored untouched in
#          `payload`; parsing is silver's job. Provenance comes from the
#          manifest. Only files that passed the upload gate are loaded.
#          Safe to rerun: a file already loaded (same s3_key and same
#          sha256) is skipped.
# =====================================================================
from pyspark.sql import functions as F

# Provenance columns of the files that passed the upload gate.
provenance = vouched.select("s3_key", "sha256", "bytes", "retrieved_at", "source_url",
                            "licence_id", "upload_status")

def load_raw_json(kind, glob, table):
    """Load every JSON file matching `glob` into `table`, appending only new files."""
    raw = (
        # wholetext=True makes Spark read each file as ONE row (column `value`)
        # instead of one row per line, so the JSON stays intact.
        spark.read.option("wholetext", True).text(glob)
        .withColumnRenamed("value", "payload")
        .withColumn("_source_file", F.input_file_name())  # full OneLake path of the json  glob file
        # Cut the full path down to the S3 key, so we can join the manifest.
        .withColumn("s3_key", F.regexp_extract("_source_file", r"/Files/he-raw/(.*)$", 1))
        .join(provenance, "s3_key")                      # keep vouched files, add sha256, retrieved_at, ...
        # kind, _ingested_at, _run_id — added here, during this Fabric ingestion run (bronze stage).
        # sha256, retrieved_at, source_url, licence_id, upload_status — these were 
        # computed/recorded locally by fetch_and_stage.py during the fetch/upload stage, 
        # written into the manifest CSV, and only arrive in this cell via the join to provenance.
        .withColumn("kind", F.lit(kind))
        .withColumn("_ingested_at", F.current_timestamp())
        .withColumn("_run_id", F.lit(RUN_ID))
    )
    # Skip files already loaded: left_anti keeps only (s3_key, sha256) pairs
    # that are not in the target table yet.
    if spark.catalog.tableExists(table):
        done = spark.table(table).select("s3_key", "sha256")
        raw = raw.join(done, ["s3_key", "sha256"], "left_anti")
    n = raw.count()
    if n:
        raw.write.mode("append").format("delta").saveAsTable(table)  # append-only history
    print(f"{table}: appended {n}, total {spark.table(table).count()}")

load_raw_json("docket",     "Files/he-raw/courtlistener/dockets/*.json",    "dbo.brz_docket")
load_raw_json("audio_meta", "Files/he-raw/courtlistener/audio_meta/*.json", "dbo.brz_audio_meta")
load_raw_json("case",       "Files/he-raw/oyez/cases/*.json",               "dbo.brz_oyez_case")
load_raw_json("transcript", "Files/he-raw/oyez/transcripts/*.json",         "dbo.brz_oyez_transcript")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Rows per file version and per run: a correct load has exactly 1 row per (s3_key, sha256)
from pyspark.sql import functions as F
t = spark.table("dbo.brz_oyez_transcript")
(t.groupBy("_run_id", "s3_key", "sha256").count()
   .orderBy(F.desc("count")).show(truncate=60))

# See history of the delta table to debug anything unexpected
spark.sql("DESCRIBE HISTORY dbo.brz_oyez_transcript").select("version", "timestamp", "operation", "operationMetrics").show(truncate=80)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Reconcile: files the manifest lists per kind (the MP3s are not loaded here).
(spark.table("dbo.brz_object_manifest")
 .select("kind", "s3_key").distinct()
 .groupBy("kind").count().show())

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# =====================================================================
# nb_01_bronze_ingest | cell: verify audio fingerprints
# Checks (each result is one row in lh_bronze.ops.dq_results):
#  1. MP3 sha256 equals the manifest sha256 (the file we hold is the file listed)
#  2. MP3 sha1 equals CourtListener's own sha1 (warn: it does not match the served MP3)
# =====================================================================
import hashlib
from datetime import datetime, timezone
from pyspark.sql import functions as F

BASE = "/lakehouse/default/Files/he-raw/"   # the shortcut as a local folder
results = []

def record(check_id, layer, table, ok, observed, expected, severity="error"):
    # severity: "error" stops the run, "warn" is logged only
    results.append((check_id, layer, table, "PASS" if ok else "FAIL",
                    str(observed), str(expected), severity, RUN_ID, RUN_STARTED_AT))

# CourtListener's own sha1, read from the raw audio_meta JSON, keyed by docket.
cl_sha1 = {r.docket: r.sha1 for r in
    spark.table("dbo.brz_audio_meta")
    .select(F.regexp_extract("s3_key", r"scotus_(.*)\.json", 1).alias("docket"),
            F.get_json_object("payload", "$.sha1").alias("sha1")).collect()}

def hashes(path):
    """Read a file once in 1 MB chunks and return (sha256, sha1)."""
    h256, h1 = hashlib.sha256(), hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h256.update(chunk); h1.update(chunk)
    return h256.hexdigest(), h1.hexdigest()

# `vouched` comes from the upload gate cell: a skipped MP3 is never opened.
for r in vouched.filter("kind = 'audio'").collect():
    docket = r.s3_key.split("scotus_")[1].rsplit(".", 1)[0]
    s256, s1 = hashes(BASE + r.s3_key)
    record(f"audio_sha256_{docket}", "bronze", "brz_object_manifest",
           s256 == r.sha256, s256[:12], r.sha256[:12])
    # CourtListener's sha1 does not match the served MP3; it may describe the original
    # court file (unverified).
    record(f"audio_sha1_{docket}", "bronze", "brz_audio_meta",
           s1 == cl_sha1.get(docket), s1[:12], str(cl_sha1.get(docket))[:12],
           severity="warn")

schema = "check_id string, layer string, table_name string, status string, " \
         "observed string, expected string, severity string, run_id string, checked_at timestamp"
out = spark.createDataFrame(results, schema)          # build the results table
# Write every result, PASS included: silver's docket gate reads the audio_sha256_ PASS rows.
out.write.mode("append").option("mergeSchema", "true").format("delta").saveAsTable("lh_bronze.ops.dq_results")

n_fail = sum(r[3] == "FAIL" for r in results)
print(f"{len(results)} hash checks, {n_fail} failed")
if n_fail:
    out.filter("status = 'FAIL'").select("check_id", "status", "severity", "observed", "expected").show(truncate=False)

# Fail loudly on blocking checks only, including files the upload gate skipped
failed = upload_failed + [r[0] for r in results if r[3] == "FAIL" and r[6] == "error"]   # r[3]=status, r[6]=severity
if failed:
    raise AssertionError(f"Bronze verification failed: {failed}")


# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# =====================================================================
# nb_01_bronze_ingest | cell: validate raw payloads against the data contracts
# Source : Files/he-raw/_contracts/*.yaml (staged by fetch_and_stage.py
#          alongside the evidence, via the same S3 -> OneLake shortcut)
# Checks : each row's JSON payload matches its contract's `required` fields
#          and types (jsonschema). One PASS/FAIL per file, into ops.dq_results;
#          a FAIL lists every failing field with its path.
# =====================================================================
import json
import yaml, jsonschema
from datetime import datetime, timezone

BASE = "/lakehouse/default/Files/he-raw/"   # the shortcut as a local folder
MAX_ERRORS_SHOWN = 5                        # per file, so one bad array can't flood the table
results = []

def record(check_id, layer, table, ok, observed, expected, severity="error"):
    results.append((check_id, layer, table, "PASS" if ok else "FAIL",
                    str(observed), str(expected), severity, RUN_ID, RUN_STARTED_AT))

def field(e):
    """Return the dotted path of the field a schema error points to, e.g. sections.0.turns.3.start."""
    return ".".join(str(p) for p in e.absolute_path) or "<root>"

with open(BASE + "_contracts/courtlistener_audio.yaml") as f:
    cl_contract = yaml.safe_load(f)
with open(BASE + "_contracts/oyez_transcripts.yaml") as f:
    oyez_contract = yaml.safe_load(f)

# (table, schema, unwrap): unwrap peels CourtListener's docket search envelope
CHECKS = [
    ("brz_docket", cl_contract["schema"]["docket"], lambda d: d["results"][0]),
    ("brz_audio_meta", cl_contract["schema"]["audio_meta"], None),
    ("brz_oyez_case", oyez_contract["schema"]["case"], None),
    ("brz_oyez_transcript", oyez_contract["schema"]["transcript"], None),
]

for table, schema, unwrap in CHECKS:
    validator = jsonschema.validators.validator_for(schema)(schema)   # same draft validate() would pick
    for row in spark.table(f"dbo.{table}").select("s3_key", "payload").collect():
        check_id = f"contract_{table}_{row.s3_key}"
        try:
            data = json.loads(row.payload)
            record_data = unwrap(data) if unwrap else data
        except json.JSONDecodeError as e:
            record(check_id, "bronze", table, False, f"malformed JSON: {e}", "valid-json")
            continue
        except (TypeError, KeyError, IndexError) as e:
            record(check_id, "bronze", table, False, f"unexpected shape: {e}", "shape")
            continue

        errors = sorted(validator.iter_errors(record_data), key=field)
        if not errors:
            record(check_id, "bronze", table, True, "valid", "valid")
            continue
        shown, more = errors[:MAX_ERRORS_SHOWN], len(errors) - MAX_ERRORS_SHOWN
        suffix = f" (+{more} more)" if more > 0 else ""
        observed = "; ".join(f"{field(e)}: {e.message}" for e in shown) + suffix
        expected = "; ".join(f"{field(e)}: {e.validator}={e.validator_value}" for e in shown) + suffix
        record(check_id, "bronze", table, False, observed, expected)

dq_schema = "check_id string, layer string, table_name string, status string, " \
            "observed string, expected string, severity string, run_id string, checked_at timestamp"
out = spark.createDataFrame(results, dq_schema)
out.write.mode("append").option("mergeSchema", "true").format("delta").saveAsTable("lh_bronze.ops.dq_results")

n_fail = sum(r[3] == "FAIL" for r in results)
print(f"{len(results)} contract checks, {n_fail} failed")
if n_fail:
    display(out.filter("status = 'FAIL'")
               .select("check_id", "severity", "observed", "expected"))



failed = [r[0] for r in results if r[3] == "FAIL" and r[6] == "error"]
if failed:
    raise AssertionError(f"Contract validation failed: {failed}")


# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Interactive grid per table; the raw JSON payload is hidden so the provenance columns are readable
for t in ["dbo.brz_object_manifest", "dbo.brz_docket", "dbo.brz_audio_meta",
          "dbo.brz_oyez_case", "dbo.brz_oyez_transcript", "ops.dq_results"]:
    df = spark.table(f"lh_bronze.{t}")
    print(f"=== lh_bronze.{t}: {df.count()} rows | columns: {df.columns}")
    display(df.drop("payload").limit(5) if "payload" in df.columns else df.limit(5))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
