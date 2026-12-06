"""Blockchain Reader (ADR-0026): taxas, cabeçalho do bloco, consistência, limite de saída e redes
habilitadas. Só RPC simulado; nenhum teste fala com rede pública."""

import json

import pytest

from tests.unit.transaction_intelligence.fake_rpc import (
    BLOCK_HASH,
    TX_HASH,
    FakeNode,
    Router,
    default_block,
    default_receipt,
    default_tx,
)
from verity.shared.config import Settings
from verity.transaction_intelligence.application.chain_types import (
    ChainReadError,
    EndpointRole,
    ReadAvailability,
    ReadConfiguration,
    ReadFailure,
)
from verity.transaction_intelligence.domain.networks import (
    DEFAULT_ENABLED_CHAIN_IDS,
    PUBLIC_NETWORKS,
)
from verity.transaction_intelligence.infrastructure import evm_rpc
from verity.transaction_intelligence.infrastructure.evm_rpc import (
    BreakerState,
    EndpointConfigError,
    OutboundRateLimiter,
    build_chain_reader,
)

ALLOWED = frozenset({"primary.example", "secondary.example"})
HASH = bytes.fromhex(TX_HASH[2:])
KEYS = {1: "ETHEREUM", 137: "POLYGON", 8453: "BASE", 56: "BSC", 42161: "ARBITRUM"}


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000

    def __call__(self) -> int:
        return self.now


def build(nodes: dict[int, FakeNode], *, secondary: FakeNode | None = None,
          enabled: frozenset[int] = DEFAULT_ENABLED_CHAIN_IDS,
          clock: Clock | None = None) -> evm_rpc.MultiChainReader:
    hosts = {f"n{chain}.example": node for chain, node in nodes.items()}
    urls: dict[str, tuple[str | None, str | None]] = {
        KEYS[chain]: (f"https://n{chain}.example", None) for chain in nodes}
    if secondary is not None:
        (chain,) = nodes
        hosts["secondary.example"] = secondary
        urls[KEYS[chain]] = (f"https://n{chain}.example", "https://secondary.example")
    return build_chain_reader(urls, frozenset(hosts), Router(hosts), clock or Clock(),
                              enabled_chains=enabled)


# ---------------------------------------------------------------- dados normalizados por rede


@pytest.mark.parametrize("chain_id", [1, 137, 8453])
def test_each_enabled_network_returns_fees_and_block_header(chain_id: int) -> None:
    read = build({chain_id: FakeNode(chain_id)}).read_transaction(chain_id, HASH)
    assert read is not None and read.receipt is not None and read.block is not None
    tx = read.transaction
    assert (tx.gas_limit, tx.gas_price, tx.tx_type) == (100_000, 10**9, 2)
    assert (tx.max_fee_per_gas, tx.max_priority_fee_per_gas) == (2 * 10**9, 10**9)
    assert read.receipt.effective_gas_price == 10**9 and read.receipt.l1_fee is None
    block = read.block
    assert block.number == 100 and block.hash == bytes.fromhex(BLOCK_HASH[2:])
    assert block.timestamp == 0x6553F100 and block.transaction_count == 2
    assert block.gas_used == block.gas_limit == 30_000_000


def test_networks_are_isolated_a_failure_in_one_does_not_reach_another() -> None:
    eth, base = FakeNode(1), FakeNode(8453)
    eth.fail = lambda method: (503, b"")
    multi = build({1: eth, 8453: base})
    with pytest.raises(ChainReadError):
        multi.read_transaction(1, HASH)
    assert multi.read_transaction(8453, HASH) is not None
    assert "eth_getBlockByNumber" not in eth.calls


def test_base_l1_fee_and_legacy_transaction_fields() -> None:
    tx = default_tx(type="0x0")
    del tx["maxFeePerGas"], tx["maxPriorityFeePerGas"]
    node = FakeNode(8453, tx=tx, receipt=default_receipt(l1Fee="0x2386f26fc10000"))
    read = build({8453: node}).read_transaction(8453, HASH)
    assert read is not None and read.receipt is not None
    assert read.transaction.tx_type == 0 and read.transaction.max_fee_per_gas is None
    assert read.receipt.l1_fee == 10**16


