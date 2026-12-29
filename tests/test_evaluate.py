"""Tests that the scores are right, using reads whose mistakes are known."""

import pytest
from conftest import FakeReader

import evaluate
from gstcheck.config import SAMPLES_DIR
from gstcheck.models import ReadResult, with_field


@pytest.fixture
def cases():
    return evaluate.load_cases(SAMPLES_DIR, SAMPLES_DIR / "invoices")


def perfect(cases, model):
    return {case.file: ReadResult(model, "v", 1.0, case.truth, 1000, 1000) for case in cases}


def report(cases, context, reads):
    scores = evaluate.Scores()
    results = evaluate.judge_all(cases, context, reads, ("a", "b"))
    evaluate.report_models(scores, cases, reads)
    evaluate.report_product(scores, cases, results, ("a", "b"))
    return "\n".join(scores.lines)


def test_perfect_reads_get_perfect_scores(cases):
    cases, context = cases
    text = report(cases, context, {"a": perfect(cases, "a"), "b": perfect(cases, "b")})
    assert "| a | 12 of 12 | 100.0%" in text
    assert "sent to review | 95% | 7 of 7, 100%" in text
    assert "without review | 80% | 3 of 3, 100%" in text
    assert "**Errors missed:** 0" in text


def test_shared_misreads_and_missed_errors_are_reported(cases):
    cases, context = cases
    wrong_tax = next(case for case in cases if case.error == "C9")
    fixed = with_field(wrong_tax.truth, "invoice_total", None)
    reads = {"a": perfect(cases, "a"), "b": perfect(cases, "b")}
    for model in reads:  # both AIs make the same mistake
        reads[model][wrong_tax.file] = ReadResult(model, "v", 1.0, fixed)
    assert f"{wrong_tax.file}: invoice_total" in report(cases, context, reads)


def test_a_model_at_its_limit_does_not_stop_the_others(cases, connection, invoice):
    cases, _ = cases
    stopped = FakeReader("a", error=evaluate.QuotaError("limit"))
    reads = evaluate.collect(connection, cases[:2], [stopped, FakeReader("b", invoice)], say=lambda text: None,
                             wait=lambda seconds: None)
    assert stopped.calls == 2  # tried once more, then stopped
    assert (len(reads["a"]), len(reads["b"])) == (0, 2)
    text = report(*evaluate.load_cases(SAMPLES_DIR, SAMPLES_DIR / "invoices"), reads)
    assert "no data" in text


def test_a_patient_run_waits_for_the_limit(cases, connection, invoice):
    cases, _ = cases
    reader, waits = FakeReader("a", invoice, evaluate.QuotaError("limit")), []

    def wait(seconds):
        waits.append(seconds)
        if len(waits) == 3:
            reader.error = None  # the limit has refilled

    reads = evaluate.collect(connection, cases[:2], [reader], say=lambda text: None, wait=wait, patient=True)
    assert waits == [65, 900, 900] and len(reads["a"]) == 2


def test_range_matches_the_prd_example():
    assert evaluate.rate(76, 80) == "76 of 80, 95% (88%-98%)"
