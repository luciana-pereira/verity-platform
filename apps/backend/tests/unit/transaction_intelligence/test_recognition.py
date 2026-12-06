"""Reconhecimento de contrapartes: ACL de Trust e RuleSet 1.1.0 (design §6.1 e §7; AC-TX-09).
Sem rede e sem Trust: a consulta é substituída por registros sintéticos."""

import logging
from dataclasses import dataclass, field

import pytest

from tests.unit.transaction_intelligence.support import (
    OTHER,
    SENDER,
    TOKEN,
    approve,
    set_approval_for_all,
    transfer,
)
from verity.transaction_intelligence.application.analysis import AnalyzeTransaction
from verity.transaction_intelligence.application.recognition import TrustRecognitionAdapter
from verity.transaction_intelligence.domain.decoding import decode
from verity.transaction_intelligence.domain.model import (
    Analysis,
    CounterpartyRecognition,
    Level,
    Limitation,
    Outcome,
    Recognition,
    RecognitionStatus,
)
from verity.transaction_intelligence.domain.rules import evaluate
from verity.transaction_intelligence.domain.validation import validate
from verity.transaction_intelligence.infrastructure.keccak import keccak256

KNOWN, UNKNOWN, REVOKED, UNAVAILABLE = (RecognitionStatus.KNOWN, RecognitionStatus.UNKNOWN,
                                        RecognitionStatus.REVOKED, RecognitionStatus.UNAVAILABLE)
OTHER_BYTES = bytes.fromhex(OTHER[2:])
RULES = ("R-TX-005", "R-TX-006", "R-TX-007")


@dataclass(frozen=True)
class Version:
    trust_epoch: int = 1
    sequence: int = 7


@dataclass(frozen=True)
class Record:
    """Mesma forma do DTO `recognition-query-v1` de Trust."""

    state: str
    reason: str
    chain_id: int = 1
    version: str = "recognition-query-v1"
    registry_version: Version | None = field(default_factory=Version)
    display_label: str | None = None


@dataclass
class Source:
    """Registro sintético: (rede, endereço) → resposta; o resto é NO_MATCH."""

    entries: dict[tuple[int, bytes], tuple[str, str, str | None]] = field(default_factory=dict)
    fail: bool = False
    calls: list[tuple[int, bytes]] = field(default_factory=list)

    def lookup(self, chain_id: int, address: bytes) -> Record:
        self.calls.append((chain_id, address))
        if self.fail:
            raise RuntimeError("trust down")
        state, reason, label = self.entries.get((chain_id, address),
                                                ("NOT_RECOGNIZED", "NO_MATCH", None))
        return Record(state, reason, chain_id, display_label=label)


def registered(state: str, reason: str, label: str | None = None,
               chain_id: int = 1) -> Source:
    return Source({(chain_id, OTHER_BYTES): (state, reason, label)})


def analyze(source: Source | None, data: str, chain_id: int = 1, value: str = "0",
            to: str = TOKEN) -> Analysis:
    port = None if source is None else TrustRecognitionAdapter(source)
    return AnalyzeTransaction(keccak256, port).execute(
        chain_id=chain_id, sender=SENDER, to=to, value=value, data=data, simulate=False)


def outcomes(analysis: Analysis) -> dict[str, Outcome]:
    return {f.rule_id: f.outcome for f in analysis.findings if f.rule_id in RULES}


# ------------------------------------------------------------------------------ ACL


@pytest.mark.parametrize(("state", "reason", "expected"), [
    ("RECOGNIZED", "EXACT_MATCH", KNOWN),
    ("NOT_RECOGNIZED", "CHANNEL_REVOKED", REVOKED),
    ("NOT_RECOGNIZED", "NO_MATCH", UNKNOWN),
    ("NOT_RECOGNIZED", "ENTRY_EXPIRED", UNKNOWN),
    ("NOT_RECOGNIZED", "ENTRY_NOT_YET_VALID", UNKNOWN),
    ("UNABLE_TO_CONFIRM", "REGISTRY_EXPIRED", UNAVAILABLE),
    ("UNABLE_TO_CONFIRM", "REGISTRY_UNAVAILABLE", UNAVAILABLE),
    ("UNABLE_TO_CONFIRM", "INPUT_INVALID", UNAVAILABLE),
    ("OUTRO_ESTADO", "EXACT_MATCH", UNAVAILABLE),
])
def test_acl_translates_trust_states(state: str, reason: str,
                                     expected: RecognitionStatus) -> None:
    label = "Tesouraria sintética" if state == "RECOGNIZED" else None
    result = TrustRecognitionAdapter(registered(state, reason, label)).recognize(1, OTHER_BYTES)
    assert result.status is expected
    assert result.label == label
    assert result.registry_version == (1, 7)


