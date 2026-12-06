"""Evidências EVM para o roteador (ADR-0028), pelas portas de leitura de Transaction
Intelligence (ADR-0020, ADR-0026 e ADR-0021).

Não abre rede: usa o leitor multichain já configurado (RPC em allowlist, redes habilitadas) e,
quando ligado, o Sourcify. Só endereço e hash públicos saem da VERITY.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime

from verity.transaction_intelligence.application.chain_types import (
    ChainReadError,
    ReadFailure,
    transaction_status,
)
from verity.transaction_intelligence.application.ports import (
    AbiSourceError,
    ChainReaderPort,
    ContractAbiSourcePort,
)
from verity.trust.domain.correlation import EvidenceItem, EvidenceOutcome, EvmFacts, SourceKind


def _failure(error: ChainReadError) -> EvidenceOutcome:
    if error.failure in (ReadFailure.NOT_CONFIGURED, ReadFailure.NETWORK_DISABLED):
        return EvidenceOutcome.DISABLED
    if error.failure is ReadFailure.INVALID_RESPONSE:
        return EvidenceOutcome.INVALID
    return EvidenceOutcome.UNAVAILABLE


class EvmEvidenceAdapter:
    """Implementa `EvmEvidencePort`."""

    def __init__(self, reader: ChainReaderPort, abi: ContractAbiSourcePort | None,
                 clock: Callable[[], datetime],
                 monotonic: Callable[[], float] = time.monotonic) -> None:
        self._reader = reader
        self._abi = abi
        self._clock = clock
        self._monotonic = monotonic

    def _item(self, source: SourceKind, started: float, outcome: EvidenceOutcome,
              facts: EvmFacts | None = None) -> EvidenceItem:
        return EvidenceItem(source, source.value, self._clock(),
                            int((self._monotonic() - started) * 1000), outcome, evm=facts)

    def address(self, chain_id: int, address: str, timeout_s: float
                ) -> tuple[EvidenceItem, ...]:
        started = self._monotonic()
        raw = bytes.fromhex(address[2:])
        try:
            state = self._reader.read_contract_state(chain_id, raw, (), int(timeout_s * 1000))
        except ChainReadError as error:
            return (self._item(SourceKind.EVM_RPC, started, _failure(error)),)
        has_code = len(state.code) > 0
        items = [self._item(SourceKind.EVM_RPC, started, EvidenceOutcome.OK,
                            EvmFacts(True, has_code=has_code))]
        if has_code and self._abi is not None:
            begun = self._monotonic()
            try:
                contract = self._abi.fetch(chain_id, raw, int(timeout_s * 1000))
            except AbiSourceError:
                items.append(self._item(SourceKind.SOURCIFY, begun, EvidenceOutcome.UNAVAILABLE))
            else:
                if contract is None or contract.match is None:
                    items.append(self._item(SourceKind.SOURCIFY, begun,
                                            EvidenceOutcome.NOT_FOUND))
                else:
                    items.append(self._item(SourceKind.SOURCIFY, begun, EvidenceOutcome.OK,
                                            EvmFacts(True, source_match=contract.match.value)))
        return tuple(items)

    def transaction(self, chain_id: int, tx_hash: str, timeout_s: float
                    ) -> tuple[EvidenceItem, ...]:
        started = self._monotonic()
        try:
            read = self._reader.read_transaction(chain_id, bytes.fromhex(tx_hash[2:]))
        except ChainReadError as error:
            return (self._item(SourceKind.EVM_RPC, started, _failure(error)),)
        if read is None:
            return (self._item(SourceKind.EVM_RPC, started, EvidenceOutcome.NOT_FOUND),)
        tx = read.transaction
        # Mesmo mapeamento da consulta on-chain: nada é presumido sem receipt ou sem `status`.
        status = transaction_status(read).value
        confirmations = None if tx.block_number is None \
            else max(0, read.latest_block - tx.block_number + 1)
        return (self._item(SourceKind.EVM_RPC, started, EvidenceOutcome.OK,
                           EvmFacts(True, has_code=None if read.destination_code_size is None
                                    else read.destination_code_size > 0,
                                    tx_status=status, confirmations=confirmations)),)
