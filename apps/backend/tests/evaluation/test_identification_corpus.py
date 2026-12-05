"""V-08: identificação dinâmica contra o corpus sintético. Sem rede; métricas sintéticas."""
import pytest

from tests.evaluation.identification import (
    LOCAL_SIGNALS,
    REPORT,
    CaseOutcome,
    conclusive_by_class,
    evaluate,
    load_corpus,
    render,
    render_markdown,
    report,
    risk_by_class,
)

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


def test_every_detection_error_is_a_documented_gap(outcomes: list[CaseOutcome]) -> None:
    # Erro sem lacuna documentada, ou lacuna em caso que não é erro, falha o teste.
    assert [(o.case_id, o.kind) for o in outcomes if o.is_error != bool(o.known_gap)] == []


def test_unavailability_is_abstention_never_negative_nor_risk(
        outcomes: list[CaseOutcome]) -> None:
    for o in outcomes:
        if not o.complete:
            assert not o.conclusive, o.case_id  # fonte fora: nunca conclusivo
            assert o.kind in ("TP", "FP", "ABSTAIN"), o.case_id  # nunca VN nem FN
        if o.expect_inconclusive:
            assert "INCONCLUSIVE" in o.findings, o.case_id


def test_risk_with_unavailable_sources_comes_only_from_local_rules(
        outcomes: list[CaseOutcome]) -> None:
    for o in outcomes:
        if o.flagged and not o.complete:
            assert set(o.signals) & LOCAL_SIGNALS or o.registry_reasons, o.case_id


def test_stale_feed_case_is_abstention_not_false_negative(outcomes: list[CaseOutcome]) -> None:
    stale = {o.case_id: o for o in outcomes}["S-03"]
    assert (stale.kind, stale.truth, stale.complete) == ("ABSTAIN", "RISK", False)


def test_homographs_are_caught_by_the_registry_unicode_signals(
        outcomes: list[CaseOutcome]) -> None:
    by_id = {o.case_id: o for o in outcomes}
    for case_id in ("H-01", "H-02", "H-03"):
        assert {"LOOKALIKE_SUSPECTED", "MIXED_SCRIPT"} & set(by_id[case_id].registry_reasons)


def test_metrics_add_up_and_report_is_labelled_synthetic(outcomes: list[CaseOutcome]) -> None:
    risk, conclusive = risk_by_class(outcomes), conclusive_by_class(outcomes)
    assert set(risk) == set(conclusive) == CLASSES | {"TOTAL"}
    total = risk["TOTAL"]
    assert total.decided + total.abstain == len(outcomes)
    assert conclusive["TOTAL"].complete + conclusive["TOTAL"].partial == len(outcomes)
    assert conclusive["TOTAL"].conclusive_when_partial == 0
    for name in CLASSES:
        assert risk[name].decided + risk[name].abstain == conclusive[name].cases
    data = report(outcomes)
    assert data["synthetic"] is True
    assert "Não é evidência de produção" in render(data)


def test_versioned_report_matches_the_generated_one(outcomes: list[CaseOutcome]) -> None:
    expected = render_markdown(report(outcomes), load_corpus())
    assert REPORT.read_text("utf-8") == expected, "regenerar docs/delivery/v08-..."
    assert "Não representam desempenho em produção" in expected
    assert load_corpus()["version"] in expected
