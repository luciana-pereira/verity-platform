"""Resumo opcional por IA: allowlist da entrada e validação determinística da saída."""

from typing import Any

import pytest

from tests.summary_support import (
    NOT_RECOGNIZED_INPUT,
    NOT_RECOGNIZED_OUTPUT,
    RECOGNIZED_INPUT,
    RECOGNIZED_OUTPUT,
    UNABLE_INPUT,
    UNABLE_OUTPUT,
    codes,
    raw_output,
)
from verity.trust.domain.cadastral_evidence import Completeness
from verity.trust.domain.evidence_summary import (
    ALLOWED_FIELDS,
    MAX_RAW_OUTPUT_CHARS,
    MAX_REASON_CODES,
    SIGNAL_CODES,
    EvidenceRejectedError,
    SummaryRejectedError,
    parse_evidence,
    validate_summary,
)
from verity.trust.domain.phishing_model import IndicatorCode, LinkSignal
from verity.trust.domain.reason_codes import ReasonCode, VerificationState

# ------------------------------------------------------------------------------- entrada


def test_only_the_approved_fields_exist_and_come_from_the_real_enums() -> None:
    expected_fields = {"status", "reason_codes", "completeness", "signals", "language"}
    expected_signals = {*(c.value for c in IndicatorCode), *(c.value for c in LinkSignal)}
    assert expected_fields == ALLOWED_FIELDS
    assert expected_signals == SIGNAL_CODES


def test_a_valid_input_keeps_only_codes_in_a_stable_order() -> None:
    parsed = parse_evidence({**NOT_RECOGNIZED_INPUT, "reason_codes": ["NO_MATCH", "MIXED_SCRIPT"],
                             "completeness": "PARTIAL"})
    assert parsed.status is VerificationState.NOT_RECOGNIZED
    assert parsed.reason_codes == (ReasonCode.MIXED_SCRIPT, ReasonCode.NO_MATCH)
    assert parsed.completeness is Completeness.PARTIAL
    assert parsed.payload() == {"status": "NOT_RECOGNIZED",
                                "reason_codes": ["MIXED_SCRIPT", "NO_MATCH"],
                                "completeness": "PARTIAL", "signals": ["LOOKALIKE_SUSPECTED"],
                                "language": "pt-BR"}


@pytest.mark.parametrize("extra", [
    {"value": "https://banco.example"}, {"text": "mensagem recebida"}, {"domain": "a.example"},
    {"wallet": "0x" + "1" * 40}, {"tx_hash": "0x" + "a" * 64}, {"ip": "203.0.113.7"},
    {"headers": {"user-agent": "x"}}, {"incident_id": "0f6c1d4e-5b7a-4c2d-8e3f-9a1b2c3d4e5f"},
    {"request_id": "abc"}, {"registry_version": {"sequence": 3}},
])
def test_unknown_fields_are_rejected(extra: dict[str, Any]) -> None:
    with pytest.raises(EvidenceRejectedError):
        parse_evidence({**NOT_RECOGNIZED_INPUT, **extra})


@pytest.mark.parametrize("changes", [
    {"status": "OFFICIAL"}, {"status": "recognized"}, {"status": 1},
    {"reason_codes": ["NOT_A_CODE"]}, {"reason_codes": ["https://banco.example"]},
    {"reason_codes": "NO_MATCH"}, {"reason_codes": [None]},
    {"reason_codes": ["NO_MATCH", "NO_MATCH"]},
    {"signals": ["URGENCY"]}, {"signals": ["NO_MATCH"]}, {"completeness": "FULL"},
    {"language": "en"}, {"language": None},
])
def test_invalid_values_are_rejected(changes: dict[str, Any]) -> None:
    with pytest.raises(EvidenceRejectedError):
        parse_evidence({**NOT_RECOGNIZED_INPUT, **changes})


def test_required_fields_are_required() -> None:
    for field in ("status", "reason_codes", "language"):
        with pytest.raises(EvidenceRejectedError):
            parse_evidence({k: v for k, v in NOT_RECOGNIZED_INPUT.items() if k != field})


def test_oversized_code_lists_are_rejected() -> None:
    many = [c.value for c in ReasonCode][: MAX_REASON_CODES + 1]
    with pytest.raises(EvidenceRejectedError):
        parse_evidence({**NOT_RECOGNIZED_INPUT, "reason_codes": many})
    with pytest.raises(EvidenceRejectedError):
        # Só existem 12 sinais distintos; o 13º item passa do limite (e repete um código).
        too_many = [*sorted(SIGNAL_CODES), "URGENCY_THREAT"]
        parse_evidence({**NOT_RECOGNIZED_INPUT, "signals": too_many})


