"""Avaliação do motor atual contra o corpus sintético rotulado (ground truth)."""

import re
from pathlib import Path
from typing import Any

import pytest

from tests.evaluation.metrics import (
    IdentifierOutcome,
    count,
    extraction_counts,
    flagging_counts,
)
from tests.evaluation.runner import Evaluation, build_client, evaluate, load_corpus

STATES = {"RECOGNIZED", "NOT_RECOGNIZED", "UNABLE_TO_CONFIRM"}


@pytest.fixture(scope="module")
def corpus() -> dict[str, Any]:
    return load_corpus()


@pytest.fixture(scope="module")
def evaluation(corpus: dict[str, Any], tmp_path_factory: pytest.TempPathFactory) -> Evaluation:
    client = build_client(Path(tmp_path_factory.mktemp("evaluation")))
    return evaluate(client, corpus)


def test_corpus_is_well_formed(corpus: dict[str, Any]) -> None:
    cases = corpus["identifier_cases"]
    ids = [case["id"] for case in cases] + [case["id"] for case in corpus["message_cases"]]
    assert len(ids) == len(set(ids))
    for case in cases:
        assert case["truth"] in corpus["truth_values"], case["id"]
        assert case["expected_state"] in STATES, case["id"]
        if case["truth"] == "LEGITIMATE":
            assert case["expected_state"] == "RECOGNIZED", case["id"]
        if case["truth"] in {"NOT_LEGITIMATE", "REVOKED"}:
            assert case["expected_state"] == "NOT_RECOGNIZED", case["id"]
        if case["truth"] == "UNDETERMINABLE":
            assert case["expected_state"] == "UNABLE_TO_CONFIRM", case["id"]
        if "known_gap" in case:
            assert case["known_gap"] in corpus["known_gaps"], case["id"]
            assert {"baseline_state", "baseline_reason"} <= set(case), case["id"]
    for message in corpus["message_cases"]:
        assert message["message_label"] in {"LEGITIMATE", "PHISHING"}
        for expected in message["expected_identifiers"]:
            if "known_gap" in expected:
                assert expected["known_gap"] in corpus["known_gaps"], message["id"]


def test_corpus_has_no_real_world_names(corpus: dict[str, Any]) -> None:
    text = str(corpus["identifier_cases"]) + str(corpus["message_cases"])
    assert not re.search(r"\.(com|org|net|gov|io|br|app)\b", text), "use somente .example"


def test_every_identifier_matches_the_ground_truth_or_its_documented_gap(
    corpus: dict[str, Any], evaluation: Evaluation
) -> None:
    by_id = {case["id"]: case for case in corpus["identifier_cases"]}
    for outcome in evaluation.identifiers:
        case = by_id[outcome.case_id]
        if outcome.known_gap:
            assert (outcome.observed_state, outcome.observed_reason) == (
                case["baseline_state"], case["baseline_reason"]), outcome.case_id
        else:
            assert (outcome.observed_state, outcome.observed_reason) == (
                case["expected_state"], case["expected_reason"]), outcome.case_id


def _false_confirmations(outcomes: list[IdentifierOutcome]) -> list[str]:
    return [o.case_id for o in outcomes
            if o.observed_state == "RECOGNIZED" and o.truth not in {"LEGITIMATE", "AMBIGUOUS"}]


def test_no_false_confirmation(evaluation: Evaluation) -> None:
    # Invariante central do ADR-0009: nada que não seja canal legítimo vigente é RECOGNIZED.
    assert _false_confirmations(evaluation.identifiers) == []
    counts = count(evaluation.identifiers)
    assert counts.fp == 0
    assert counts.precision() == 1.0


def test_false_negatives_are_exactly_the_documented_gaps(evaluation: Evaluation) -> None:
    missed = {o.case_id for o in evaluation.identifiers
              if o.truth == "LEGITIMATE" and o.observed_state != "RECOGNIZED"}
    documented = {o.case_id for o in evaluation.identifiers
                  if o.truth == "LEGITIMATE" and o.known_gap}
    assert missed == documented
    assert missed  # se esta lista esvaziar, atualize o corpus de propósito


def test_failure_states_never_carry_a_positive_result(evaluation: Evaluation) -> None:
    for outcome in evaluation.identifiers:
        if outcome.truth == "UNDETERMINABLE":
            assert outcome.observed_state == "UNABLE_TO_CONFIRM", outcome.case_id


def test_message_extraction_and_states(corpus: dict[str, Any], evaluation: Evaluation) -> None:
    cases = {case["id"]: case for case in corpus["message_cases"]}
    for outcome in evaluation.messages:
        case = cases[outcome.case_id]
        for expected in case["expected_identifiers"]:
            key = (expected["input_type"], expected["value_normalized"])
            if expected.get("known_gap"):
                assert key not in outcome.found, (outcome.case_id, "gap fechado: atualize o corpus")
            else:
                assert key in outcome.found, (outcome.case_id, key)
                assert outcome.states[key] == expected["expected_state"], (outcome.case_id, key)
        assert outcome.found <= outcome.expected, (outcome.case_id, "identificador não esperado")


def test_message_flagging_never_marks_a_legitimate_message(evaluation: Evaluation) -> None:
    assert [o.case_id for o in evaluation.messages if o.label == "LEGITIMATE" and o.flagged] == []
    flagging = flagging_counts(evaluation.messages)
    assert flagging.fp == 0
    # a mensagem de phishing sem identificador não é sinalizada (KG-NO-LINGUISTIC-ANALYSIS)
    assert [o.case_id for o in evaluation.messages if o.label == "PHISHING" and not o.flagged] == [
        "msg-phish-05", "msg-phish-07"]
    assert extraction_counts(evaluation.messages).fn == 2


def test_latency_samples_are_collected_for_every_input_type(evaluation: Evaluation) -> None:
    assert {"DOMAIN", "URL_ORIGIN", "EMAIL", "PHONE_TEST", "INSTITUTION_REFERENCE_CODE",
            "WALLET", "MESSAGE_TEXT"} <= set(evaluation.latency_ms)
    assert all(value >= 0 for values in evaluation.latency_ms.values() for value in values)