def test_acl_never_returns_known_for_incoherent_answers() -> None:
    class Wrong(Source):
        def lookup(self, chain_id: int, address: bytes) -> Record:
            return Record("RECOGNIZED", "EXACT_MATCH", chain_id + 1, display_label="x")

    class OldVersion(Source):
        def lookup(self, chain_id: int, address: bytes) -> Record:
            return Record("RECOGNIZED", "EXACT_MATCH", chain_id, version="recognition-query-v0")

    for source in (Wrong(), OldVersion(), Source(fail=True)):
        assert TrustRecognitionAdapter(source).recognize(1, OTHER_BYTES) == \
            Recognition(UNAVAILABLE)


def test_label_exists_only_with_known() -> None:
    with pytest.raises(ValueError, match="KNOWN"):
        Recognition(UNKNOWN, "rótulo")
    # Reconhecida sem rótulo utilizável: continua KNOWN e nenhum nome é inventado.
    blank = registered("RECOGNIZED", "EXACT_MATCH", "   ")
    assert TrustRecognitionAdapter(blank).recognize(1, OTHER_BYTES) == \
        Recognition(KNOWN, None, (1, 7))


# ------------------------------------------------------------------ RuleSet 1.1.0


def test_known_counterparty_triggers_no_recognition_rule() -> None:
    result = analyze(registered("RECOGNIZED", "EXACT_MATCH", "Tesouraria sintética"),
                     transfer(OTHER, 10))
    assert outcomes(result) == dict.fromkeys(RULES, Outcome.NOT_TRIGGERED)
    assert result.ruleset_version == "1.1.0"
    assert {f.rule_version for f in result.findings if f.rule_id in RULES} == {"1.1.0"}
    assert {f.rule_version for f in result.findings if f.rule_id not in RULES} == {"1.0.0"}
    assert result.counterparties == (CounterpartyRecognition(
        "to", OTHER_BYTES, Recognition(KNOWN, "Tesouraria sintética", (1, 7))),)
    assert Limitation.WALLET_RECOGNITION_NOT_AVAILABLE not in result.limitations


def test_unknown_counterparty_is_caution_never_fraud() -> None:
    result = analyze(Source(), approve(OTHER, 5))
    assert outcomes(result) == {"R-TX-005": Outcome.TRIGGERED, "R-TX-006": Outcome.NOT_TRIGGERED,
                                "R-TX-007": Outcome.NOT_TRIGGERED}
    finding = next(f for f in result.findings if f.rule_id == "R-TX-005")
    assert (finding.level, finding.reason_code) == (Level.CAUTION, "COUNTERPARTY_UNKNOWN")
    assert finding.evidence[0].fields == (("spender", "UNKNOWN"),)
    assert result.counterparties is not None and result.counterparties[0].recognition.label is None
    assert Limitation.WALLET_RECOGNITION_NOT_AVAILABLE not in result.limitations


def test_revoked_counterparty_is_high() -> None:
    result = analyze(registered("NOT_RECOGNIZED", "CHANNEL_REVOKED"),
                     set_approval_for_all(OTHER, True))
    assert outcomes(result) == {"R-TX-005": Outcome.NOT_TRIGGERED, "R-TX-006": Outcome.TRIGGERED,
                                "R-TX-007": Outcome.NOT_TRIGGERED}
    finding = next(f for f in result.findings if f.rule_id == "R-TX-006")
    assert finding.level is Level.HIGH and finding.evidence[0].fields == (("operator", "REVOKED"),)
    assert result.summary.highest_level == "HIGH"


def test_expired_entry_is_unknown_and_expired_registry_is_unavailable() -> None:
    entry = analyze(registered("NOT_RECOGNIZED", "ENTRY_EXPIRED"), transfer(OTHER, 1))
    assert outcomes(entry)["R-TX-005"] is Outcome.TRIGGERED
    registry = analyze(registered("UNABLE_TO_CONFIRM", "REGISTRY_EXPIRED"), transfer(OTHER, 1))
    assert outcomes(registry) == {"R-TX-005": Outcome.NOT_EVALUATED,
                                  "R-TX-006": Outcome.NOT_EVALUATED,
                                  "R-TX-007": Outcome.TRIGGERED}
    assert Limitation.WALLET_RECOGNITION_NOT_AVAILABLE in registry.limitations


def test_trust_unavailable_keeps_the_analysis_and_is_undetermined() -> None:
    result = analyze(Source(fail=True), transfer(OTHER, 1))
    assert result.call.function_id == "F-01"
    assert outcomes(result)["R-TX-007"] is Outcome.TRIGGERED
    assert {"R-TX-005", "R-TX-006"} <= set(result.summary.not_evaluated)
    assert result.summary.undetermined is True
    assert Limitation.WALLET_RECOGNITION_NOT_AVAILABLE in result.limitations


