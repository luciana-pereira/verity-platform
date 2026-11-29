from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, cast

import pytest
from trust_core.ed25519 import verify

from tests.support import FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors, entry
from verity.trust.application.message import MAX_IDENTIFIERS, VerifyMessage
from verity.trust.application.registry_state import RegistryStatus, TrustRegistryState
from verity.trust.application.verification import VerifyIdentifier
from verity.trust.domain.model import AcceptedDocument, ChannelType, MessageVerificationResult
from verity.trust.domain.policy import MESSAGE_ACTION, NO_IDENTIFIER_ACTION
from verity.trust.domain.reason_codes import ReasonCode, VerificationState
from verity.trust.domain.schema import parse_anchors, parse_signed_document
from verity.trust.domain.validation import validate_document
from verity.trust.infrastructure.unicode_security import UnicodeSecurity
from verity.trust.infrastructure.url_parser import AdaUrlParser

SIGNER = DocumentSigner()
LATER = NOW + timedelta(hours=1)
ENTRIES = [
    entry("e-site", "URL_ORIGIN", "https://glina.example"),
    entry("e-mail", "EMAIL", "comunicados@glina.example"),
    entry("e-tel", "PHONE_TEST", "+5511999990000"),
    {**entry("c-1", "INSTITUTION_REFERENCE_CODE", "GLN202611", label="Atualização cadastral"),
     "bound_channels": ["e-site", "e-mail"]},
]


def _document() -> AcceptedDocument:
    signed = SIGNER.sign(SIGNER.payload(entries=ENTRIES, code_prefixes=["GLN"]))
    outcome = validate_document(parse_signed_document(signed), parse_anchors(anchors(SIGNER)),
                                LATER, None, verify)
    assert outcome.accepted is not None
    return outcome.accepted


DOCUMENT = _document()


@dataclass
class FakeState:
    status: RegistryStatus = field(default_factory=lambda: RegistryStatus(DOCUMENT))

    def current(self) -> RegistryStatus:
        return self.status


@dataclass
class Counter:
    records: list[tuple[VerificationState, ReasonCode]] = field(default_factory=list)

    def record(self, state: VerificationState, primary_reason: ReasonCode) -> None:
        self.records.append((state, primary_reason))


def _use_case(status: RegistryStatus | None = None) -> tuple[VerifyMessage, Counter]:
    state = cast(TrustRegistryState, FakeState(status or RegistryStatus(DOCUMENT)))
    parser, clock, counter = AdaUrlParser(), FixedClock(LATER), Counter()
    verifier = VerifyIdentifier(state, parser, UnicodeSecurity(), clock, counter)
    return VerifyMessage(verifier, state, parser, clock, counter), counter


def _summary(result: MessageVerificationResult) -> list[tuple[Any, ...]]:
    return [(i.input_type, i.value_normalized, i.result.state, i.result.reason_codes)
            for i in result.items]


def test_one_result_per_identifier_and_no_message_state() -> None:
    text = ("Atualize em https://glina.example/cadastro ou fale com comunicados@glina.example. "
            "Ref GLN-2026-11. Dúvidas: +55 11 99999-0000 ou https://gliná.example")
    result = _use_case()[0].execute(text)
    assert result.state is None
    assert result.notices == ()
    assert result.next_safe_action == MESSAGE_ACTION
    assert _summary(result) == [
        (ChannelType.URL_ORIGIN, "https://glina.example", VerificationState.RECOGNIZED,
         (ReasonCode.EXACT_MATCH,)),
        (ChannelType.EMAIL, "comunicados@glina.example", VerificationState.RECOGNIZED,
         (ReasonCode.EXACT_MATCH,)),
        # O telefone não é canal vinculado ao código: o código recebe CODE_CHANNEL_MISMATCH.
        (ChannelType.INSTITUTION_REFERENCE_CODE, "GLN202611", VerificationState.RECOGNIZED,
         (ReasonCode.EXACT_MATCH, ReasonCode.CODE_CHANNEL_MISMATCH)),
        (ChannelType.PHONE_TEST, "+5511999990000", VerificationState.RECOGNIZED,
         (ReasonCode.EXACT_MATCH,)),
        (ChannelType.URL_ORIGIN, "https://xn--glin-8na.example", VerificationState.NOT_RECOGNIZED,
         (ReasonCode.NO_MATCH,)),
    ]
    assert all(text[i.start:i.end] for i in result.items)


