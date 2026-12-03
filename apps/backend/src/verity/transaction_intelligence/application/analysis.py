"""Caso de uso UC-TX-01: análise estática de uma transação sintética.

Não há simulador nesta versão: um pedido de simulação resulta em `SIMULATION_UNAVAILABLE`
(R-TX-020) sem tentar conexão, que é o comportamento exigido na demo pública (FR-TX-14).
"""

from verity.transaction_intelligence.domain.catalog import ABI_CATALOG_VERSION, PROFILES
from verity.transaction_intelligence.domain.decoding import decode
from verity.transaction_intelligence.domain.effects import derive
from verity.transaction_intelligence.domain.model import (
    Analysis,
    AnalysisMode,
    Limitation,
    SimulationStatus,
)
from verity.transaction_intelligence.domain.networks import network_for
from verity.transaction_intelligence.domain.ports import Keccak256Port
from verity.transaction_intelligence.domain.rules import RULESET_VERSION, evaluate, summarize
from verity.transaction_intelligence.domain.validation import validate


class AnalyzeTransaction:
    def __init__(self, keccak: Keccak256Port) -> None:
        self._keccak = keccak

    def execute(self, *, chain_id: int, sender: str, to: str, value: str, data: str,
                simulate: bool) -> Analysis:
        """Lança `TransactionRejectedError` quando a entrada falha nos passos 2 a 5 do design §4."""
        tx = validate(chain_id, sender, to, value, data, self._keccak)
        network = network_for(tx.chain_id)
        if network is None:  # validate já recusou; defesa em profundidade
            raise AssertionError("chain accepted without network")
        call = decode(tx)
        findings = evaluate(tx, call, simulate)
        limitations = [Limitation.STATIC_ONLY, Limitation.WALLET_RECOGNITION_NOT_AVAILABLE,
                       Limitation.OFF_CHAIN_SIGNATURES_NOT_ANALYZED,
                       Limitation.SIGNED_DATA_MAY_DIFFER]
        if not PROFILES:
            limitations.insert(1, Limitation.NO_CONTRACT_PROFILES)
        return Analysis(
            mode=AnalysisMode.STATIC,
            abi_catalog_version=ABI_CATALOG_VERSION,
            ruleset_version=RULESET_VERSION,
            transaction=tx,
            call=call,
            findings=findings,
            summary=summarize(findings),
            simulation=(SimulationStatus.SIMULATION_UNAVAILABLE if simulate
                        else SimulationStatus.NOT_REQUESTED),
            limitations=tuple(limitations),
            network=network,
            effects=derive(tx, call, network),
        )