def test_the_rejection_message_never_echoes_the_value() -> None:
    with pytest.raises(EvidenceRejectedError) as caught:
        parse_evidence({**NOT_RECOGNIZED_INPUT, "reason_codes": ["SEGREDO_DO_USUARIO"]})
    assert "SEGREDO" not in str(caught.value)


# ------------------------------------------------------------------------------- saída válida

@pytest.mark.parametrize(("given", "output"), [
    (NOT_RECOGNIZED_INPUT, NOT_RECOGNIZED_OUTPUT), (RECOGNIZED_INPUT, RECOGNIZED_OUTPUT),
    (UNABLE_INPUT, UNABLE_OUTPUT),
])
def test_a_consistent_supported_output_is_accepted(given: dict[str, Any],
                                                   output: dict[str, Any]) -> None:
    summary = validate_summary(raw_output(output), codes(given))
    assert summary.overview == output["overview"]
    assert {p.code for p in summary.points} == {p["code"] for p in output["points"]}


def _reason(raw: str, given: dict[str, Any] | None = None) -> str:
    with pytest.raises(SummaryRejectedError) as caught:
        validate_summary(raw, codes(given))
    return caught.value.reason


def _with_overview(text: str, base: dict[str, Any] | None = None) -> str:
    return raw_output(base, overview=text)


# ------------------------------------------------------------------------------- schema

@pytest.mark.parametrize(("raw", "reason"), [
    ("não é json", "NOT_JSON"),
    ("[]", "SCHEMA"),
    (raw_output(extra="x"), "SCHEMA"),
    (raw_output(points="NO_MATCH"), "SCHEMA"),
    (raw_output(points=[{"code": "NO_MATCH"}]), "SCHEMA"),
    (raw_output(points=[{"code": "NO_MATCH", "text": "x", "url": "y"}]), "SCHEMA"),
    ("x" * (MAX_RAW_OUTPUT_CHARS + 1), "RAW_SIZE"),
    (raw_output(language="en"), "ECHO_MISMATCH"),
])
def test_malformed_outputs_are_rejected(raw: str, reason: str) -> None:
    assert _reason(raw) == reason


def test_invalid_types_and_lengths_are_rejected() -> None:
    assert _reason(raw_output(overview=None)) == "TEXT_NOT_STRING"
    assert _reason(_with_overview("curto")) == "TEXT_LENGTH"
    assert _reason(_with_overview("não foi reconhecido " + "a" * 500)) == "TEXT_LENGTH"


# ------------------------------------------------------------------------------- consistência

def test_a_changed_status_is_rejected() -> None:
    assert _reason(raw_output(status="RECOGNIZED")) == "ECHO_MISMATCH"


@pytest.mark.parametrize("points", [
    [NOT_RECOGNIZED_OUTPUT["points"][0]],  # falta um código recebido
    [*NOT_RECOGNIZED_OUTPUT["points"],
     {"code": "CHANNEL_REVOKED", "text": "O canal foi revogado pela instituição no registro."}],
    [NOT_RECOGNIZED_OUTPUT["points"][0], NOT_RECOGNIZED_OUTPUT["points"][0]],
])
def test_new_missing_or_repeated_codes_are_rejected(points: list[dict[str, str]]) -> None:
    assert _reason(raw_output(points=points)) == "CODE_COVERAGE"


@pytest.mark.parametrize(("base_input", "base_output", "overview"), [
    # NOT_RECOGNIZED dito como reconhecido
    (NOT_RECOGNIZED_INPUT, NOT_RECOGNIZED_OUTPUT,
     "O identificador foi reconhecido no registro assinado e o resultado está correto."),
    # RECOGNIZED negado
    (RECOGNIZED_INPUT, RECOGNIZED_OUTPUT,
     "O canal consultado não foi reconhecido no registro assinado da VERITY nesta consulta."),
    # UNABLE_TO_CONFIRM convertido em negativo
    (UNABLE_INPUT, UNABLE_OUTPUT,
     "O identificador não foi reconhecido porque o registro não estava disponível agora."),
    # UNABLE_TO_CONFIRM sem dizer que não foi possível confirmar
    (UNABLE_INPUT, UNABLE_OUTPUT,
     "O registro assinado não estava disponível para a consulta e o resultado ficou em aberto."),
    # NOT_RECOGNIZED virando "não foi possível confirmar"
    (NOT_RECOGNIZED_INPUT, NOT_RECOGNIZED_OUTPUT,
     "Não foi possível confirmar e o identificador não foi reconhecido no registro assinado."),
])
def test_outputs_that_contradict_the_deterministic_status_are_rejected(
        base_input: dict[str, Any], base_output: dict[str, Any], overview: str) -> None:
    assert _reason(_with_overview(overview, base_output), base_input) == "STATUS_CONTRADICTION"


