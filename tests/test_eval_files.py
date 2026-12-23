"""Checks that the data-agent eval files in eval/ are well formed.

questions.yaml holds the questions and their ground truth; results.csv logs each run
of the agent against them; runs/agent_eval_results.csv is the export of the notebook
runs, one row per question per run. These tests catch typos and broken references before
they reach a run, so every result row points at a real question.
"""

import csv
from collections import Counter
from pathlib import Path

import pytest
import yaml

EVAL_DIR = Path(__file__).resolve().parents[1] / "eval"
QUESTIONS = EVAL_DIR / "questions.yaml"
RESULTS = EVAL_DIR / "results.csv"
EXPORT = EVAL_DIR / "runs" / "agent_eval_results.csv"

REQUIRED_FIELDS = {
    "id",
    "version",
    "text",
    "expected_behaviour",
    "ground_truth_dax",
    "ground_truth",
    "notes",
}
BEHAVIOURS = {"answer", "refuse"}
VERDICTS = {"correct", "partial", "wrong", "refused_ok"}
RESULTS_HEADER = [
    "run_id",
    "run_date",
    "agent_version",
    "question_id",
    "question_version",
    "agent_answer",
    "agent_dax",
    "verdict",
    "rationale",
    "data_fingerprint",
]
EXPORT_HEADER = [
    "question_id",
    "question_version",
    "evaluation_id",
    "run_timestamp",
    "evaluation_message",
    "evaluation_judgement",
    "execution_time_sec",
    "bank_sha",
    "agent_version",
    "judge_version",
    "data_fingerprint",
]


@pytest.fixture(scope="module")
def questions():
    """Return the list of question mappings parsed from questions.yaml."""
    # safe_load builds plain Python dicts and lists and refuses arbitrary objects.
    with open(QUESTIONS, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data["questions"]


def read_results():
    """Return results.csv as a header list and a list of row dicts."""
    # newline="" lets the csv module handle line endings itself, including
    # newlines inside quoted fields.
    with open(RESULTS, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames, list(reader)


def test_questions_parse_to_non_empty_list(questions):
    """questions.yaml parses and holds at least one question."""
    assert isinstance(questions, list)
    assert questions


def test_question_ids_are_unique(questions):
    """No two questions share an id."""
    ids = [q["id"] for q in questions]
    assert len(ids) == len(set(ids))


def test_questions_have_required_fields(questions):
    """Every question has every required field (ground_truth may be null)."""
    for q in questions:
        # Set difference: the required fields absent from this question's keys.
        missing = REQUIRED_FIELDS - q.keys()
        assert not missing, f"{q.get('id')}: missing {sorted(missing)}"


def test_expected_behaviour_is_allowed(questions):
    """expected_behaviour is either answer or refuse."""
    for q in questions:
        assert q["expected_behaviour"] in BEHAVIOURS, q["id"]


def test_answer_questions_have_ground_truth(questions):
    """Every question expecting an answer has a ground_truth for the judge to compare with."""
    for q in questions:
        if q["expected_behaviour"] == "answer":
            assert q["ground_truth"] is not None, q["id"]


def test_ground_truth_dax_is_non_empty(questions):
    """ground_truth_dax holds a non-empty string."""
    for q in questions:
        dax = q["ground_truth_dax"]
        assert isinstance(dax, str) and dax.strip(), q["id"]


def test_results_header_matches():
    """results.csv starts with the exact column list, in order."""
    header, _ = read_results()
    assert header == RESULTS_HEADER


def read_export():
    """Return runs/agent_eval_results.csv as a header list and a list of row dicts."""
    with open(EXPORT, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames, list(reader)


def test_export_header_matches():
    """The agent_eval_results export has the exact column list, with no answer text."""
    header, _ = read_export()
    assert header == EXPORT_HEADER


def test_export_has_one_row_per_question_per_run():
    """Every run in the export has 16 rows, one per question."""
    _, rows = read_export()
    per_run = Counter(row["evaluation_id"] for row in rows)
    assert per_run and set(per_run.values()) == {16}, per_run
    pairs = Counter((row["evaluation_id"], row["question_id"]) for row in rows)
    assert max(pairs.values()) == 1, "a question appears twice in one run"


def test_result_rows_reference_questions_and_valid_verdicts(questions):
    """Every result row has an allowed verdict and points at an existing question version."""
    # CSV values are always strings, so the question versions are compared as strings.
    known = {(q["id"], str(q["version"])) for q in questions}
    _, rows = read_results()
    # Zero rows passes: the loop body simply never runs.
    for i, row in enumerate(rows, start=2):
        assert row["verdict"] in VERDICTS, f"line {i}: verdict {row['verdict']!r}"
        key = (row["question_id"], row["question_version"])
        assert key in known, f"line {i}: unknown question {key}"
