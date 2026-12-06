"""Carteiras no Trust (D-2B-7 revisada, Q-TX-5): EIP-55 e rede obrigatórios, entradas WALLET do
registro assinado e a consulta de reconhecimento. Sem rede: Keccak-256 local."""

import copy
from datetime import timedelta
from typing import Any

import pytest

from tests.support import FixedClock
from tests.trust_support import NOW, entry
from tests.unit.trust.test_registry_state import SIGNER, MemoryStore, Sources, _state
from verity.transaction_intelligence.infrastructure.keccak import keccak256
from verity.trust.application.recognition import RECOGNITION_QUERY_VERSION, RecognitionQuery
from verity.trust.application.registry_state import RegistryStatus
from verity.trust.domain.model import ChannelType, NormalizedIdentifier
from verity.trust.domain.normalization import NormalizationError, eip55, normalize
from verity.trust.domain.policy import decide
from verity.trust.domain.reason_codes import ReasonCode, VerificationState
from verity.trust.domain.schema import SchemaError, consistency_problem, parse_payload
from verity.trust.infrastructure.url_parser import AdaUrlParser

PARSER = AdaUrlParser()
W = ChannelType.WALLET
# Contas públicas do Anvil (sem valor): endereços EIP-55 conhecidos.
ANA = "0x70997970C51812dc3A010C7d01b50e0d17dc79C8"
OPERATOR = "0x90F79bf6EB2c4f870365E785982E1f101E93b906"
BRUNO = "0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC"
NOBODY = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed"  # vetor do EIP-55, fora do registro


def wallet(entry_id: str, address: str, chain_id: int, **kwargs: Any) -> dict[str, Any]:
    return {**entry(entry_id, "WALLET", address.lower(), **kwargs), "chain_id": chain_id}


ENTRIES = [
    wallet("w-ana", ANA, 1, label="Carteira de tesouraria (sintética)"),
    wallet("w-op", OPERATOR, 1, status="REVOKED"),
    wallet("w-bruno", BRUNO, 137, hours=1),  # vence uma hora depois de NOW
]


# ---------------------------------------------------------------- EIP-55 e normalização

@pytest.mark.parametrize("address", [
    # Vetores do EIP-55 (inclusive os que, por coincidência, ficam todo maiúsculo ou minúsculo).
    "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed", "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359",
    "0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB", "0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb",
    "0x52908400098527886E0F7030069857D2E4169EE7", "0xde709f2102306220921060314715629080e2fb77",
    ANA, OPERATOR, BRUNO,
])
def test_eip55_vectors(address: str) -> None:
    assert eip55(address[2:].lower(), keccak256) == address
    identifier = normalize(W, address, PARSER, chain_id=1, keccak=keccak256)
    assert identifier == NormalizedIdentifier(W, address.lower(), 1)


def _reason(raw: str, chain_id: int | None = 1, *, keccak: Any = keccak256) -> ReasonCode:
    with pytest.raises(NormalizationError) as error:
        normalize(W, raw, PARSER, chain_id=chain_id, keccak=keccak)
    return error.value.reason


@pytest.mark.parametrize(("raw", "reason"), [
    (ANA.lower(), ReasonCode.ADDRESS_CHECKSUM_INVALID),          # sem checksum
    ("0x" + ANA[2:].upper(), ReasonCode.ADDRESS_CHECKSUM_INVALID),
    (ANA.replace("C51812", "c51812"), ReasonCode.ADDRESS_CHECKSUM_INVALID),  # uma letra trocada
    (ANA[:-1], ReasonCode.INPUT_INVALID),                          # 39 dígitos
    (ANA + "0", ReasonCode.INPUT_INVALID),
    (ANA[2:], ReasonCode.INPUT_INVALID),                           # sem 0x
    ("0X" + ANA[2:], ReasonCode.INPUT_INVALID),
    ("0x" + "g" * 40, ReasonCode.INPUT_INVALID),
    ("", ReasonCode.INPUT_INVALID),
    ("0x" + "a" * 3000, ReasonCode.INPUT_INVALID),
])
def test_wallet_rejections(raw: str, reason: ReasonCode) -> None:
    assert _reason(raw) is reason


