"""Regras de risco `RuleSet` v1.0.0 (design §6), determinísticas (ADR-0008).

Toda regra aparece na resposta com `TRIGGERED`, `NOT_TRIGGERED` ou `NOT_EVALUATED`. Quando a
chamada não foi entendida, as regras que dependem dela ficam `NOT_EVALUATED`, nunca
`NOT_TRIGGERED`: não entender não é evidência favorável (I-TX-14). Não existe nível `SAFE`.
"""

from collections.abc import Callable
from dataclasses import dataclass

from verity.transaction_intelligence.domain.catalog import profile_for
from verity.transaction_intelligence.domain.model import (
    UNLIMITED_ALLOWANCE_THRESHOLD,
    DecodedCall,
    DecodingStatus,
    Evidence,
    EvidenceSource,
    Level,
    Outcome,
    RiskFinding,
    Summary,
    TransactionInput,
)

RULESET_VERSION = "1.0.0"
_RULE_VERSION = "1.0.0"
_ZERO_ADDRESS = bytes(20)
_UNDERSTOOD = frozenset({DecodingStatus.DECODED, DecodingStatus.NO_OPERATION,
                         DecodingStatus.NATIVE_VALUE})


@dataclass(frozen=True)
class Context:
    tx: TransactionInput
    call: DecodedCall
    simulate_requested: bool

    @property
    def understood(self) -> bool:
        return self.call.status in _UNDERSTOOD

    def is_function(self, *function_ids: str) -> bool:
        return self.call.status is DecodingStatus.DECODED and self.call.function_id in function_ids

    def counterparties(self) -> list[tuple[str, bytes]]:
        """Contrapartes: spender, operador e destinatário dos parâmetros; o destino do valor."""
        if self.call.status is DecodingStatus.NATIVE_VALUE:
            return [("to", self.tx.to)]
        names = {"F-01": ("to",), "F-02": ("to",), "F-03": ("spender",), "F-06": ("operator",)}
        if self.call.status is not DecodingStatus.DECODED or self.call.function_id is None:
            return []
        return [(n, bytes(self.call.param(n))) for n in names.get(self.call.function_id, ())
                if isinstance(self.call.param(n), bytes)]


Decision = tuple[Outcome, tuple[tuple[str, str], ...]]


def _amount(ctx: Context) -> int:
    value = ctx.call.param("amount")
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


# -- regras que dependem só da decodificação estática ----------------------------------------

def r001(ctx: Context) -> Decision:
    if not ctx.understood:
        return Outcome.NOT_EVALUATED, ()
    if not ctx.is_function("F-03"):
        return Outcome.NOT_TRIGGERED, ()
    amount = _amount(ctx)
    triggered = amount >= UNLIMITED_ALLOWANCE_THRESHOLD
    return (Outcome.TRIGGERED if triggered else Outcome.NOT_TRIGGERED,
            (("amount", str(amount)), ("threshold", str(UNLIMITED_ALLOWANCE_THRESHOLD))))


def r003(ctx: Context) -> Decision:
    if not ctx.understood:
        return Outcome.NOT_EVALUATED, ()
    hit = ctx.is_function("F-06") and ctx.call.param("approved") is True
    return (Outcome.TRIGGERED, (("approved", "true"),)) if hit else (Outcome.NOT_TRIGGERED, ())


def r004(ctx: Context) -> Decision:
    if not ctx.understood:
        return Outcome.NOT_EVALUATED, ()
    hit = ctx.is_function("F-06") and ctx.call.param("approved") is False
    return (Outcome.TRIGGERED, (("approved", "false"),)) if hit else (Outcome.NOT_TRIGGERED, ())


def r008(ctx: Context) -> Decision:
    if not ctx.understood:
        return Outcome.NOT_EVALUATED, ()
    if ctx.is_function("F-01", "F-02"):
        return Outcome.TRIGGERED, (("amount", str(_amount(ctx))),)
    return Outcome.NOT_TRIGGERED, ()


def r009(ctx: Context) -> Decision:
    if not ctx.understood:
        return Outcome.NOT_EVALUATED, ()
    if ctx.is_function("F-02") and ctx.call.param("from") != ctx.tx.sender:
        return Outcome.TRIGGERED, (("param_from_differs_from_sender", "true"),)
    return Outcome.NOT_TRIGGERED, ()


def r010(ctx: Context) -> Decision:
    hit = ctx.tx.value > 0  # I-TX-13: independente da função
    return (Outcome.TRIGGERED if hit else Outcome.NOT_TRIGGERED), (("value", str(ctx.tx.value)),)


def r011(ctx: Context) -> Decision:
    if ctx.tx.value == 0:
        return Outcome.NOT_TRIGGERED, ()
    if not ctx.understood:
        return Outcome.NOT_EVALUATED, ()
    hit = ctx.is_function("F-03", "F-06")
    return (Outcome.TRIGGERED if hit else Outcome.NOT_TRIGGERED), (("value", str(ctx.tx.value)),)


