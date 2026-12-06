"""UC-TX-03: consulta somente leitura de uma transação publicada (ADR-0020, emenda D3)."""

import pytest

from tests.unit.transaction_intelligence.fake_rpc import (
    SENDER,
    SPENDER,
    TOKEN,
    TX_HASH,
    FakeNode,
    Router,
    default_receipt,
    default_tx,
)
from verity.transaction_intelligence.application.analysis import AnalyzeTransaction
from verity.transaction_intelligence.application.chain_reading import (
    LookupLimitation,
    LookupOutcome,
    LookupTransaction,
)
from verity.transaction_intelligence.application.chain_types import ReadFailure
from verity.transaction_intelligence.domain.events import (
    TOPIC_APPROVAL,
    TOPIC_APPROVAL_FOR_ALL,
    TOPIC_TRANSFER,
    EventKind,
    RawLog,
    decode_events,
)
from verity.transaction_intelligence.domain.model import RejectionReason
from verity.transaction_intelligence.domain.validation import TransactionRejectedError
from verity.transaction_intelligence.infrastructure.evm_rpc import build_chain_reader
from verity.transaction_intelligence.infrastructure.keccak import keccak256

ALLOWED = frozenset({"rpc.example"})


def lookup(node: FakeNode | None = None, *, configured: bool = True,
           chain_id: int = 1, tx_hash: str = TX_HASH) -> object:
    urls = {"ETHEREUM": ("https://rpc.example/", None)} if configured else {}
    reader = build_chain_reader(urls, ALLOWED, Router({"rpc.example": node or FakeNode()}),
                                lambda: 0)
    return LookupTransaction(reader, AnalyzeTransaction(keccak256)).execute(
        chain_id=chain_id, tx_hash=tx_hash)


@pytest.mark.parametrize("chain_id", [31337, 11155111, 10, 0])
def test_only_d3_public_networks_can_be_read(chain_id: int) -> None:
    # 31337 é o simulador isolado: nunca passa pelos adaptadores públicos.
    with pytest.raises(TransactionRejectedError) as error:
        lookup(chain_id=chain_id)
    assert (error.value.reason, error.value.field) == (RejectionReason.CHAIN_NOT_ALLOWED,
                                                       "chain_id")


@pytest.mark.parametrize("tx_hash", ["", "0x12", "ab" * 32, "0x" + "g" * 64, "0x" + "a" * 66])
def test_malformed_hash_is_rejected_before_any_read(tx_hash: str) -> None:
    node = FakeNode()
    with pytest.raises(TransactionRejectedError) as error:
        lookup(node, tx_hash=tx_hash)
    assert error.value.field == "tx_hash" and node.calls == []


def test_found_transaction_is_decoded_and_analyzed_from_the_chain_data() -> None:
    result = lookup()
    assert result.outcome is LookupOutcome.FOUND  # type: ignore[attr-defined]
    analysis = result.analysis  # type: ignore[attr-defined]
    assert analysis is not None and analysis.call.signature == "approve(address,uint256)"
    assert analysis.network.chain_id == 1
    assert analysis.transaction.sender == bytes.fromhex(SENDER[2:])
    reasons = {f.reason_code for f in analysis.findings if f.outcome.value == "TRIGGERED"}
    assert analysis.summary.highest_level in {"HIGH", "CAUTION", "INFO", "NONE_TRIGGERED"}
    assert reasons is not None
    events = result.events  # type: ignore[attr-defined]
    assert [e.kind for e in events] == [EventKind.APPROVAL]
    assert events[0].amount == 2**256 - 1
    limitations = set(result.limitations)  # type: ignore[attr-defined]
    assert {LookupLimitation.READ_ONLY_PUBLIC_NETWORK, LookupLimitation.NOT_A_SIMULATION,
            LookupLimitation.NO_SIGNING_OR_BROADCAST,
            LookupLimitation.RPC_PROVIDER_IS_TRUSTED} <= limitations


def test_not_found_unavailable_and_not_configured() -> None:
    node = FakeNode()
    node.unknown_hash = True
    assert lookup(node).outcome is LookupOutcome.NOT_FOUND  # type: ignore[attr-defined]
    down = FakeNode()
    down.fail = lambda method: (503, b"")
    result = lookup(down)
    assert result.outcome is LookupOutcome.UNAVAILABLE  # type: ignore[attr-defined]
    assert result.failure is ReadFailure.UNAVAILABLE  # type: ignore[attr-defined]
    assert result.analysis is None  # type: ignore[attr-defined]
    missing = lookup(configured=False)
    assert missing.failure is ReadFailure.NOT_CONFIGURED  # type: ignore[attr-defined]