def test_network_is_required_and_validated_after_the_checksum() -> None:
    assert _reason(ANA, None) is ReasonCode.CHAIN_ID_REQUIRED
    for chain_id in (0, -1, 2**32 + 1, True):
        assert _reason(ANA, chain_id) is ReasonCode.INPUT_INVALID
    # Checksum inválido aparece antes da falta de rede: o endereço digitado está errado.
    assert _reason(ANA.lower(), None) is ReasonCode.ADDRESS_CHECKSUM_INVALID


def test_spaces_around_are_ignored_but_not_inside() -> None:
    assert normalize(W, f"  {ANA}\n", PARSER, chain_id=1, keccak=keccak256).value == ANA.lower()
    assert _reason(ANA[:10] + " " + ANA[10:]) is ReasonCode.INPUT_INVALID


def test_without_keccak_wallet_stays_unsupported() -> None:
    assert _reason(ANA, keccak=None) is ReasonCode.INPUT_TYPE_NOT_SUPPORTED


# ---------------------------------------------------------------- schema do registro

def _payload(entries: list[dict[str, Any]]) -> Any:
    return parse_payload(SIGNER.payload(entries=entries))


def test_wallet_entries_need_chain_id_and_a_lowercase_address() -> None:
    assert _payload([wallet("w", ANA, 1)]).entries[0].chain_id == 1
    without_chain = entry("w", "WALLET", ANA.lower())
    with pytest.raises(SchemaError):
        _payload([without_chain])
    with pytest.raises(SchemaError):
        _payload([{**entry("w", "WALLET", ANA), "chain_id": 1}])  # com checksum: não normalizado
    with pytest.raises(SchemaError):
        _payload([{**entry("w", "WALLET", "0x1234"), "chain_id": 1}])
    with pytest.raises(SchemaError):  # rede só faz sentido em carteira
        _payload([{**entry("d", "DOMAIN", "glina.example"), "chain_id": 1}])


def test_same_wallet_active_on_two_networks_is_consistent_but_not_twice_on_one() -> None:
    two_networks = _payload([wallet("a", ANA, 1), wallet("b", ANA, 137)])
    assert consistency_problem(two_networks) is None
    duplicated = _payload([wallet("a", ANA, 1), wallet("b", ANA, 1)])
    assert consistency_problem(duplicated) is ReasonCode.REVOCATION_STATE_INCONSISTENT


# ---------------------------------------------------------------- veredito e reconhecimento

def _accepted() -> Any:
    sources = Sources(document=SIGNER.sign(SIGNER.payload(entries=copy.deepcopy(ENTRIES))))
    status = _state(sources, MemoryStore(), FixedClock(NOW)).current()
    assert status.document is not None, status.reasons
    return status.document


@pytest.mark.parametrize(("address", "chain_id", "state", "reason"), [
    (ANA, 1, VerificationState.RECOGNIZED, ReasonCode.EXACT_MATCH),          # ativa
    (ANA, 137, VerificationState.NOT_RECOGNIZED, ReasonCode.NO_MATCH),       # rede incorreta
    (OPERATOR, 1, VerificationState.NOT_RECOGNIZED, ReasonCode.CHANNEL_REVOKED),
    (NOBODY, 1, VerificationState.NOT_RECOGNIZED, ReasonCode.NO_MATCH),
])
def test_wallet_verdict_by_network(address: str, chain_id: int, state: VerificationState,
                                   reason: ReasonCode) -> None:
    identifier = normalize(W, address, PARSER, chain_id=chain_id, keccak=keccak256)
    result = decide(_accepted(), identifier, NOW)
    assert (result.state, result.reason_codes) == (state, (reason,))


def test_expired_wallet_entry_is_not_recognized() -> None:
    identifier = normalize(W, BRUNO, PARSER, chain_id=137, keccak=keccak256)
    result = decide(_accepted(), identifier, NOW + timedelta(hours=2))
    assert (result.state, result.reason_codes) == (VerificationState.NOT_RECOGNIZED,
                                                   (ReasonCode.ENTRY_EXPIRED,))


class _FixedState:
    def __init__(self, status: RegistryStatus | Exception) -> None:
        self.status = status

    def current(self) -> RegistryStatus:
        if isinstance(self.status, Exception):
            raise self.status
        return self.status


def _query(status: RegistryStatus | Exception, now: Any = NOW) -> RecognitionQuery:
    return RecognitionQuery(_FixedState(status), FixedClock(now))  # type: ignore[arg-type]


def _raw(address: str) -> bytes:
    return bytes.fromhex(address[2:])