def r012(ctx: Context) -> Decision:
    if ctx.call.status is DecodingStatus.UNKNOWN_FUNCTION and ctx.call.selector is not None:
        return Outcome.TRIGGERED, (("selector", "0x" + ctx.call.selector.hex()),)
    return Outcome.NOT_TRIGGERED, ()


def r013(ctx: Context) -> Decision:
    if ctx.call.status is DecodingStatus.DECODED and ctx.call.profile_required \
            and not ctx.call.semantics_confirmed:
        return Outcome.TRIGGERED, (("function_id", str(ctx.call.function_id)),
                                   ("profile", "absent"))
    return Outcome.NOT_TRIGGERED, ()


def r014(ctx: Context) -> Decision:
    failed = ctx.call.status in {DecodingStatus.DECODING_FAILED,
                                 DecodingStatus.NON_CANONICAL_ENCODING}
    if failed:
        return Outcome.TRIGGERED, (("decoding_status", ctx.call.status.value),
                                   ("calldata_bytes", str(len(ctx.tx.data))))
    return Outcome.NOT_TRIGGERED, ()


def r015(ctx: Context) -> Decision:
    if ctx.call.status is DecodingStatus.CALLDATA_TRAILING_BYTES:
        return Outcome.TRIGGERED, (("calldata_bytes", str(len(ctx.tx.data))),)
    return Outcome.NOT_TRIGGERED, ()


def r016(ctx: Context) -> Decision:
    if not ctx.understood:
        return Outcome.NOT_EVALUATED, ()
    zero = [name for name, address in ctx.counterparties() if address == _ZERO_ADDRESS]
    if zero:
        return Outcome.TRIGGERED, tuple(("zero_address_field", name) for name in zero)
    return Outcome.NOT_TRIGGERED, ()


def r020(ctx: Context) -> Decision:
    # FR-TX-14: sem simulador nesta versão; o pedido nunca vira resultado inferido.
    if ctx.simulate_requested:
        return Outcome.TRIGGERED, (("simulation", "SIMULATION_UNAVAILABLE"),)
    return Outcome.NOT_TRIGGERED, ()


def r021(ctx: Context) -> Decision:
    hit = ctx.call.status is DecodingStatus.NO_OPERATION
    return (Outcome.TRIGGERED, (("value", "0"), ("calldata_bytes", "0"))) if hit \
        else (Outcome.NOT_TRIGGERED, ())


def r022(ctx: Context) -> Decision:
    if ctx.call.status is not DecodingStatus.NATIVE_VALUE:
        return Outcome.NOT_TRIGGERED, ()
    if profile_for(ctx.tx.chain_id, ctx.tx.to) is not None:
        return Outcome.TRIGGERED, (("target", "contract_profile"),)
    return Outcome.NOT_EVALUATED, ()  # sem perfil e sem simulação, o tipo não é conhecido


def r023(ctx: Context) -> Decision:
    hit = (ctx.call.status is DecodingStatus.NATIVE_VALUE
           and profile_for(ctx.tx.chain_id, ctx.tx.to) is None)
    return (Outcome.TRIGGERED, (("target", "unverified"),)) if hit else (Outcome.NOT_TRIGGERED, ())


# -- regras que dependem de evidência que esta versão não produz ------------------------------

def _needs_recognition(ctx: Context) -> Decision:
    # Trust ainda não reconhece carteiras e contratos (`WALLET`): sem consulta, não avaliada.
    if ctx.understood and not ctx.counterparties():
        return Outcome.NOT_TRIGGERED, ()
    return Outcome.NOT_EVALUATED, ()


def r002(ctx: Context) -> Decision:
    if ctx.understood and not ctx.is_function("F-03"):
        return Outcome.NOT_TRIGGERED, ()
    return Outcome.NOT_EVALUATED, ()  # exige leitura de saldo antes (simulação)


def _needs_simulation(ctx: Context) -> Decision:
    return Outcome.NOT_EVALUATED, ()


@dataclass(frozen=True)
class Rule:
    rule_id: str
    reason_code: str
    level: Level
    source: EvidenceSource
    evaluate: Callable[[Context], Decision]


