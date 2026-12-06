"""Caso de uso UC-TX-01: análise estática de uma transação.

A API principal não executa transações nem tem nó EVM (FR-TX-14, emendado). A execução sintética
fica no simulador isolado (ADR-0024), chamado pela `SimulationPort` quando ligada; a leitura de
redes públicas fica em `chain_reading.py` (ADR-0020).

Reconhecimento de contrapartes (design §7): com a `RecognitionPort` ligada, cada contraparte
(spender, operador ou destinatário) é consultada em Trust e o RuleSet 1.1.0 avalia R-TX-005 a
R-TX-007. Sem a porta, o comportamento é o do RuleSet 1.0.0.

Perfil técnico do contrato chamado (§2.5, ADR-0016): conferido por rede e endereço exatos e,
quando houver leitura do código, pelo hash do código. Só `PROFILE_MATCHED` aplica o perfil;
código não lido (`PROFILE_NOT_CHECKED`), divergente ou revisão vencida, nunca.

Simulação (design §8; ADR-0024, emenda D-TX-5): opcional. Com `simulate` e a `SimulationPort`
ligada, a transação da rede 31337 é executada no simulador isolado, pelo próprio backend; a
evidência alimenta R-TX-002 e R-TX-017 a R-TX-023 e o hash do código lido confere o perfil.
Sem porta, rede diferente de 31337 ou qualquer falha, a análise estática sai completa, com
R-TX-020 e o motivo. O cliente nunca fornece evidência de simulação.
"""

from collections.abc import Callable
from datetime import UTC, datetime

from verity.transaction_intelligence.application.ports import (
    RecognitionPort,
    SimulationError,
    SimulationPort,
)
from verity.transaction_intelligence.domain.catalog import (
    ABI_CATALOG_VERSION,
    ProfileStatus,
    check_profile,
)
from verity.transaction_intelligence.domain.decoding import decode
from verity.transaction_intelligence.domain.effects import derive
from verity.transaction_intelligence.domain.model import (
    ALLOWED_CHAIN_ID,
    Analysis,
    AnalysisMode,
    CounterpartyRecognition,
    DecodedCall,
    Limitation,
    Recognition,
    RecognitionStatus,
    SimulationStatus,
    TransactionInput,
)
from verity.transaction_intelligence.domain.networks import network_for
from verity.transaction_intelligence.domain.ports import Keccak256Port
from verity.transaction_intelligence.domain.rules import (
    counterparties,
    evaluate,
    ruleset_version,
    summarize,
)
from verity.transaction_intelligence.domain.simulation import SimulationEvidence, SimulationFailure
from verity.transaction_intelligence.domain.validation import validate