def test_code_with_only_bound_channels_has_no_mismatch() -> None:
    result = _use_case()[0].execute("GLN202611 via https://glina.example")
    code = next(i for i in result.items if i.input_type is ChannelType.INSTITUTION_REFERENCE_CODE)
    assert code.result.reason_codes == (ReasonCode.EXACT_MATCH,)
    assert code.result.reference_code is not None


def test_no_identifier_found() -> None:
    use_case, counter = _use_case()
    result = use_case.execute("Olá, tudo bem? Responda esta mensagem. hxxp://glina[.]example")
    assert (result.items, result.state, result.notices) == (
        (), VerificationState.UNABLE_TO_CONFIRM, (ReasonCode.NO_IDENTIFIER_FOUND,))
    assert result.next_safe_action == NO_IDENTIFIER_ACTION
    assert counter.records == [(VerificationState.UNABLE_TO_CONFIRM,
                                ReasonCode.NO_IDENTIFIER_FOUND)]


def test_scheme_assumed_wallet_and_failed_normalization() -> None:
    wallet = "0x" + "ab" * 20
    result = _use_case()[0].execute(f"www.glina.example {wallet} http://glina.example")
    assert _summary(result) == [
        # www.glina.example é outra origem: sem correspondência por herança (ADR-0010).
        (ChannelType.URL_ORIGIN, "https://www.glina.example", VerificationState.NOT_RECOGNIZED,
         (ReasonCode.NO_MATCH, ReasonCode.SCHEME_ASSUMED)),
        (ChannelType.WALLET, None, VerificationState.UNABLE_TO_CONFIRM,
         (ReasonCode.INPUT_TYPE_NOT_SUPPORTED,)),
        (ChannelType.URL_ORIGIN, None, VerificationState.UNABLE_TO_CONFIRM,
         (ReasonCode.UNSUPPORTED_SCHEME,)),
    ]


def test_duplicates_merge_after_normalization_and_limit_is_twenty() -> None:
    hosts = " ".join(f"https://h{n}.example" for n in range(MAX_IDENTIFIERS + 1))
    result = _use_case()[0].execute(f"https://GLINA.example/a https://glina.example/b {hosts}")
    assert len(result.items) == MAX_IDENTIFIERS
    assert result.notices == (ReasonCode.IDENTIFIERS_TRUNCATED,)
    exact = _use_case()[0].execute(" ".join(f"https://h{n}.example" for n in range(20)))
    assert len(exact.items) == 20 and exact.notices == ()


def test_message_length_limit_is_exact() -> None:
    base = "https://glina.example "
    ok = base + "x" * (10_000 - len(base))
    assert len(_use_case()[0].execute(ok).items) == 1
    over = _use_case()[0].execute(ok + "x")
    assert (over.items, over.notices) == ((), (ReasonCode.INPUT_INVALID,))


@pytest.mark.parametrize(
    "status",
    [RegistryStatus(None, (ReasonCode.REGISTRY_UNAVAILABLE,)),
     RegistryStatus(None, (ReasonCode.CACHE_EXPIRED, ReasonCode.SIGNATURE_INVALID)),
     RegistryStatus(None, (ReasonCode.ROLLBACK_DETECTED,))],
)
def test_inconclusive_registry_never_recognizes_any_item(status: RegistryStatus) -> None:
    result = _use_case(status)[0].execute(
        "https://glina.example comunicados@glina.example GLN202611 +5511999990000")
    # Sem documento não há prefixos: o código não é extraído.
    assert [i.input_type for i in result.items] == [
        ChannelType.URL_ORIGIN, ChannelType.EMAIL, ChannelType.PHONE_TEST]
    assert {i.result.state for i in result.items} == {VerificationState.UNABLE_TO_CONFIRM}
    assert all(i.result.reason_codes[: len(status.reasons)] == status.reasons
               for i in result.items)


def test_metrics_count_each_item_by_primary_reason() -> None:
    use_case, counter = _use_case()
    use_case.execute("https://glina.example https://outro.example")
    assert counter.records == [(VerificationState.RECOGNIZED, ReasonCode.EXACT_MATCH),
                               (VerificationState.NOT_RECOGNIZED, ReasonCode.NO_MATCH)]


@pytest.mark.parametrize("text", [MESSAGE_ACTION, NO_IDENTIFIER_ACTION])
def test_message_guidance_vocabulary(text: str) -> None:
    lowered = text.lower()
    assert "independente" in lowered
    assert "não clique em links nem responda à mensagem" in lowered
    assert not any(word in lowered for word in ("fraude", "golpe", "falso", "seguro", "segura"))
