"""Cenários fixos da demonstração. Todos usam só contas e o token sintéticos do Anvil local."""

from __future__ import annotations

from dataclasses import dataclass

from .abi import MAX_UINT256, SEL_APPROVE, SEL_TRANSFER, SEL_TRANSFER_FROM, encode_call
from .anvil import EXPECTED_DIVERGENT, EXPECTED_TOKEN, INVESTOR, OPERATOR, RECIPIENT, TOKEN_UNIT
from .config import CHAIN_ID


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    title: str
    description: str
    sender: str
    to: str
    value: int
    data: str
    # Usa a fixture divergente de teste (D-TX-5): comportamento fora do padrão de propósito.
    divergent: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "description": self.description,
            "transaction": {"chain_id": CHAIN_ID, "from": self.sender, "to": self.to,
                            "value": str(self.value), "data": self.data},
        }


SCENARIOS: tuple[Scenario, ...] = (
    Scenario("APPROVE_LIMITED", "Autorização limitada",
             "Ana autoriza o operador a movimentar até 100 VDT dela.",
             INVESTOR, EXPECTED_TOKEN, 0,
             encode_call(SEL_APPROVE, OPERATOR, 100 * TOKEN_UNIT)),
    Scenario("APPROVE_UNLIMITED", "Autorização ilimitada",
             "Ana autoriza o operador a movimentar qualquer quantidade de VDT dela, sem limite.",
             INVESTOR, EXPECTED_TOKEN, 0, encode_call(SEL_APPROVE, OPERATOR, MAX_UINT256)),
    Scenario("TOKEN_TRANSFER", "Transferência de tokens",
             "Ana envia 50 VDT para Bruno.",
             INVESTOR, EXPECTED_TOKEN, 0, encode_call(SEL_TRANSFER, RECIPIENT, 50 * TOKEN_UNIT)),
    Scenario("TRANSFER_FROM", "Uso de autorização existente",
             "O operador usa a autorização que Ana já tinha dado e move 20 VDT dela para si.",
             OPERATOR, EXPECTED_TOKEN, 0,
             encode_call(SEL_TRANSFER_FROM, INVESTOR, OPERATOR, 20 * TOKEN_UNIT)),
    Scenario("TRANSFER_FROM_REJECTED", "Uso acima da autorização (rejeitada)",
             "O operador tenta mover 500 VDT, acima dos 200 autorizados. O contrato rejeita.",
             OPERATOR, EXPECTED_TOKEN, 0,
             encode_call(SEL_TRANSFER_FROM, INVESTOR, OPERATOR, 500 * TOKEN_UNIT)),
    Scenario("NATIVE_TRANSFER", "Transferência de valor nativo",
             "Ana envia 0,1 ETH de teste (sem valor real) para Bruno.",
             INVESTOR, RECIPIENT, 10**17, "0x"),
    Scenario("APPROVE_ABOVE_BALANCE", "Autorização acima do saldo",
             "Ana autoriza o operador a movimentar até 5.000 VDT, mais do que os 1.000 VDT "
             "que tem.",
             INVESTOR, EXPECTED_TOKEN, 0, encode_call(SEL_APPROVE, OPERATOR, 5_000 * TOKEN_UNIT)),
    Scenario("DIVERGENT_APPROVE", "Contrato divergente de teste: aprovação que move saldo",
             "Ana autoriza 100 VXT no contrato sintético divergente, que também move o saldo dela "
             "sem emitir Transfer. Fixture de teste, não é um token real.",
             INVESTOR, EXPECTED_DIVERGENT, 0, encode_call(SEL_APPROVE, OPERATOR, 100 * TOKEN_UNIT),
             divergent=True),
    Scenario("DIVERGENT_TRANSFER_EVENT", "Contrato divergente de teste: evento que não bate",
             "Ana envia 50 VXT no contrato sintético divergente, que emite um evento com o dobro. "
             "Fixture de teste, não é um token real.",
             INVESTOR, EXPECTED_DIVERGENT, 0, encode_call(SEL_TRANSFER, RECIPIENT, 50 * TOKEN_UNIT),
             divergent=True),
)