class AnalyzeTransaction:
    def __init__(self, keccak: Keccak256Port,
                 recognition: RecognitionPort | None = None,
                 clock: Callable[[], datetime] | None = None,
                 simulator: SimulationPort | None = None) -> None:
        self._keccak = keccak
        self._recognition = recognition
        self._simulator = simulator
        # Relógio injetado pela composição; o padrão (UTC do sistema) só serve a testes.
        self._clock = clock or (lambda: datetime.now(UTC))

    @property
    def ruleset_version(self) -> str:
        return ruleset_version(self._recognition is not None, self._simulator is not None)

    def _simulate(self, tx: TransactionInput
                  ) -> tuple[SimulationEvidence | None, SimulationFailure | None]:
        if self._simulator is None:
            return None, SimulationFailure.SIMULATOR_NOT_CONFIGURED
        if tx.chain_id != ALLOWED_CHAIN_ID:  # só a rede local sintética (ADR-0005)
            return None, SimulationFailure.SIMULATION_NOT_SUPPORTED
        try:
            return self._simulator.simulate(tx), None
        except SimulationError as error:
            return None, error.failure
        except Exception:  # defesa: o adaptador já converte as falhas previstas
            return None, SimulationFailure.SIMULATOR_UNAVAILABLE

    def execute(self, *, chain_id: int, sender: str, to: str, value: str, data: str,
                simulate: bool) -> Analysis:
        """Lança `TransactionRejectedError` quando a entrada falha nos passos 2 a 5 do design §4."""
        tx = validate(chain_id, sender, to, value, data, self._keccak)
        return self.analyze_input(tx, simulate=simulate)

    def _recognize(self, tx: TransactionInput,
                   call: DecodedCall) -> tuple[CounterpartyRecognition, ...] | None:
        if self._recognition is None:
            return None
        seen: dict[bytes, Recognition] = {}
        found = []
        for role, address in counterparties(tx, call):
            if address not in seen:
                try:
                    seen[address] = self._recognition.recognize(tx.chain_id, address)
                except Exception:  # defesa: a ACL já converte falhas; nunca vira KNOWN
                    seen[address] = Recognition(RecognitionStatus.UNAVAILABLE)
            found.append(CounterpartyRecognition(role, address, seen[address]))
        return tuple(found)

    def analyze_input(self, tx: TransactionInput, *, simulate: bool = False,
                      runtime_code_hash: bytes | None = None) -> Analysis:
        """Análise de uma transação já validada (entrada do usuário ou lida da rede).

        `runtime_code_hash`: Keccak-256 do código lido em `to`, quando houver leitura; a análise
        estática não lê a rede e passa None (o perfil fica `PROFILE_NOT_CHECKED`)."""
        network = network_for(tx.chain_id)
        if network is None:  # validate e a consulta já recusaram; defesa em profundidade
            raise AssertionError("chain accepted without network")
        evidence, failure = self._simulate(tx) if simulate else (None, None)
        if runtime_code_hash is None and evidence is not None:
            runtime_code_hash = evidence.target_code_hash  # código lido no Anvil do simulador
        profile_check = check_profile(tx.chain_id, tx.to, self._clock(), runtime_code_hash)
        profile = profile_check.applied
        call = decode(tx, profile)
        recognitions = self._recognize(tx, call)
        findings = evaluate(tx, call, simulate, recognitions, profile,
                            simulation_enabled=self._simulator is not None, simulation=evidence,
                            simulation_failure=failure)
        mode = Limitation.STATIC_ONLY if evidence is None \
            else Limitation.SIMULATED_LOCAL_STATE_ONLY
        limitations = [mode, Limitation.OFF_CHAIN_SIGNATURES_NOT_ANALYZED,
                       Limitation.SIGNED_DATA_MAY_DIFFER]
        # Só quando a consulta não existe ou não respondeu para alguma contraparte.
        if recognitions is None or any(
                c.recognition.status is RecognitionStatus.UNAVAILABLE for c in recognitions):
            limitations.insert(1, Limitation.WALLET_RECOGNITION_NOT_AVAILABLE)
        if profile_check.status is ProfileStatus.PROFILE_NOT_CHECKED:
            limitations.insert(1, Limitation.PROFILE_CODE_NOT_CHECKED)
        if profile is None:
            limitations.insert(1, Limitation.NO_CONTRACT_PROFILES)
        if evidence is not None:
            status = SimulationStatus.COMPLETED
        else:
            status = SimulationStatus.SIMULATION_UNAVAILABLE if simulate \
                else SimulationStatus.NOT_REQUESTED
        return Analysis(
            mode=AnalysisMode.STATIC if evidence is None else AnalysisMode.SIMULATED,
            abi_catalog_version=ABI_CATALOG_VERSION,
            ruleset_version=ruleset_version(recognitions is not None,
                                            self._simulator is not None),
            transaction=tx,
            call=call,
            findings=findings,
            summary=summarize(findings),
            simulation=status,
            limitations=tuple(limitations),
            network=network,
            effects=derive(tx, call, network, profile),
            counterparties=recognitions,
            profile_check=profile_check,
            simulation_evidence=evidence,
            simulation_failure=failure,
        )
