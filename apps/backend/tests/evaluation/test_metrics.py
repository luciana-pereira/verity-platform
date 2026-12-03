import pytest

from tests.evaluation.metrics import (
    Counts,
    IdentifierOutcome,
    MessageOutcome,
    classify,
    count,
    extraction_counts,
    flagging_counts,
    percentile,
)


def _outcome(truth: str, observed: str) -> IdentifierOutcome:
    return IdentifierOutcome("c", "DOMAIN", "cat", truth, "RECOGNIZED", observed, "EXACT_MATCH")


@pytest.mark.parametrize(
    ("truth", "observed", "kind"),
    [
        ("LEGITIMATE", "RECOGNIZED", "TP"),
        ("LEGITIMATE", "NOT_RECOGNIZED", "FN"),
        ("LEGITIMATE", "UNABLE_TO_CONFIRM", "FN"),
        ("NOT_LEGITIMATE", "RECOGNIZED", "FP"),
        ("REVOKED", "RECOGNIZED", "FP"),
        ("UNDETERMINABLE", "RECOGNIZED", "FP"),
        ("NOT_LEGITIMATE", "NOT_RECOGNIZED", "TN"),
        ("UNDETERMINABLE", "UNABLE_TO_CONFIRM", "TN"),
        ("AMBIGUOUS", "RECOGNIZED", None),
    ],
)
def test_classification(truth: str, observed: str, kind: str | None) -> None:
    assert classify(truth, observed) == kind


def test_precision_recall_and_error_rates() -> None:
    outcomes = [_outcome("LEGITIMATE", "RECOGNIZED")] * 3 + [
        _outcome("LEGITIMATE", "NOT_RECOGNIZED"),
        _outcome("NOT_LEGITIMATE", "RECOGNIZED"),
        _outcome("NOT_LEGITIMATE", "NOT_RECOGNIZED"),
        _outcome("NOT_LEGITIMATE", "NOT_RECOGNIZED"),
        _outcome("AMBIGUOUS", "NOT_RECOGNIZED"),
    ]
    counts = count(outcomes)
    assert (counts.tp, counts.fp, counts.fn, counts.tn, counts.ambiguous) == (3, 1, 1, 2, 1)
    assert counts.precision() == 0.75
    assert counts.recall() == 0.75
    assert counts.false_positive_rate() == pytest.approx(1 / 3)
    assert counts.false_negative_rate() == 0.25


def test_undefined_ratios_are_none_not_zero() -> None:
    empty = Counts()
    assert empty.precision() is None
    assert empty.recall() is None


def test_extraction_and_flagging_counts() -> None:
    a, b, c = ("URL_ORIGIN", "https://a"), ("EMAIL", "b@x"), ("PHONE_TEST", "+1")
    outcomes = [
        MessageOutcome("m1", "PHISHING", frozenset({a, b}), frozenset({a}), flagged=True),
        MessageOutcome("m2", "PHISHING", frozenset(), frozenset(), flagged=False),
        MessageOutcome("m3", "LEGITIMATE", frozenset({c}), frozenset({c}), flagged=False),
        MessageOutcome("m4", "LEGITIMATE", frozenset(), frozenset({a}), flagged=True),
    ]
    extraction = extraction_counts(outcomes)
    assert (extraction.tp, extraction.fp, extraction.fn) == (2, 1, 1)
    flagging = flagging_counts(outcomes)
    assert (flagging.tp, flagging.fn, flagging.fp, flagging.tn) == (1, 1, 1, 1)


def test_percentile_uses_nearest_rank() -> None:
    samples = list(range(1, 101))
    assert percentile(samples, 0.50) == 50
    assert percentile(samples, 0.95) == 95
    assert percentile(samples, 0.99) == 99
    assert percentile([7.0], 0.99) == 7.0
    assert percentile([], 0.95) is None
