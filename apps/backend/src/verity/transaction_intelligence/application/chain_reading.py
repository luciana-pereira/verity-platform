"""Porta de leitura on-chain (ADR-0020) e caso de uso UC-TX-03: consultar uma transação publicada.

Somente leitura (ADR-0005, emenda D3): a porta não tem operação de envio, assinatura nem
simulação. A rede local 31337 nunca passa por aqui; ela pertence ao simulador isolado (ADR-0024).
"""

import re
from dataclasses import dataclass
from enum import StrEnum

from verity.transaction_intelligence.application.analysis import AnalyzeTransaction
from verity.transaction_intelligence.application.chain_types import (
    ChainRead,
    ChainReadError,
    ReadFailure,
)
from verity.transaction_intelligence.application.ports import ChainReaderPort
from verity.transaction_intelligence.domain.events import DecodedEvent, decode_events
from verity.transaction_intelligence.domain.model import (
    MAX_CALLDATA_BYTES,
    Analysis,
    RejectionReason,
    TransactionInput,
)
from verity.transaction_intelligence.domain.networks import Network, network_for
from verity.transaction_intelligence.domain.validation import TransactionRejectedError

_TX_HASH = re.compile(r"0x[0-9a-fA-F]{64}")


class LookupOutcome(StrEnum):
    FOUND = "FOUND"
    NOT_FOUND = "NOT_FOUND"
    UNAVAILABLE = "UNAVAILABLE"


class LookupLimitation(StrEnum):
    READ_ONLY_PUBLIC_NETWORK = "READ_ONLY_PUBLIC_NETWORK"
    NOT_A_SIMULATION = "NOT_A_SIMULATION"
    NO_SIGNING_OR_BROADCAST = "NO_SIGNING_OR_BROADCAST"
    STATE_MAY_HAVE_CHANGED = "STATE_MAY_HAVE_CHANGED"
    RPC_PROVIDER_IS_TRUSTED = "RPC_PROVIDER_IS_TRUSTED"
    CONTRACT_CREATION_NOT_ANALYZED = "CONTRACT_CREATION_NOT_ANALYZED"
    CALLDATA_TOO_LARGE_FOR_ANALYSIS = "CALLDATA_TOO_LARGE_FOR_ANALYSIS"
    PENDING_TRANSACTION = "PENDING_TRANSACTION"


@dataclass(frozen=True)
class Lookup:
    outcome: LookupOutcome
    network: Network
    tx_hash: bytes
    read: ChainRead | None = None
    analysis: Analysis | None = None
    events: tuple[DecodedEvent, ...] = ()
    unknown_logs: int = 0
    limitations: tuple[LookupLimitation, ...] = ()
    failure: ReadFailure | None = None


class LookupTransaction:
    def __init__(self, reader: ChainReaderPort, analyze: AnalyzeTransaction) -> None:
        self._reader = reader
        self._analyze = analyze

    def execute(self, *, chain_id: int, tx_hash: str) -> Lookup:
        """Lança `TransactionRejectedError` para rede fora da D3 ou hash malformado."""
        network = network_for(chain_id)
        if network is None or not network.public:
            raise TransactionRejectedError(RejectionReason.CHAIN_NOT_ALLOWED, "chain_id")
        if not _TX_HASH.fullmatch(tx_hash):
            raise TransactionRejectedError(RejectionReason.INPUT_INVALID, "tx_hash")
        digest = bytes.fromhex(tx_hash[2:])
        base = [LookupLimitation.READ_ONLY_PUBLIC_NETWORK, LookupLimitation.NOT_A_SIMULATION,
                LookupLimitation.NO_SIGNING_OR_BROADCAST, LookupLimitation.STATE_MAY_HAVE_CHANGED,
                LookupLimitation.RPC_PROVIDER_IS_TRUSTED]
        try:
            read = self._reader.read_transaction(chain_id, digest)
        except ChainReadError as error:
            return Lookup(LookupOutcome.UNAVAILABLE, network, digest, failure=error.failure,
                          limitations=tuple(base))
        if read is None:
            return Lookup(LookupOutcome.NOT_FOUND, network, digest, limitations=tuple(base))
        tx = read.transaction
        analysis = None
        if tx.to is None:
            base.append(LookupLimitation.CONTRACT_CREATION_NOT_ANALYZED)
        elif len(tx.data) > MAX_CALLDATA_BYTES:
            base.append(LookupLimitation.CALLDATA_TOO_LARGE_FOR_ANALYSIS)
        else:
            analysis = self._analyze.analyze_input(TransactionInput(
                chain_id=chain_id, sender=tx.sender, to=tx.to, value=tx.value, data=tx.data))
        if read.receipt is None:
            base.append(LookupLimitation.PENDING_TRANSACTION)
        events, unknown = decode_events(read.receipt.logs if read.receipt else ())
        return Lookup(LookupOutcome.FOUND, network, digest, read=read, analysis=analysis,
                      events=events, unknown_logs=unknown, limitations=tuple(base))
