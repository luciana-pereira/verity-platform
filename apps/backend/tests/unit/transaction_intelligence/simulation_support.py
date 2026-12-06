"""Evidências sintéticas de simulação para os testes (formato já validado pelo adaptador)."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

from tests.unit.transaction_intelligence.support import DEMO_TOKEN, to_checksum_bytes
from verity.transaction_intelligence.application.analysis import AnalyzeTransaction
from verity.transaction_intelligence.application.ports import SimulationError
from verity.transaction_intelligence.domain.catalog import DEMO_TOKEN as DEMO_PROFILE
from verity.transaction_intelligence.domain.model import Analysis, Outcome, TransactionInput
from verity.transaction_intelligence.domain.simulation import (
    SimAccount,
    SimAllowance,
    SimEvent,
    SimEventKind,
    SimulationEvidence,
    SimulationFailure,
)
from verity.transaction_intelligence.infrastructure.keccak import keccak256

TODAY = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
UNIT = 10**18
GAS, PRICE = 46_000, 1_000_000_000
DEMO = bytes.fromhex(DEMO_TOKEN[2:])
ISSUER = bytes.fromhex("f39fd6e51aad88f6f4ce6ab8827279cfffb92266")
ANA = bytes.fromhex("70997970c51812dc3a010c7d01b50e0d17dc79c8")
BRUNO = bytes.fromhex("3c44cdddb6a900fa2b585dd299e03d12fa4293bc")
OPERATOR = bytes.fromhex("90f79bf6eb2c4f870365e785982e1f101e93b906")
ACCOUNTS = (ISSUER, ANA, BRUNO, OPERATOR)
START_NATIVE = 100 * UNIT
START_TOKENS = {ISSUER: 999_000 * UNIT, ANA: 1_000 * UNIT, BRUNO: 0, OPERATOR: 0}
START_ALLOWANCE = {(ANA, OPERATOR): 200 * UNIT}


def evidence(*, sender: bytes = ANA, token: dict[bytes, int] | None = None,
             native: dict[bytes, int] | None = None,
             allowances: dict[tuple[bytes, bytes], int] | None = None,
             events: tuple[SimEvent, ...] = (), reverted: bool = False,
             target_code: bytes | None = DEMO_PROFILE.runtime_code_hash,
             fee: int | None = None) -> SimulationEvidence:
    """`token` e `native` são deltas por conta; `allowances` é o valor depois por par."""
    paid = GAS * PRICE if fee is None else fee
    token, native = token or {}, dict(native or {})
    native.setdefault(sender, 0)
    native[sender] -= paid
    before = tuple(SimAccount(a, START_NATIVE, START_TOKENS[a]) for a in ACCOUNTS)
    after = tuple(SimAccount(a, START_NATIVE + native.get(a, 0),
                             START_TOKENS[a] + token.get(a, 0)) for a in ACCOUNTS)
    final = dict(START_ALLOWANCE)
    final.update(allowances or {})
    return SimulationEvidence(
        reverted=reverted, block_number=12, gas_used=GAS, effective_gas_price=PRICE,
        local_tx_hash=bytes(32), target_code_hash=target_code, state_contract=DEMO,
        state_contract_code_hash=DEMO_PROFILE.runtime_code_hash, state_contract_symbol="VDT",
        state_contract_decimals=18, before=before, after=after,
        allowances_before=tuple(SimAllowance(o, s, v) for (o, s), v in START_ALLOWANCE.items()),
        allowances_after=tuple(SimAllowance(o, s, v) for (o, s), v in final.items() if v),
        events=events)


def transfer_event(source: bytes, target: bytes, value: int) -> SimEvent:
    return SimEvent(SimEventKind.TRANSFER, source, target, value)


def approval_event(owner: bytes, spender: bytes, value: int) -> SimEvent:
    return SimEvent(SimEventKind.APPROVAL, owner, spender, value)


@dataclass
class FakeSimulator:
    """`SimulationPort` sintético: devolve a evidência ou lança a falha."""

    result: SimulationEvidence | SimulationFailure | Callable[[TransactionInput],
                                                               SimulationEvidence]
    calls: list[TransactionInput] = field(default_factory=list)

    def simulate(self, tx: TransactionInput) -> SimulationEvidence:
        self.calls.append(tx)
        if isinstance(self.result, SimulationFailure):
            raise SimulationError(self.result)
        if isinstance(self.result, SimulationEvidence):
            return self.result
        return self.result(tx)


def analyze(data: str, port: FakeSimulator | None, *, sender: str = "", to: str = DEMO_TOKEN,
            value: str = "0", chain_id: int = 31337, simulate: bool = True) -> Analysis:
    use_case = AnalyzeTransaction(keccak256, clock=lambda: TODAY, simulator=port)
    return use_case.execute(chain_id=chain_id, sender=sender or to_checksum_bytes(ANA), to=to,
                            value=value, data=data, simulate=simulate)


def outcomes(result: Analysis, *rules: str) -> tuple[Outcome, ...]:
    by_id = {f.rule_id: f.outcome for f in result.findings}
    return tuple(by_id[r] for r in rules)


__all__ = ["ACCOUNTS", "ANA", "BRUNO", "DEMO", "GAS", "ISSUER", "OPERATOR", "PRICE", "TODAY",
           "UNIT", "FakeSimulator", "analyze", "approval_event", "evidence", "outcomes",
           "replace", "to_checksum_bytes", "transfer_event"]