def test_pending_transaction_has_no_receipt_and_no_block_read() -> None:
    node = FakeNode(tx=default_tx(blockNumber=None, blockHash=None))
    node.receipt = None  # type: ignore[assignment]
    read = build({1: node}).read_transaction(1, HASH)
    assert read is not None and read.receipt is None and read.block is None
    assert "eth_getBlockByNumber" not in node.calls


def test_reverted_transaction_keeps_the_block_header() -> None:
    node = FakeNode(receipt=default_receipt(status="0x0", logs=[]))
    read = build({1: node}).read_transaction(1, HASH)
    assert read is not None and read.receipt is not None
    assert read.receipt.succeeded is False and read.block is not None


def test_not_found_transaction_is_none() -> None:
    node = FakeNode()
    node.unknown_hash = True
    assert build({1: node}).read_transaction(1, HASH) is None


# ---------------------------------------------------------------- bloco indisponível


@pytest.mark.parametrize("failure", ["null", "503"])
def test_block_unavailable_keeps_the_transaction(failure: str) -> None:
    node = FakeNode()
    if failure == "null":
        node.block = None
    else:
        node.fail = lambda method: (503, b"") if method == "eth_getBlockByNumber" else None
    read = build({1: node}).read_transaction(1, HASH)
    assert read is not None and read.block is None and read.receipt is not None


# ---------------------------------------------------------------- respostas inconsistentes


@pytest.mark.parametrize("node", [
    FakeNode(receipt=default_receipt(blockNumber="0x65")),
    FakeNode(receipt=default_receipt(blockHash="0x" + "ee" * 32)),
    FakeNode(receipt=default_receipt(gasUsed="0x186a1")),  # acima do gas limit
    FakeNode(tx=default_tx(blockNumber=None, blockHash=None)),  # receipt sem bloco na tx
    FakeNode(tx=default_tx(gas="1000")),
    FakeNode(tx=default_tx(gasPrice="0x-1")),
    FakeNode(tx=default_tx(blockHash="0x12")),
    FakeNode(receipt=default_receipt(effectiveGasPrice=12)),
])
def test_inconsistent_transaction_or_receipt_is_invalid(node: FakeNode) -> None:
    with pytest.raises(ChainReadError) as error:
        build({1: node}).read_transaction(1, HASH)
    assert error.value.failure is ReadFailure.INVALID_RESPONSE


@pytest.mark.parametrize("block", [
    default_block(number="0x63"),
    default_block(hash="0x" + "ee" * 32),
    default_block(transactions=["0x" + "01" * 32]),  # a transação não está no bloco
    default_block(transactions=[{"hash": TX_HASH}]),  # objeto completo: pedimos só hashes
    default_block(gasUsed="0x1c9c381"),
    default_block(timestamp="0x" + "f" * 16),
    default_block(hash=None),
    "0x1234",
])
def test_inconsistent_or_malformed_block_is_invalid(block: object) -> None:
    node = FakeNode()
    node.block = block  # type: ignore[assignment]
    with pytest.raises(ChainReadError) as error:
        build({1: node}).read_transaction(1, HASH)
    assert error.value.failure is ReadFailure.INVALID_RESPONSE


def test_inconsistent_primary_falls_back_to_a_consistent_secondary() -> None:
    primary = FakeNode()
    primary.block = default_block(hash="0x" + "ee" * 32)
    read = build({1: primary}, secondary=FakeNode()).read_transaction(1, HASH)
    assert read is not None and read.role is EndpointRole.SECONDARY and read.attempts == 2


# ---------------------------------------------------------------- limite de saída


def test_outbound_limiter_refills_in_integer_steps() -> None:
    clock = Clock()
    limiter = OutboundRateLimiter(clock, burst=2, refill_ms=100)
    assert limiter.acquire() and limiter.acquire() and not limiter.acquire()
    clock.now += 99
    assert not limiter.acquire()
    clock.now += 1
    assert limiter.acquire() and not limiter.acquire()
    clock.now += 10_000
    assert limiter.acquire() and limiter.acquire() and not limiter.acquire()  # teto = burst