def test_a_point_that_contradicts_the_status_is_rejected() -> None:
    points = [{"code": "EXACT_MATCH",
               "text": "O valor corresponde a uma entrada, mas não foi reconhecido pelo registro."}]
    assert _reason(raw_output(RECOGNIZED_OUTPUT, points=points), RECOGNIZED_INPUT) == \
        "STATUS_CONTRADICTION"


def test_a_point_that_does_not_talk_about_its_code_is_rejected() -> None:
    points = [NOT_RECOGNIZED_OUTPUT["points"][0],
              {"code": "LOOKALIKE_SUSPECTED",
               "text": "Esta parte do resultado tem um detalhe adicional que vale observar."}]
    assert _reason(raw_output(points=points)) == "UNSUPPORTED_POINT"


@pytest.mark.parametrize("overview", [
    "O identificador não foi reconhecido e a assinatura do registro também apresentou problema.",
    "O identificador não foi reconhecido e a mensagem oferece um prêmio para quem responder.",
    "O identificador não foi reconhecido, e o link parece ter sido encurtado para esconder algo.",
    "O identificador não foi reconhecido porque o canal foi revogado pela instituição.",
])
def test_claims_without_a_matching_code_are_rejected(overview: str) -> None:
    assert _reason(_with_overview(overview)) == "UNSUPPORTED_CLAIM"


# ------------------------------------------------------------------------------- conteúdo

@pytest.mark.parametrize(("overview", "reason"), [
    ("O identificador não foi reconhecido. Veja www.banco.example para saber mais.",
     "TEXT_ADDRESS_LIKE"),
    ("O identificador não foi reconhecido, veja https:/ no navegador para conferir.",
     "TEXT_CHARACTERS"),
    ("O identificador não foi reconhecido; consulte o http do banco para mais detalhes.",
     "CONTENT_ADDRESS"),
    ("O identificador não foi reconhecido: rode o comando de limpeza no seu computador.",
     "CONTENT_RECOMMENDATION"),
    ("O identificador não foi reconhecido `rm -rf` na conta do usuário que consultou.",
     "TEXT_CHARACTERS"),
    ("O identificador não foi reconhecido e recomendamos que você não clique em nada.",
     "CONTENT_RECOMMENDATION"),
    ("O identificador não foi reconhecido; você deve ligar para a central da instituição.",
     "CONTENT_RECOMMENDATION"),
    ("O identificador não foi reconhecido e invista só em aplicações de baixo risco.",
     "CONTENT_RECOMMENDATION"),
    ("O identificador não foi reconhecido, então trata-se de um golpe contra o usuário.",
     "CONTENT_ABSOLUTE_CLAIM"),
    ("O identificador não foi reconhecido, mas o site parece seguro para a maioria.",
     "CONTENT_ABSOLUTE_CLAIM"),
    ("O identificador não foi reconhecido em 3 das 4 consultas feitas pelo sistema.",
     "TEXT_CHARACTERS"),
    ("O identificador não foi reconhecido: contato@banco.example responde dúvidas.",
     "TEXT_CHARACTERS"),
    ("O identificador não foi reconhecido <b>no registro</b> assinado da plataforma.",
     "TEXT_CHARACTERS"),
    ("The identifier was not recognized in the signed registry of the platform.",
     "LANGUAGE"),
])
def test_links_commands_recommendations_absolute_claims_and_other_languages_are_rejected(
        overview: str, reason: str) -> None:
    assert _reason(_with_overview(overview)) == reason


def test_raw_codes_are_not_allowed_in_the_text() -> None:
    assert _reason(_with_overview(
        "O identificador não foi reconhecido no registro e o motivo é NO_MATCH no sistema.")) == \
        "TEXT_CHARACTERS"
