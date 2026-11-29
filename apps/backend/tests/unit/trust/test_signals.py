from datetime import timedelta

import pytest
from trust_core.ed25519 import verify

from tests.trust_support import NOW, DocumentSigner, anchors, entry
from verity.trust.domain.model import AcceptedDocument, ChannelType
from verity.trust.domain.normalization import normalize
from verity.trust.domain.policy import decide, unable
from verity.trust.domain.reason_codes import ReasonCode, VerificationState
from verity.trust.domain.schema import parse_anchors, parse_signed_document
from verity.trust.domain.signals import build_host_index, host_of, unicode_signals
from verity.trust.domain.validation import validate_document
from verity.trust.infrastructure.unicode_security import UnicodeSecurity
from verity.trust.infrastructure.url_parser import AdaUrlParser

PARSER, UNICODE = AdaUrlParser(), UnicodeSecurity()
SIGNER = DocumentSigner()
LATER = NOW + timedelta(hours=1)
ENTRIES = [
    entry("e-1", "URL_ORIGIN", "https://glina.example"),
    entry("e-2", "EMAIL", "contato@paypal.example"),
    entry("e-3", "DOMAIN", "xn--bcher-kva.example"),
    entry("e-4", "DOMAIN", "apple.example", status="REVOKED"),
]


def _document() -> AcceptedDocument:
    outcome = validate_document(parse_signed_document(SIGNER.sign(SIGNER.payload(entries=ENTRIES))),
                                parse_anchors(anchors(SIGNER)), LATER, None, verify)
    assert outcome.accepted is not None
    return outcome.accepted


DOCUMENT = _document()
INDEX = build_host_index(DOCUMENT, PARSER, UNICODE)


def _verify(channel: ChannelType, raw: str) -> tuple[VerificationState, tuple[ReasonCode, ...]]:
    identifier = normalize(channel, raw, PARSER)
    base = decide(DOCUMENT, identifier, LATER)
    signals = unicode_signals(identifier, base.state, INDEX, PARSER, UNICODE)
    return base.state, base.reason_codes + signals


def test_index_holds_active_hosts_only() -> None:
    assert INDEX.hosts == {"glina.example", "paypal.example", "xn--bcher-kva.example"}


@pytest.mark.parametrize(
    ("channel", "raw", "expected"),
    [
        # Homógrafo de host registrado: estado inalterado, sinal adicional.
        (ChannelType.URL_ORIGIN, "https://glіna.example", (ReasonCode.NO_MATCH,
         ReasonCode.LOOKALIKE_SUSPECTED, ReasonCode.MIXED_SCRIPT)),
        (ChannelType.DOMAIN, "раураl.example", (ReasonCode.NO_MATCH,
         ReasonCode.LOOKALIKE_SUSPECTED, ReasonCode.MIXED_SCRIPT)),  # cirílico + l latino
        (ChannelType.DOMAIN, "\u043f\u0440\u0438\u043c\u0435\u0440.example",
         (ReasonCode.NO_MATCH,)),  # "пример", cirílico puro: sem sinal
        (ChannelType.EMAIL, "contato@pаypal.example", (ReasonCode.NO_MATCH,
         ReasonCode.LOOKALIKE_SUSPECTED, ReasonCode.MIXED_SCRIPT)),
        (ChannelType.URL_ORIGIN, "https://rnicrosoft.example", (ReasonCode.NO_MATCH,)),
        # Mesmo host em outro tipo: não é lookalike (é o mesmo host).
        (ChannelType.DOMAIN, "glina.example", (ReasonCode.NO_MATCH,)),
        # Entrada revogada não alimenta o índice.
        (ChannelType.DOMAIN, "аpple.example", (ReasonCode.NO_MATCH, ReasonCode.MIXED_SCRIPT)),
        # Mistura de scripts sem semelhança com o registro.
        (ChannelType.DOMAIN, "αβγabc.example", (ReasonCode.NO_MATCH, ReasonCode.MIXED_SCRIPT)),
        # Typosquatting não é detectado (limite documentado).
        (ChannelType.DOMAIN, "glina-invest.example", (ReasonCode.NO_MATCH,)),
        (ChannelType.PHONE_TEST, "+5511999990000", (ReasonCode.NO_MATCH,)),
    ],
)
def test_signals_follow_primary_reason_and_never_change_state(
    channel: ChannelType, raw: str, expected: tuple[ReasonCode, ...],
) -> None:
    state, reasons = _verify(channel, raw)
    assert state is VerificationState.NOT_RECOGNIZED
    assert reasons == expected


def test_recognized_never_carries_signals() -> None:
    assert _verify(ChannelType.URL_ORIGIN, "https://glina.example") == (
        VerificationState.RECOGNIZED, (ReasonCode.EXACT_MATCH,))
    assert _verify(ChannelType.DOMAIN, "bücher.example")[1] == (ReasonCode.EXACT_MATCH,)


def test_unavailable_registry_keeps_mixed_script_but_no_lookalike() -> None:
    identifier = normalize(ChannelType.DOMAIN, "glіna.example", PARSER)
    base = unable((ReasonCode.REGISTRY_UNAVAILABLE,), LATER)
    signals = unicode_signals(identifier, base.state, None, PARSER, UNICODE)
    assert signals == (ReasonCode.MIXED_SCRIPT,)


@pytest.mark.parametrize(
    ("channel", "value", "host"),
    [(ChannelType.URL_ORIGIN, "https://a.example:8443", "a.example"),
     (ChannelType.URL_ORIGIN, "https://a.example", "a.example"),
     (ChannelType.EMAIL, "x@y.example", "y.example"),
     (ChannelType.PHONE_TEST, "+5511", None),
     (ChannelType.INSTITUTION_REFERENCE_CODE, "GLN123456", None)],
)
def test_host_of(channel: ChannelType, value: str, host: str | None) -> None:
    assert host_of(channel, value) == host