def test_exhausted_primary_falls_back_without_opening_its_breaker() -> None:
    primary, secondary = FakeNode(), FakeNode()
    clock = Clock()
    network = PUBLIC_NETWORKS[0]
    router = Router({"primary.example": primary, "secondary.example": secondary})
    first = evm_rpc.EndpointClient(network, evm_rpc.Endpoint("primary.example", "/",
                                                             EndpointRole.PRIMARY), router, clock)
    second = evm_rpc.EndpointClient(network, evm_rpc.Endpoint("secondary.example", "/",
                                                              EndpointRole.SECONDARY), router,
                                    clock)
    reader = evm_rpc.NetworkReader(network, [first, second], clock)
    roles = [r.role for r in (reader.read_transaction(HASH) for _ in range(10)) if r]
    assert roles[:5] == [EndpointRole.PRIMARY] * 5
    assert roles[5:] == [EndpointRole.SECONDARY] * 5
    assert len(primary.calls) == evm_rpc.OUTBOUND_BURST  # nada saiu além do limite
    assert first.breaker.state is BreakerState.CLOSED  # limite local não conta como falha


# ---------------------------------------------------------------- redes habilitadas


def test_bnb_and_arbitrum_are_disabled_by_default_even_when_configured() -> None:
    bsc, arb = FakeNode(56), FakeNode(42161)
    multi = build({56: bsc, 42161: arb})
    for chain_id in (56, 42161):
        assert multi.availability(chain_id) is ReadAvailability.DISABLED
        assert multi.configuration(chain_id) == ReadConfiguration(enabled=False, configured=True)
        with pytest.raises(ChainReadError) as error:
            multi.read_transaction(chain_id, HASH)
        assert error.value.failure is ReadFailure.NETWORK_DISABLED
        with pytest.raises(ChainReadError) as state_error:
            multi.read_contract_state(chain_id, bytes(20), (), 1000)
        assert state_error.value.failure is ReadFailure.NETWORK_DISABLED
    assert bsc.calls == [] and arb.calls == []  # nenhuma chamada sai


def test_explicitly_enabled_bnb_reads_and_default_networks_report_configuration() -> None:
    multi = build({56: FakeNode(56)}, enabled=frozenset({1, 137, 8453, 56}))
    assert multi.read_transaction(56, HASH) is not None
    assert multi.configuration(56) == ReadConfiguration(enabled=True, configured=True)
    assert multi.configuration(1) == ReadConfiguration(enabled=True, configured=False)
    assert multi.availability(42161) is ReadAvailability.DISABLED


@pytest.mark.parametrize("enabled", [frozenset({31337}), frozenset({1, 10})])
def test_enabled_chains_outside_d3_stop_the_startup(enabled: frozenset[int]) -> None:
    with pytest.raises(EndpointConfigError) as error:
        build_chain_reader({}, ALLOWED, Router({}), Clock(), enabled_chains=enabled)
    assert "EVM_RPC_ENABLED_CHAINS" in str(error.value)


@pytest.mark.parametrize(("raw", "expected"), [
    (None, {1, 137, 8453}), ("", {1, 137, 8453}), ("  ", {1, 137, 8453}),
    ("8453, 1", {1, 8453}), ("1,137,8453,56,42161", {1, 137, 8453, 56, 42161}),
])
def test_settings_parse_enabled_chains(raw: str | None, expected: set[int]) -> None:
    extra = {} if raw is None else {"evm_rpc_enabled_chains": raw}
    settings = Settings(app_env="test", **extra)  # type: ignore[arg-type]
    assert settings.evm_rpc_enabled_chain_set() == expected


@pytest.mark.parametrize("raw", ["1;137", "ethereum", "0x1", "-1", "1,,x"])
def test_settings_reject_malformed_enabled_chains_without_echo(raw: str) -> None:
    with pytest.raises(ValueError) as error:
        Settings(app_env="test", evm_rpc_enabled_chains=raw)
    assert "EVM_RPC_ENABLED_CHAINS" in str(error.value)


# ---------------------------------------------------------------- BNB Smart Chain e Arbitrum One
# Formatos reais dessas redes, reproduzidos no RPC simulado. Conferidos à mão, somente leitura,
# contra os endpoints públicos documentados em docs/operations/evm-rpc.md (2026-12-06).