def test_contract_creation_and_pending_are_declared_not_guessed() -> None:
    creation = lookup(FakeNode(tx=default_tx(to=None, input="0x6080")))
    assert creation.analysis is None  # type: ignore[attr-defined]
    assert LookupLimitation.CONTRACT_CREATION_NOT_ANALYZED in creation.limitations  # type: ignore[attr-defined]
    pending_node = FakeNode(tx=default_tx(blockNumber=None))
    pending_node.receipt = None  # type: ignore[assignment]
    pending = lookup(pending_node)
    assert LookupLimitation.PENDING_TRANSACTION in pending.limitations  # type: ignore[attr-defined]


def test_huge_calldata_is_not_analyzed() -> None:
    result = lookup(FakeNode(tx=default_tx(input="0x" + "00" * 5000)))
    assert result.analysis is None  # type: ignore[attr-defined]
    assert LookupLimitation.CALLDATA_TOO_LARGE_FOR_ANALYSIS in result.limitations  # type: ignore[attr-defined]


def test_reverted_receipt_is_kept() -> None:
    result = lookup(FakeNode(receipt=default_receipt(status="0x0", logs=[])))
    assert result.read.receipt.succeeded is False  # type: ignore[attr-defined]


# ---------------------------------------------------------------- transações antigas e parciais

PRE_BYZANTIUM_ROOT = "0x" + "11" * 32


def test_historical_receipt_without_status_is_found_with_status_not_reported() -> None:
    # Formato real de receipts anteriores à atualização Byzantium (Ethereum, 2017): `root`, sem
    # `status`. Conferido à mão, somente leitura, num provedor público com histórico completo.
    node = FakeNode(receipt=default_receipt(status=None, root=PRE_BYZANTIUM_ROOT))
    result = lookup(node)
    assert result.outcome is LookupOutcome.FOUND  # type: ignore[attr-defined]
    assert result.read.receipt.succeeded is None  # type: ignore[attr-defined]
    limitations = result.limitations  # type: ignore[attr-defined]
    assert LookupLimitation.EXECUTION_STATUS_NOT_REPORTED in limitations
    assert LookupLimitation.PENDING_TRANSACTION not in limitations
    assert [e.kind for e in result.events] == [EventKind.APPROVAL]  # type: ignore[attr-defined]
    assert result.analysis is not None  # type: ignore[attr-defined]


def test_mined_transaction_without_receipt_is_not_called_pending() -> None:
    node = FakeNode()
    node.receipt = None  # type: ignore[assignment]
    result = lookup(node)
    limitations = result.limitations  # type: ignore[attr-defined]
    assert result.outcome is LookupOutcome.FOUND  # type: ignore[attr-defined]
    assert LookupLimitation.RECEIPT_UNAVAILABLE in limitations
    assert LookupLimitation.PENDING_TRANSACTION not in limitations
    assert result.events == ()  # type: ignore[attr-defined]


def test_not_found_declares_that_the_provider_history_may_be_incomplete() -> None:
    node = FakeNode()
    node.unknown_hash = True
    result = lookup(node)
    assert result.outcome is LookupOutcome.NOT_FOUND  # type: ignore[attr-defined]
    assert LookupLimitation.PROVIDER_HISTORY_MAY_BE_INCOMPLETE in result.limitations  # type: ignore[attr-defined]
    assert result.failure is None  # type: ignore[attr-defined]


# ---------------------------------------------------------------- eventos


def test_event_topics_are_the_keccak_of_their_signatures() -> None:
    assert keccak256(b"Transfer(address,address,uint256)") == TOPIC_TRANSFER
    assert keccak256(b"Approval(address,address,uint256)") == TOPIC_APPROVAL
    assert keccak256(b"ApprovalForAll(address,address,bool)") == TOPIC_APPROVAL_FOR_ALL


def _w(address: str) -> bytes:
    return bytes(12) + bytes.fromhex(address[2:])


def test_erc20_erc721_and_operator_events() -> None:
    token = bytes.fromhex(TOKEN[2:])
    logs = (
        RawLog(token, (TOPIC_TRANSFER, _w(SENDER), _w(SPENDER)), (5).to_bytes(32, "big")),
        RawLog(token, (TOPIC_TRANSFER, _w(SENDER), _w(SPENDER), (42).to_bytes(32, "big")), b""),
        RawLog(token, (TOPIC_APPROVAL_FOR_ALL, _w(SENDER), _w(SPENDER)),
               (1).to_bytes(32, "big")),
        RawLog(token, (b"\x01" * 32,), b""),  # desconhecido
        RawLog(token, (TOPIC_TRANSFER, b"\xff" * 32, _w(SPENDER)), (1).to_bytes(32, "big")),
    )
    events, unknown = decode_events(logs)
    assert [(e.kind, e.amount, e.token_id, e.approved) for e in events] == [
        (EventKind.TRANSFER, 5, None, None), (EventKind.TRANSFER, None, 42, None),
        (EventKind.APPROVAL_FOR_ALL, None, None, True)]
    assert unknown == 2