def test_recognition_query_states() -> None:
    query = _query(RegistryStatus(_accepted()))
    known = query.lookup(1, _raw(ANA))
    assert (known.state, known.reason) == (VerificationState.RECOGNIZED, ReasonCode.EXACT_MATCH)
    assert known.display_label == "Carteira de tesouraria (sintética)"
    assert known.version == RECOGNITION_QUERY_VERSION and known.chain_id == 1
    assert (known.registry_version.trust_epoch, known.registry_version.sequence) == (1, 1)  # type: ignore[union-attr]
    assert known.checked_at == NOW
    revoked = query.lookup(1, _raw(OPERATOR))
    assert (revoked.state, revoked.reason, revoked.display_label) == (
        VerificationState.NOT_RECOGNIZED, ReasonCode.CHANNEL_REVOKED, None)
    wrong_network = query.lookup(137, _raw(ANA))
    assert (wrong_network.state, wrong_network.reason, wrong_network.display_label) == (
        VerificationState.NOT_RECOGNIZED, ReasonCode.NO_MATCH, None)
    unknown = query.lookup(1, _raw(NOBODY))
    assert (unknown.state, unknown.display_label) == (VerificationState.NOT_RECOGNIZED, None)


def test_recognition_with_an_expired_wallet_entry() -> None:
    result = _query(RegistryStatus(_accepted()), NOW + timedelta(hours=2)).lookup(137,
                                                                                  _raw(BRUNO))
    assert (result.state, result.reason) == (VerificationState.NOT_RECOGNIZED,
                                             ReasonCode.ENTRY_EXPIRED)


def test_expired_registry_never_recognizes() -> None:
    old = SIGNER.payload(start=NOW - timedelta(hours=48), entries=copy.deepcopy(ENTRIES))
    state = _state(Sources(document=SIGNER.sign(old)), MemoryStore(), FixedClock(NOW))
    result = RecognitionQuery(state, FixedClock(NOW)).lookup(1, _raw(ANA))
    assert result.state is VerificationState.UNABLE_TO_CONFIRM
    assert result.reason is ReasonCode.REGISTRY_EXPIRED
    assert result.display_label is None and result.registry_version is None


def test_unavailable_registry_or_failure_is_unable_never_known() -> None:
    down = _query(RegistryStatus(None, (ReasonCode.REGISTRY_UNAVAILABLE,))).lookup(1, _raw(ANA))
    assert (down.state, down.reason) == (VerificationState.UNABLE_TO_CONFIRM,
                                         ReasonCode.REGISTRY_UNAVAILABLE)
    broken = _query(RuntimeError("boom")).lookup(1, _raw(ANA))
    assert (broken.state, broken.reason) == (VerificationState.UNABLE_TO_CONFIRM,
                                             ReasonCode.REGISTRY_UNAVAILABLE)


@pytest.mark.parametrize(("chain_id", "address"), [
    (0, _raw(ANA)), (2**32 + 1, _raw(ANA)), (True, _raw(ANA)),
    (1, b"\x00" * 19), (1, b"\x00" * 21), (1, ANA),
])
def test_recognition_rejects_malformed_queries(chain_id: Any, address: Any) -> None:
    result = _query(RegistryStatus(_accepted())).lookup(chain_id, address)
    assert (result.state, result.reason) == (VerificationState.UNABLE_TO_CONFIRM,
                                             ReasonCode.INPUT_INVALID)


def test_recognition_never_logs_the_address(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("DEBUG"):
        _query(RuntimeError("boom")).lookup(1, _raw(ANA))
        _query(RegistryStatus(_accepted())).lookup(1, _raw(ANA))
    text = " ".join(r.getMessage() + str(r.__dict__) for r in caplog.records)
    assert ANA.lower()[2:] not in text.lower()


def test_tampered_registry_never_recognizes() -> None:
    # Rótulo trocado depois da assinatura: o estado recusa o documento e nada é reconhecido.
    signed = SIGNER.sign(SIGNER.payload(entries=copy.deepcopy(ENTRIES)))
    signed["payload"]["entries"][0]["display_label"] = "Rótulo trocado"
    state = _state(Sources(document=signed), MemoryStore(), FixedClock(NOW))
    result = RecognitionQuery(state, FixedClock(NOW)).lookup(1, _raw(ANA))
    assert result.state is VerificationState.UNABLE_TO_CONFIRM
    assert result.reason is ReasonCode.SIGNATURE_INVALID
