"""Evidência de simulação e comparações do design §8.3 (D-TX-5; ADR-0024, emenda de 2026-12-06).

Domínio puro: dados já validados pelo adaptador e comparações em inteiros (unidade mínima). Nada
aqui fala com o simulador. A evidência descreve o estado sintético do Anvil local do simulador,
restaurado depois da execução: não é execução real nem observação de rede pública.

- `unexpected_changes` (R-TX-018): mudanças medidas que o tipo semântico não explica.
- `event_mismatches` (R-TX-019): eventos emitidos que não correspondem ao delta medido.
Ambas devolvem None quando a comparação não pode ser feita (semântica não confirmada, conta
envolvida fora das contas lidas, chamada fora do catálogo): isso vira `NOT_EVALUATED`, nunca
resultado favorável. Só as contas lidas pelo simulador são comparadas (§6.1, nota de R-TX-018).
"""

from collections import defaultdict
from dataclasses import dataclass
from enum import StrEnum

from verity.transaction_intelligence.domain.model import (
    UINT256_MAX,
    DecodedCall,
    DecodingStatus,
    TransactionInput,
)

ZERO_ADDRESS = bytes(20)


class SimulationFailure(StrEnum):
    """Motivo de a simulação pedida não ter evidência (R-TX-020). Nada é inferido em nenhum."""

    SIMULATOR_NOT_CONFIGURED = "SIMULATOR_NOT_CONFIGURED"
    SIMULATION_NOT_SUPPORTED = "SIMULATION_NOT_SUPPORTED"  # fora da rede 31337 ou do catálogo
    SIMULATOR_TIMEOUT = "SIMULATOR_TIMEOUT"
    SIMULATOR_BUSY = "SIMULATOR_BUSY"
    SIMULATOR_RATE_LIMITED = "SIMULATOR_RATE_LIMITED"
    SIMULATOR_UNAVAILABLE = "SIMULATOR_UNAVAILABLE"
    SIMULATOR_INVALID_RESPONSE = "SIMULATOR_INVALID_RESPONSE"
    SIMULATOR_TEMPORARILY_DISABLED = "SIMULATOR_TEMPORARILY_DISABLED"


class SimEventKind(StrEnum):
    TRANSFER = "TRANSFER"
    APPROVAL = "APPROVAL"


@dataclass(frozen=True)
class SimAccount:
    address: bytes
    native_wei: int
    token_units: int


@dataclass(frozen=True)
class SimAllowance:
    owner: bytes
    spender: bytes
    units: int


@dataclass(frozen=True)
class SimEvent:
    kind: SimEventKind
    first: bytes  # `from` (Transfer) ou `owner` (Approval)
    second: bytes  # `to` (Transfer) ou `spender` (Approval)
    value: int


@dataclass(frozen=True)
class SimulationEvidence:
    """Resposta `simulation-evidence-v1` obtida pelo próprio backend (nunca pelo cliente)."""

    reverted: bool
    block_number: int
    gas_used: int
    effective_gas_price: int
    local_tx_hash: bytes  # hash no Anvil local do simulador; não existe em rede pública
    target_code_hash: bytes | None  # código em `to` lido antes da execução; None sem código
    state_contract: bytes  # contrato cujo estado de token foi lido
    state_contract_code_hash: bytes
    state_contract_symbol: str
    state_contract_decimals: int
    before: tuple[SimAccount, ...]
    after: tuple[SimAccount, ...]
    allowances_before: tuple[SimAllowance, ...]
    allowances_after: tuple[SimAllowance, ...]
    events: tuple[SimEvent, ...]

    @property
    def fee_wei(self) -> int:
        return self.gas_used * self.effective_gas_price

    @property
    def observed(self) -> frozenset[bytes]:
        return frozenset(a.address for a in self.before)

    def token_before(self, address: bytes) -> int | None:
        return next((a.token_units for a in self.before if a.address == address), None)

    def token_deltas(self) -> dict[bytes, int]:
        after = {a.address: a.token_units for a in self.after}
        return {a.address: after[a.address] - a.token_units for a in self.before
                if after[a.address] != a.token_units}

    def native_deltas(self) -> dict[bytes, int]:
        after = {a.address: a.native_wei for a in self.after}
        return {a.address: after[a.address] - a.native_wei for a in self.before
                if after[a.address] != a.native_wei}

    def allowance_after(self, owner: bytes, spender: bytes) -> int:
        return next((a.units for a in self.allowances_after
                     if (a.owner, a.spender) == (owner, spender)), 0)

    def allowance_changes(self) -> dict[tuple[bytes, bytes], tuple[int, int]]:
        old = {(a.owner, a.spender): a.units for a in self.allowances_before}
        new = {(a.owner, a.spender): a.units for a in self.allowances_after}
        return {pair: (old.get(pair, 0), new.get(pair, 0)) for pair in sorted(set(old) | set(new))
                if old.get(pair, 0) != new.get(pair, 0)}


def role_of(tx: TransactionInput, call: DecodedCall, address: bytes) -> str:
    """Papel da conta na transação, para a evidência não depender de endereço."""
    if address == tx.sender:
        return "sender"
    if address == tx.to:
        return "contract" if call.status is not DecodingStatus.NATIVE_VALUE else "recipient"
    if call.status is DecodingStatus.DECODED:
        for name, role in (("to", "recipient"), ("spender", "spender"), ("from", "owner"),
                           ("operator", "operator")):
            if any(p.name == name and p.value == address for p in call.params):
                return role
    return "other_account"


def _amount(call: DecodedCall) -> int:
    value = call.param("amount")
    return value if isinstance(value, int) and not isinstance(value, bool) else -1