ALL_PUBLIC = frozenset(network.chain_id for network in PUBLIC_NETWORKS)
ZERO_WORD = "0x" + "0" * 64


@pytest.mark.parametrize("chain_id", [1, 137, 8453, 56, 42161])
def test_every_public_network_reads_when_enabled_and_configured(chain_id: int) -> None:
    multi = build({chain_id: FakeNode(chain_id)}, enabled=ALL_PUBLIC)
    assert multi.availability(chain_id) is ReadAvailability.AVAILABLE
    read = multi.read_transaction(chain_id, HASH)
    assert read is not None and read.receipt is not None and read.block is not None
    assert read.role is EndpointRole.PRIMARY and read.attempts == 1


def test_bnb_system_transaction_with_zero_gas_price() -> None:
    # Primeira transação de cada bloco da BNB Smart Chain: legada, gasPrice 0, para o contrato
    # de sistema dos validadores, sem campos EIP-1559.
    tx = default_tx(type="0x0", gasPrice="0x0", to="0x0000000000000000000000000000000000001000",
                    input="0xf340fa01" + ZERO_WORD[2:], value="0x2386f26fc10000")
    del tx["maxFeePerGas"], tx["maxPriorityFeePerGas"]
    node = FakeNode(56, tx=tx, receipt=default_receipt(effectiveGasPrice="0x0", logs=[]))
    read = build({56: node}, enabled=ALL_PUBLIC).read_transaction(56, HASH)
    assert read is not None and read.receipt is not None
    assert (read.transaction.tx_type, read.transaction.gas_price) == (0, 0)
    assert read.transaction.max_fee_per_gas is None
    assert read.receipt.effective_gas_price == 0 and read.receipt.logs == ()


def test_arbitrum_internal_transaction_type_0x6a() -> None:
    # Primeira transação de cada bloco do Arbitrum One (ArbitrumInternalTx): tipo 0x6a, gás 0,
    # remetente 0x...a4b05. O receipt traz campos próprios da rede, que são ignorados.
    tx = default_tx(type="0x6a", gas="0x0", gasPrice="0x0", value="0x0", input="0x6bf6a42d",
                    to="0x00000000000000000000000000000000000a4b05",
                    **{"from": "0x00000000000000000000000000000000000a4b05"})
    del tx["maxFeePerGas"], tx["maxPriorityFeePerGas"]
    receipt = default_receipt(gasUsed="0x0", effectiveGasPrice="0x0", logs=[],
                              gasUsedForL1="0x0", l1BlockNumber="0x1588a6f")
    read = build({42161: FakeNode(42161, tx=tx, receipt=receipt)},
                 enabled=ALL_PUBLIC).read_transaction(42161, HASH)
    assert read is not None and read.receipt is not None
    assert read.transaction.tx_type == 0x6A and read.receipt.gas_used == 0
    assert read.receipt.l1_fee is None  # Arbitrum não informa l1Fee: a taxa vem de gasUsed


def test_arbitrum_eip1559_transaction_with_l1_gas_fields() -> None:
    receipt = default_receipt(gasUsedForL1="0x1f40", l1BlockNumber="0x1588a6f")
    read = build({42161: FakeNode(42161, receipt=receipt)},
                 enabled=ALL_PUBLIC).read_transaction(42161, HASH)
    assert read is not None and read.receipt is not None
    assert read.transaction.tx_type == 2 and len(read.receipt.logs) == 1


@pytest.mark.parametrize(("configured_as", "answers_as"), [(56, 42161), (42161, 56), (56, 1)])
def test_bnb_and_arbitrum_endpoints_answering_another_chain_are_refused(
        configured_as: int, answers_as: int) -> None:
    node = FakeNode(answers_as)
    with pytest.raises(ChainReadError) as error:
        build({configured_as: node}, enabled=ALL_PUBLIC).read_transaction(configured_as, HASH)
    assert error.value.failure is ReadFailure.CHAIN_ID_MISMATCH
    assert set(node.calls) == {"eth_chainId"}  # nada além do chain ID é lido


