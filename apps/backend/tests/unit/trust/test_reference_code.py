from datetime import timedelta
from typing import Any

import pytest
from trust_core.ed25519 import verify

from tests.trust_support import NOW, DocumentSigner, anchors, entry
from verity.trust.domain.model import AcceptedDocument, ChannelType, NormalizedIdentifier
from verity.trust.domain.normalization import NormalizationError, normalize_reference_code
from verity.trust.domain.policy import CODE_RECOGNIZED_ACTION, decide
from verity.trust.domain.reason_codes import ReasonCode, VerificationState
from verity.trust.domain.schema import consistency_problem, parse_anchors, parse_payload
from verity.trust.domain.schema import parse_signed_document as parse_document
from verity.trust.domain.validation import validate_document

SIGNER = DocumentSigner()
LATER = NOW + timedelta(hours=2)


def code(entry_id: str, value: str, bound: list[str], **kwargs: Any) -> dict[str, Any]:
    return {**entry(entry_id, "INSTITUTION_REFERENCE_CODE", value, **kwargs),
            "bound_channels": bound}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("GLN-2026-11", "GLN202611"),
        ("gln 2026 11", "GLN202611"),
        ("ＧＬＮ２０２６１１", "GLN202611"),  # largura total (NFKC)
        ("GLN\u00a02026\u201311", "GLN202611"),  # NBSP e hífen tipográfico
        ("ABCDEF", "ABCDEF"),
        ("A" * 32, "A" * 32),
    ],
)
def test_code_normalization(raw: str, expected: str) -> None:
    assert normalize_reference_code(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["ABCDE", "A" * 33, "GLN_2026", "GLN.2026", "straße1", "GLNıNFO", "ГЛН2026", "", "------"],
)
def test_code_rejections(raw: str) -> None:
    with pytest.raises(NormalizationError) as info:
        normalize_reference_code(raw)
    assert info.value.reason is ReasonCode.INPUT_INVALID


CHANNELS = [
    entry("e-site", "URL_ORIGIN", "https://glina.example", label="Portal"),
    entry("e-mail", "EMAIL", "comunicados@glina.example", label="E-mail oficial"),
    entry("e-old", "EMAIL", "antigo@glina.example", status="REVOKED", label="E-mail antigo"),
]
CODES = [
    code("c-1", "GLN202611", ["e-site", "e-mail", "e-old"], label="Atualização cadastral"),
    code("c-2", "GLN202510", ["e-site"], status="REVOKED", label="Comunicado antigo"),
    code("c-3", "GLN202601", ["e-site"], hours=1, label="Comunicado expirado"),
]


def _document(entries: list[dict[str, Any]], prefixes: list[str]) -> AcceptedDocument:
    outcome = validate_document(
        parse_document(SIGNER.sign(SIGNER.payload(entries=entries, code_prefixes=prefixes))),
        parse_anchors(anchors(SIGNER)), LATER, None, verify)
    assert outcome.accepted is not None, outcome.reason
    return outcome.accepted


DOCUMENT = _document(CHANNELS + CODES, ["GLN"])


def _decide(value: str) -> Any:
    identifier = NormalizedIdentifier(ChannelType.INSTITUTION_REFERENCE_CODE,
                                      normalize_reference_code(value))
    return decide(DOCUMENT, identifier, LATER)


def test_recognized_code_returns_label_and_every_bound_channel_with_its_state() -> None:
    result = _decide("gln-2026-11")
    assert (result.state, result.reason_codes) == (VerificationState.RECOGNIZED,
                                                   (ReasonCode.EXACT_MATCH,))
    assert result.next_safe_action == CODE_RECOGNIZED_ACTION
    assert result.reference_code is not None
    assert result.reference_code.display_label == "Atualização cadastral"
    assert [(c.value, c.state, c.reason) for c in result.reference_code.bound_channels] == [
        ("https://glina.example", VerificationState.RECOGNIZED, ReasonCode.EXACT_MATCH),
        ("comunicados@glina.example", VerificationState.RECOGNIZED, ReasonCode.EXACT_MATCH),
        ("antigo@glina.example", VerificationState.NOT_RECOGNIZED, ReasonCode.CHANNEL_REVOKED),
    ]


@pytest.mark.parametrize(
    ("value", "reason"),
    [("GLN202510", ReasonCode.CHANNEL_REVOKED), ("GLN202601", ReasonCode.ENTRY_EXPIRED),
     ("GLN999999", ReasonCode.NO_MATCH), ("XYZ202611", ReasonCode.NO_MATCH)],  # sem prefixo
)
def test_unrecognized_codes_have_no_details(value: str, reason: ReasonCode) -> None:
    result = _decide(value)
    assert (result.state, result.reason_codes) == (VerificationState.NOT_RECOGNIZED, (reason,))
    assert result.reference_code is None


def test_code_never_authenticates_message_in_guidance() -> None:
    text = CODE_RECOGNIZED_ACTION.lower()
    assert "não prova" in text and "independente" in text
    assert "sem usar links, telefones ou respostas da própria mensagem" in text
    assert not any(word in text for word in ("fraude", "golpe", "falso", "seguro", "segura"))


@pytest.mark.parametrize(
    ("entries", "prefixes"),
    [
        ([*CHANNELS, code("c-x", "gln202611", ["e-site"])], ["GLN"]),  # não normalizado
        ([*CHANNELS, code("c-x", "ABC202611", ["e-site"])], ["GLN"]),  # prefixo não declarado
        ([*CHANNELS, code("c-x", "GLN202611", ["e-site"])], []),  # nenhum prefixo
        ([*CHANNELS, code("c-x", "GLN202611", ["e-site"])], ["gln"]),  # prefixo inválido
        ([*CHANNELS, code("c-x", "GLN1", ["e-site"])], ["GLN"]),  # curto demais
        ([*CHANNELS, code("c-a", "GLN202611", ["e-site"]), code("c-b", "GLN202612", ["c-a"])],
         ["GLN"]),  # código vinculado a outro código
    ],
)
def test_step12_rejects_incoherent_code_entries(entries: list[dict[str, Any]],
                                                prefixes: list[str]) -> None:
    payload = parse_payload(SIGNER.payload(entries=entries, code_prefixes=prefixes))
    assert consistency_problem(payload) is ReasonCode.SCHEMA_INVALID


def test_step12_accepts_coherent_codes() -> None:
    payload = parse_payload(SIGNER.payload(entries=CHANNELS + CODES, code_prefixes=["GLN"]))
    assert consistency_problem(payload) is None