def _address(call: DecodedCall, name: str) -> bytes:
    value = call.param(name)
    return value if isinstance(value, bytes) else ZERO_ADDRESS


def _is_token_call(tx: TransactionInput, call: DecodedCall, ev: SimulationEvidence) -> bool:
    return (call.status is DecodingStatus.DECODED and call.semantics_confirmed
            and call.function_id in {"F-01", "F-02", "F-03"} and tx.to == ev.state_contract)


def unexpected_changes(tx: TransactionInput, call: DecodedCall,
                       ev: SimulationEvidence) -> tuple[str, ...] | None:
    """R-TX-018 (§8.3). Delta esperado por tipo semântico; tudo o mais medido é inesperado."""
    native_expected: dict[bytes, int] = defaultdict(int)
    native_expected[tx.sender] -= tx.value + ev.fee_wei  # o remetente sempre paga o gás
    token_expected: dict[bytes, int] = defaultdict(int)
    allowance_rule: dict[tuple[bytes, bytes], tuple[str, int]] = {}
    check_native = True
    if call.status is DecodingStatus.NATIVE_VALUE:
        if ev.target_code_hash is None:  # NATIVE_TRANSFER: destino sem código
            native_expected[tx.to] += tx.value
        else:  # VALUE_CALL_TO_CONTRACT: o repasse do contrato não é conhecido
            check_native = False
    elif _is_token_call(tx, call, ev):
        amount = _amount(call)
        if call.function_id == "F-03":
            allowance_rule[(tx.sender, _address(call, "spender"))] = ("SET", amount)
        elif call.function_id == "F-01":
            token_expected[tx.sender] -= amount
            token_expected[_address(call, "to")] += amount
        else:  # F-02
            owner, recipient = _address(call, "from"), _address(call, "to")
            token_expected[owner] -= amount
            token_expected[recipient] += amount
            allowance_rule[(owner, tx.sender)] = ("DECREASE", amount)
    else:
        return None
    involved = {a for a, v in token_expected.items() if v} | {p for pair in allowance_rule
                                                               for p in pair}
    if not involved <= ev.observed or (check_native and not set(native_expected) <= ev.observed):
        return None  # alguma conta envolvida não foi lida: comparação incompleta
    issues: list[str] = []
    measured_token = ev.token_deltas()
    for address in sorted(ev.observed):
        got, want = measured_token.get(address, 0), token_expected.get(address, 0)
        if got != want:
            issues.append(f"TOKEN_BALANCE:{role_of(tx, call, address)}:{got:+d}")
    for (owner, spender), (before, after) in ev.allowance_changes().items():
        rule = allowance_rule.get((owner, spender))
        if rule is not None and _allowance_ok(rule, before, after):
            continue
        issues.append(f"ALLOWANCE:{role_of(tx, call, owner)}->{role_of(tx, call, spender)}:"
                      f"{before}->{after}")
    for (owner, spender), rule in allowance_rule.items():  # mudança esperada com outro valor
        if rule[0] == "SET" and ev.allowance_after(owner, spender) != rule[1] \
                and (owner, spender) not in ev.allowance_changes():
            issues.append(f"ALLOWANCE:{role_of(tx, call, owner)}->"
                          f"{role_of(tx, call, spender)}:not_set")
    if check_native:
        measured_native = ev.native_deltas()
        for address in sorted(ev.observed):
            got, want = measured_native.get(address, 0), native_expected.get(address, 0)
            if got != want:
                issues.append(f"NATIVE_BALANCE:{role_of(tx, call, address)}:{got:+d}")
    return tuple(issues)


def _allowance_ok(rule: tuple[str, int], before: int, after: int) -> bool:
    kind, amount = rule
    if kind == "SET":
        return after == amount
    if before == UINT256_MAX:  # autorização ilimitada: o contrato pode não reduzir
        return after in {UINT256_MAX, UINT256_MAX - amount}
    return after == before - amount


def event_mismatches(tx: TransactionInput, call: DecodedCall,
                     ev: SimulationEvidence) -> tuple[str, ...] | None:
    """R-TX-019. Os `Transfer` emitidos pelo contrato lido precisam explicar o delta de saldo de
    cada conta lida, e cada `Approval` precisa bater com a autorização depois. Redução de
    autorização sem evento é permitida pelo ERC-20 e não conta."""
    if not _is_token_call(tx, call, ev):
        return None
    implied: dict[bytes, int] = defaultdict(int)
    for event in ev.events:
        if event.kind is SimEventKind.TRANSFER:
            for address, sign in ((event.first, -1), (event.second, 1)):
                if address == ZERO_ADDRESS:
                    continue  # emissão ou queima
                if address not in ev.observed:
                    return None
                implied[address] += sign * event.value
        elif event.first not in ev.observed or event.second not in ev.observed:
            return None
    issues: list[str] = []
    measured = ev.token_deltas()
    for address in sorted(ev.observed):
        got, declared = measured.get(address, 0), implied.get(address, 0)
        if got != declared:
            issues.append(f"TRANSFER_EVENTS:{role_of(tx, call, address)}:measured={got:+d}:"
                          f"events={declared:+d}")
    for event in ev.events:
        if event.kind is SimEventKind.APPROVAL:
            after = ev.allowance_after(event.first, event.second)
            if after != event.value:
                issues.append(f"APPROVAL_EVENT:{role_of(tx, call, event.first)}->"
                              f"{role_of(tx, call, event.second)}:measured={after}:"
                              f"event={event.value}")
    return tuple(issues)