@pytest.mark.parametrize("chain_id", [56, 42161])
def test_bnb_and_arbitrum_fall_back_to_the_secondary(chain_id: int) -> None:
    primary, secondary = FakeNode(chain_id), FakeNode(chain_id)
    primary.fail = lambda method: (503, b"")
    read = build({chain_id: primary}, secondary=secondary,
                 enabled=ALL_PUBLIC).read_transaction(chain_id, HASH)
    assert read is not None and read.role is EndpointRole.SECONDARY and read.attempts == 2


@pytest.mark.parametrize("chain_id", [56, 42161])
def test_bnb_and_arbitrum_unavailable_never_become_a_result(chain_id: int) -> None:
    node = FakeNode(chain_id)
    node.fail = lambda method: (503, b"")
    with pytest.raises(ChainReadError) as error:
        build({chain_id: node}, enabled=ALL_PUBLIC).read_transaction(chain_id, HASH)
    assert error.value.failure is ReadFailure.UNAVAILABLE


def test_enabled_but_without_provider_is_not_configured_and_never_contacted() -> None:
    # Situação da publicação em 2026-12-06: 56 e 42161 habilitadas, sem RPC primário.
    multi = build({1: FakeNode(1)}, enabled=ALL_PUBLIC)
    for chain_id in (56, 42161):
        assert multi.availability(chain_id) is ReadAvailability.NOT_CONFIGURED
        assert multi.configuration(chain_id) == ReadConfiguration(enabled=True, configured=False)
        with pytest.raises(ChainReadError) as error:
            multi.read_transaction(chain_id, HASH)
        assert error.value.failure is ReadFailure.NOT_CONFIGURED


# ---------------------------------------------------------------- receipts históricos

PRE_BYZANTIUM = {"status": None, "root": "0x" + "11" * 32}


@pytest.mark.parametrize("chain_id", [1, 137, 8453, 56, 42161])
def test_receipt_without_status_but_with_root_is_read_as_not_reported(chain_id: int) -> None:
    node = FakeNode(chain_id, receipt=default_receipt(**PRE_BYZANTIUM))
    read = build({chain_id: node}, enabled=ALL_PUBLIC).read_transaction(chain_id, HASH)
    assert read is not None and read.receipt is not None
    assert read.receipt.succeeded is None and len(read.receipt.logs) == 1
    assert read.attempts == 1


def test_historical_receipts_never_open_the_circuit_breaker() -> None:
    node = FakeNode(receipt=default_receipt(**PRE_BYZANTIUM))
    multi = build({1: node})
    for _ in range(evm_rpc.BREAKER_THRESHOLD + 2):
        assert multi.read_transaction(1, HASH) is not None
    assert multi.availability(1) is ReadAvailability.AVAILABLE


@pytest.mark.parametrize("overrides", [
    {"status": "0x2"},                              # status fora de 0 e 1
    {"status": None},                               # sem status e sem root
    {"status": None, "root": "0x12"},               # root malformado
    {"status": None, "root": None},
])
def test_receipt_without_a_valid_status_or_root_is_invalid(overrides: dict[str, object]) -> None:
    node = FakeNode(receipt=default_receipt(**overrides))
    with pytest.raises(ChainReadError) as error:
        build({1: node}).read_transaction(1, HASH)
    assert error.value.failure is ReadFailure.INVALID_RESPONSE


def test_mined_transaction_without_receipt_keeps_block_and_skips_nothing_else() -> None:
    node = FakeNode()
    node.receipt = None  # type: ignore[assignment]
    read = build({1: node}).read_transaction(1, HASH)
    assert read is not None and read.receipt is None
    assert read.transaction.block_number == 100 and read.block is not None


def test_block_request_asks_only_for_the_header() -> None:
    sent: list[dict[str, object]] = []
    node = FakeNode()

    def spy(endpoint: evm_rpc.Endpoint, body: bytes, timeout_ms: int) -> tuple[int, bytes]:
        sent.append(json.loads(body))
        return node(endpoint, body, timeout_ms)

    build_chain_reader({"ETHEREUM": ("https://primary.example", None)}, ALLOWED, spy,
                       Clock()).read_transaction(1, HASH)
    (block_call,) = [c for c in sent if c["method"] == "eth_getBlockByNumber"]
    assert block_call["params"] == ["0x64", False]