def test_port_exception_is_unavailable_too() -> None:
    class Broken:
        def recognize(self, chain_id: int, address: bytes) -> Recognition:
            raise RuntimeError("bug")

    result = AnalyzeTransaction(keccak256, Broken()).execute(
        chain_id=1, sender=SENDER, to=TOKEN, value="0", data=transfer(OTHER, 1), simulate=False)
    assert outcomes(result)["R-TX-007"] is Outcome.TRIGGERED


@pytest.mark.parametrize(("statuses", "expected"), [
    ((KNOWN, KNOWN), ("NOT_TRIGGERED", "NOT_TRIGGERED", "NOT_TRIGGERED")),
    ((KNOWN, UNKNOWN), ("TRIGGERED", "NOT_TRIGGERED", "NOT_TRIGGERED")),
    ((UNKNOWN, REVOKED), ("TRIGGERED", "TRIGGERED", "NOT_TRIGGERED")),
    ((KNOWN, UNAVAILABLE), ("NOT_EVALUATED", "NOT_EVALUATED", "TRIGGERED")),
    ((REVOKED, UNAVAILABLE), ("NOT_EVALUATED", "TRIGGERED", "TRIGGERED")),
    ((UNKNOWN, REVOKED, UNAVAILABLE), ("TRIGGERED", "TRIGGERED", "TRIGGERED")),
])
def test_multiple_counterparties_are_combined(statuses: tuple[RecognitionStatus, ...],
                                              expected: tuple[str, str, str]) -> None:
    # O catálogo v1 tem no máximo uma contraparte por chamada; a combinação é regra de domínio.
    tx = validate(1, SENDER, TOKEN, "0", transfer(OTHER, 1), keccak256)
    items = tuple(CounterpartyRecognition(f"role_{i}", bytes([i + 1]) * 20, Recognition(s))
                  for i, s in enumerate(statuses))
    findings = {f.rule_id: f for f in evaluate(tx, decode(tx), False, items)}
    assert tuple(findings[r].outcome.value for r in RULES) == expected
    triggered = [findings[r] for r in RULES if findings[r].outcome is Outcome.TRIGGERED]
    for finding in triggered:  # papel e estado de cada contraparte, nenhum endereço
        assert finding.evidence[0].fields == tuple(
            (f"role_{i}", s.value) for i, s in enumerate(statuses))


def test_each_address_is_looked_up_once_per_analysis() -> None:
    source = Source()
    analyze(source, transfer(OTHER, 1))
    assert source.calls == [(1, OTHER_BYTES)]


def test_without_counterparty_or_understanding_trust_is_not_consulted() -> None:
    source = Source()
    no_op = analyze(source, "0x")
    assert outcomes(no_op) == dict.fromkeys(RULES, Outcome.NOT_TRIGGERED)
    unknown = analyze(source, "0x39509351" + "00" * 64)
    assert outcomes(unknown) == dict.fromkeys(RULES, Outcome.NOT_EVALUATED)
    assert source.calls == [] and unknown.counterparties == ()


def test_native_value_destination_is_a_counterparty() -> None:
    source = Source()
    result = analyze(source, "0x", value="1", to=OTHER)
    assert source.calls == [(1, OTHER_BYTES)]
    assert outcomes(result)["R-TX-005"] is Outcome.TRIGGERED


@pytest.mark.parametrize("chain_id", [31337, 1, 137, 56, 42161, 8453])
def test_recognition_is_per_network(chain_id: int) -> None:
    # Registrada só na rede 137: nas demais, a mesma carteira não é reconhecida.
    source = registered("RECOGNIZED", "EXACT_MATCH", "Carteira sintética", chain_id=137)
    result = analyze(source, transfer(OTHER, 1), chain_id=chain_id)
    assert result.network is not None and result.network.chain_id == chain_id
    status = result.counterparties[0].recognition.status if result.counterparties else None
    assert status is (KNOWN if chain_id == 137 else UNKNOWN)
    assert source.calls == [(chain_id, OTHER_BYTES)]


def test_without_the_port_the_previous_ruleset_is_preserved() -> None:
    before = analyze(None, transfer(OTHER, 1))
    assert before.ruleset_version == "1.0.0" and before.counterparties is None
    assert outcomes(before) == dict.fromkeys(RULES, Outcome.NOT_EVALUATED)
    assert {f.rule_version for f in before.findings} == {"1.0.0"}
    assert Limitation.WALLET_RECOGNITION_NOT_AVAILABLE in before.limitations


def test_failures_never_log_the_address(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    analyze(Source(fail=True), transfer(OTHER, 1))
    assert [getattr(r, "error_type", None) for r in caplog.records] == ["RuntimeError"]
    dumped = " ".join(str(vars(r)) for r in caplog.records).lower()
    assert OTHER[2:].lower() not in dumped and "trust down" not in dumped