RULES: tuple[Rule, ...] = (
    Rule("R-TX-001", "UNLIMITED_ALLOWANCE", Level.HIGH, EvidenceSource.STATIC_DECODE, r001),
    Rule("R-TX-002", "ALLOWANCE_EXCEEDS_BALANCE", Level.CAUTION,  # Q-TX-7 em aberto
         EvidenceSource.STATE_READ_BEFORE, r002),
    Rule("R-TX-003", "OPERATOR_ALL_APPROVAL", Level.HIGH, EvidenceSource.STATIC_DECODE, r003),
    Rule("R-TX-004", "OPERATOR_APPROVAL_REMOVED", Level.INFO, EvidenceSource.STATIC_DECODE, r004),
    Rule("R-TX-005", "COUNTERPARTY_UNKNOWN", Level.CAUTION, EvidenceSource.RECOGNITION_LOOKUP,
         _needs_recognition),
    Rule("R-TX-006", "COUNTERPARTY_REVOKED", Level.HIGH, EvidenceSource.RECOGNITION_LOOKUP,
         _needs_recognition),
    Rule("R-TX-007", "RECOGNITION_UNAVAILABLE", Level.UNDETERMINED,
         EvidenceSource.RECOGNITION_LOOKUP, _needs_recognition),
    Rule("R-TX-008", "TOKEN_MOVEMENT", Level.INFO, EvidenceSource.STATIC_DECODE, r008),
    Rule("R-TX-009", "THIRD_PARTY_DELEGATED_TRANSFER", Level.CAUTION,
         EvidenceSource.STATIC_DECODE, r009),
    Rule("R-TX-010", "NATIVE_VALUE_TRANSFER", Level.INFO, EvidenceSource.STATIC_DECODE, r010),
    Rule("R-TX-011", "UNEXPECTED_NATIVE_VALUE", Level.CAUTION, EvidenceSource.STATIC_DECODE, r011),
    Rule("R-TX-012", "UNKNOWN_FUNCTION", Level.UNDETERMINED, EvidenceSource.STATIC_DECODE, r012),
    Rule("R-TX-013", "CONTRACT_PROFILE_UNKNOWN", Level.UNDETERMINED,
         EvidenceSource.STATIC_DECODE, r013),
    Rule("R-TX-014", "DECODING_FAILED", Level.UNDETERMINED, EvidenceSource.STATIC_DECODE, r014),
    Rule("R-TX-015", "CALLDATA_TRAILING_BYTES", Level.CAUTION, EvidenceSource.STATIC_DECODE, r015),
    Rule("R-TX-016", "ZERO_ADDRESS_COUNTERPARTY", Level.CAUTION, EvidenceSource.STATIC_DECODE,
         r016),
    Rule("R-TX-017", "SIMULATION_REVERTED", Level.INFO, EvidenceSource.SIMULATION_RECEIPT,
         _needs_simulation),
    Rule("R-TX-018", "UNEXPECTED_STATE_CHANGE", Level.HIGH, EvidenceSource.STATE_READ_AFTER,
         _needs_simulation),
    Rule("R-TX-019", "STATE_EVENT_MISMATCH", Level.HIGH, EvidenceSource.RECEIPT_LOG,
         _needs_simulation),
    Rule("R-TX-020", "SIMULATION_UNAVAILABLE", Level.UNDETERMINED, EvidenceSource.SIMULATOR, r020),
    Rule("R-TX-021", "NO_OPERATION", Level.INFO, EvidenceSource.STATIC_DECODE, r021),
    Rule("R-TX-022", "VALUE_TO_CONTRACT", Level.CAUTION, EvidenceSource.STATIC_DECODE, r022),
    Rule("R-TX-023", "NATIVE_TARGET_UNVERIFIED", Level.UNDETERMINED,
         EvidenceSource.STATIC_DECODE, r023),
)


def evaluate(tx: TransactionInput, call: DecodedCall,
             simulate_requested: bool) -> tuple[RiskFinding, ...]:
    ctx = Context(tx, call, simulate_requested)
    findings = []
    for rule in RULES:
        outcome, fields = rule.evaluate(ctx)
        evidence = (Evidence(rule.source, fields),) if outcome is not Outcome.NOT_EVALUATED \
            else ()
        findings.append(RiskFinding(rule.rule_id, _RULE_VERSION, outcome, rule.level,
                                    rule.reason_code, evidence))
    return tuple(findings)


_ORDER = {Level.INFO: 1, Level.CAUTION: 2, Level.HIGH: 3}


def summarize(findings: tuple[RiskFinding, ...]) -> Summary:
    """§6.2. Sem regra acionada: `NONE_TRIGGERED`, nunca "seguro"."""
    triggered = [f for f in findings if f.outcome is Outcome.TRIGGERED]
    ranked = [f.level for f in triggered if f.level in _ORDER]
    highest = max(ranked, key=_ORDER.__getitem__).value if ranked else "NONE_TRIGGERED"
    not_evaluated = tuple(f.rule_id for f in findings if f.outcome is Outcome.NOT_EVALUATED)
    undetermined = any(f.level is Level.UNDETERMINED for f in triggered) or bool(not_evaluated)
    return Summary(highest_level=highest, undetermined=undetermined, not_evaluated=not_evaluated)
