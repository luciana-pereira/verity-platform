"""V-08: identificação dinâmica contra o corpus sintético. Sem rede; métricas sintéticas."""
import pytest

from tests.evaluation.identification import (
    CaseOutcome,
    counts_by_class,
    evaluate,
    load_corpus,
    render,
    report,
)
from verity.trust.domain.correlation import RISK_SIGNALS

CLASSES = {"LEGITIMATE_RECENT", "TYPOSQUATTING", "HOMOGRAPH", "FALSE_POSITIVE_TRAP",
           "FEED_SIGNAL", "UNAVAILABLE_SOURCES"}


@pytest.fixture(scope="module")
def outcomes() -> list[CaseOutcome]:
    return evaluate()


def test_corpus_is_well_formed_and_covers_every_class() -> None:
    corpus = load_corpus()
    ids = [c["id"] for c in corpus["cases"]]
    assert len(ids) == len(set(ids))
    assert {c["class"] for c in corpus["cases"]} == CLASSES
    assert all(c["truth"] in corpus["truth_values"] for c in corpus["cases"])
    assert "SINTÉTICO" in corpus["note"] and "produção" in corpus["note"]


def test_every_error_is_a_documented_gap(outcomes: list[CaseOutcome]) -> None:
    # Divergência sem lacuna documentada, ou lacuna que deixou de existir, falha o teste.
    assert [(o.case_id, o.kind) for o in outcomes if o.matches_truth == bool(o.known_gap)] == []


def test_unavailable_sources_are_inconclusive_never_risk_by_absence(
        outcomes: list[CaseOutcome]) -> None:
    for o in outcomes:
        if o.expect_inconclusive:
            assert "INCONCLUSIVE" in o.findings, o.case_id
        if o.truth == "NO_RISK" and o.category == "UNAVAILABLE_SOURCES":
            assert not o.flagged, o.case_id  # falta de fonte nunca vira sinal de risco


def test_homographs_are_caught_by_the_registry_unicode_signals(
        outcomes: list[CaseOutcome]) -> None:
    by_id = {o.case_id: o for o in outcomes}
    for case_id in ("H-01", "H-02", "H-03"):
        assert {"LOOKALIKE_SUSPECTED", "MIXED_SCRIPT"} & set(by_id[case_id].registry_reasons)


def test_risk_comes_only_from_listed_risk_signals(outcomes: list[CaseOutcome]) -> None:
    risky = {s.value for s in RISK_SIGNALS}
    for o in outcomes:
        if o.flagged:
            assert risky & set(o.signals) or o.registry_reasons, o.case_id


def test_report_is_labelled_synthetic_and_counts_add_up(outcomes: list[CaseOutcome]) -> None:
    groups = counts_by_class(outcomes)
    assert set(groups) == CLASSES | {"TOTAL"}
    assert groups["TOTAL"].labeled == len(outcomes)
    data = report(outcomes)
    assert data["synthetic"] is True
    assert "Não é evidência de produção" in render(data)
