"""Adaptadores de leitura EVM (ADR-0020) contra RPC simulado: allowlist, chain ID, retry único,
circuit breaker, validação da resposta e ausência de segredos em log e erro."""

import json
import logging

import pytest

from tests.unit.transaction_intelligence.fake_rpc import (
    SENDER,
    TOKEN,
    TX_HASH,
    FakeNode,
    Router,
    default_receipt,
    default_tx,
)
from verity.transaction_intelligence.application.chain_types import (
    ChainReadError,
    EndpointRole,
    ReadAvailability,
    ReadFailure,
)
from verity.transaction_intelligence.domain.networks import PUBLIC_NETWORKS
from verity.transaction_intelligence.infrastructure import evm_rpc
from verity.transaction_intelligence.infrastructure.evm_rpc import (
    READ_METHODS,
    BreakerState,
    CircuitBreaker,
    Endpoint,
    EndpointConfigError,
    PinnedHttpsTransport,
    build_chain_reader,
    parse_endpoint,
)

ALLOWED = frozenset({"primary.example", "secondary.example"})
SECRET = "SEGREDO-CHAVE-DO-PROVEDOR-123"
HASH = bytes.fromhex(TX_HASH[2:])


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000

    def __call__(self) -> int:
        return self.now


def reader(router: Router, clock: Clock | None = None, *, secondary: bool = True,
           network: str = "ETHEREUM") -> evm_rpc.MultiChainReader:
    urls = {network: (f"https://primary.example/v2/{SECRET}",
                      f"https://secondary.example/rpc?key={SECRET}" if secondary else None)}
    return build_chain_reader(urls, ALLOWED, router, clock or Clock())


# ---------------------------------------------------------------- configuração


@pytest.mark.parametrize("url", [
    "http://primary.example/rpc",  # sem TLS
    "https://other.example/rpc",  # fora da allowlist
    "https://user:pw@primary.example/rpc",  # credencial de usuário
    "https://primary.example:8545/rpc",  # porta diferente de 443
    "https://primary.example/rpc#x",
    "ftp://primary.example/rpc",
    "",
])
def test_endpoint_must_be_https_443_on_an_allowed_host(url: str) -> None:
    with pytest.raises(EndpointConfigError) as error:
        parse_endpoint(url, ALLOWED, EndpointRole.PRIMARY, "EVM_RPC_ETHEREUM_PRIMARY")
    assert "EVM_RPC_ETHEREUM_PRIMARY" in str(error.value)
    assert url == "" or url.split("//")[-1] not in str(error.value)  # nunca repete o valor


def test_secondary_without_primary_is_a_configuration_error() -> None:
    with pytest.raises(EndpointConfigError):
        build_chain_reader({"BASE": (None, "https://primary.example/x")}, ALLOWED, Router({}))


def test_unconfigured_networks_are_reported_and_never_contacted() -> None:
    router = Router({})
    multi = build_chain_reader({}, ALLOWED, router)
    for chain_id in (1, 137, 8453):  # 56 e 42161: desabilitadas por padrão (ADR-0026)
        assert multi.availability(chain_id) is ReadAvailability.NOT_CONFIGURED
        with pytest.raises(ChainReadError) as error:
            multi.read_transaction(chain_id, HASH)
        assert error.value.failure is ReadFailure.NOT_CONFIGURED
    # 31337 não tem adaptador público (o simulador é isolado, ADR-0024).
    assert multi.availability(31337) is ReadAvailability.NOT_CONFIGURED
    assert router.timeouts == []


def test_only_read_methods_are_allowed() -> None:
    # eth_getStorageAt: leitura de slots de proxy EIP-1967 (ADR-0021; emenda D3, item 4).
    # eth_getBlockByNumber: cabeçalho do bloco da transação (ADR-0026).
    expected = {"eth_chainId", "eth_blockNumber", "eth_getTransactionByHash",
                "eth_getTransactionReceipt", "eth_getCode", "eth_getStorageAt",
                "eth_getBlockByNumber"}
    assert expected == READ_METHODS
    writing = {"eth_sendRawTransaction", "eth_sendTransaction", "eth_sign",
               "eth_signTransaction", "personal_sign", "eth_call", "debug_traceTransaction"}
    assert not READ_METHODS & writing


def test_a_write_method_is_refused_before_any_request() -> None:
    node = FakeNode()
    client = evm_rpc.EndpointClient(
        PUBLIC_NETWORKS[0], Endpoint("primary.example", "/", EndpointRole.PRIMARY),
        node, Clock())
    with pytest.raises(ChainReadError):
        client.call("eth_sendRawTransaction", ["0x00"], deadline=2_000_000)
    assert node.calls == []


# ---------------------------------------------------------------- leitura


def test_reads_transaction_receipt_code_and_block_from_the_primary() -> None:
    primary, secondary = FakeNode(), FakeNode()
    router = Router({"primary.example": primary, "secondary.example": secondary})
    read = reader(router).read_transaction(1, HASH)
    assert read is not None
    assert read.transaction.sender == bytes.fromhex(SENDER[2:])
    assert read.transaction.to == bytes.fromhex(TOKEN[2:])
    assert read.receipt is not None and read.receipt.succeeded and read.receipt.gas_used == 0xb4c8
    assert read.destination_code_size == 2 and read.latest_block == 0x70
    assert (read.role, read.attempts) == (EndpointRole.PRIMARY, 1)
    assert primary.calls == ["eth_chainId", "eth_getTransactionByHash",
                             "eth_getTransactionReceipt", "eth_getCode",
                             "eth_getBlockByNumber", "eth_blockNumber"]
    assert secondary.calls == []
    assert all(t <= evm_rpc.REQUEST_TIMEOUT_MS for t in router.timeouts)


def test_chain_id_is_checked_once_per_ttl() -> None:
    node, clock = FakeNode(), Clock()
    multi = reader(Router({"primary.example": node, "secondary.example": FakeNode()}), clock,
                   secondary=True)
    multi.read_transaction(1, HASH)
    multi.read_transaction(1, HASH)
    assert node.calls.count("eth_chainId") == 1
    clock.now += evm_rpc.CHAIN_ID_TTL_MS
    multi.read_transaction(1, HASH)
    assert node.calls.count("eth_chainId") == 2


def test_unknown_transaction_is_not_found() -> None:
    node = FakeNode()
    node.unknown_hash = True
    assert reader(Router({"primary.example": node}), secondary=False) \
        .read_transaction(1, HASH) is None


def test_pending_transaction_has_no_receipt() -> None:
    node = FakeNode(tx=default_tx(blockNumber=None))
    node.receipt = None  # type: ignore[assignment]
    read = reader(Router({"primary.example": node}), secondary=False).read_transaction(1, HASH)
    assert read is not None and read.receipt is None and read.transaction.block_number is None


def test_chain_id_mismatch_falls_back_to_the_secondary() -> None:
    wrong, right = FakeNode(chain_id=137), FakeNode(chain_id=1)
    read = reader(Router({"primary.example": wrong, "secondary.example": right})) \
        .read_transaction(1, HASH)
    assert read is not None and (read.role, read.attempts) == (EndpointRole.SECONDARY, 2)
    assert wrong.calls == ["eth_chainId"]  # nada é lido de um nó de outra rede


def test_chain_id_mismatch_everywhere_is_reported() -> None:
    with pytest.raises(ChainReadError) as error:
        reader(Router({"primary.example": FakeNode(chain_id=56)}), secondary=False) \
            .read_transaction(1, HASH)
    assert error.value.failure is ReadFailure.CHAIN_ID_MISMATCH


@pytest.mark.parametrize("failure", [
    (503, b"busy"), (429, b"slow down"), (500, b"oops"),
])
def test_transient_failure_gets_exactly_one_retry(failure: tuple[int, bytes]) -> None:
    primary, secondary = FakeNode(), FakeNode()
    primary.fail = lambda method: failure
    secondary.fail = lambda method: failure
    with pytest.raises(ChainReadError) as error:
        reader(Router({"primary.example": primary, "secondary.example": secondary})) \
            .read_transaction(1, HASH)
    assert error.value.failure is ReadFailure.UNAVAILABLE
    assert len(primary.calls) == 1 and len(secondary.calls) == 1  # uma tentativa e um retry


def test_without_secondary_the_single_retry_goes_to_the_primary() -> None:
    node = FakeNode()
    attempts = []

    def flaky(method: str) -> tuple[int, bytes] | None:
        attempts.append(method)
        return (503, b"") if len(attempts) == 1 else None

    node.fail = flaky
    read = reader(Router({"primary.example": node}), secondary=False).read_transaction(1, HASH)
    assert read is not None and read.attempts == 2 and read.role is EndpointRole.PRIMARY


def test_jsonrpc_error_and_connection_error_are_transient() -> None:
    def connection_error(endpoint: Endpoint, body: bytes, timeout_ms: int) -> tuple[int, bytes]:
        raise evm_rpc._Transient("ConnectionRefusedError")

    with pytest.raises(ChainReadError) as error:
        build_chain_reader({"ETHEREUM": ("https://primary.example/", None)}, ALLOWED,
                           connection_error, Clock()).read_transaction(1, HASH)
    assert error.value.failure is ReadFailure.UNAVAILABLE

    node = FakeNode()
    node.fail = lambda method: (200, json.dumps(
        {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": "x"}}).encode())
    with pytest.raises(ChainReadError):
        reader(Router({"primary.example": node}), secondary=False).read_transaction(1, HASH)


@pytest.mark.parametrize("bad", [
    lambda n: setattr(n, "tx", default_tx(hash="0x" + "cd" * 32)),  # outra transação
    lambda n: setattr(n, "receipt", default_receipt(transactionHash="0x" + "cd" * 32)),
    lambda n: setattr(n, "receipt", default_receipt(status="0x2")),
    lambda n: setattr(n, "tx", default_tx(value="12")),  # quantidade sem 0x
    lambda n: setattr(n, "tx", default_tx(**{"from": "0x1234"})),
    lambda n: setattr(n, "receipt", default_receipt(logs=[{"address": TOKEN,
                                                           "topics": ["0x12"], "data": "0x"}])),
    lambda n: setattr(n, "fail", lambda method: (200, b"not json")),
    lambda n: setattr(n, "fail", lambda method: (301, b"")),  # redirecionamento não é seguido
])
def test_responses_outside_the_contract_are_rejected(bad: object) -> None:
    node = FakeNode()
    bad(node)  # type: ignore[operator]
    with pytest.raises(ChainReadError) as error:
        reader(Router({"primary.example": node}), secondary=False).read_transaction(1, HASH)
    assert error.value.failure is ReadFailure.INVALID_RESPONSE


def test_circuit_breaker_opens_after_repeated_failures_and_half_opens_later() -> None:
    clock = Clock()
    node = FakeNode()
    node.fail = lambda method: (503, b"")
    multi = reader(Router({"primary.example": node}), clock, secondary=False)
    for _ in range(2):  # 2 consultas x 2 tentativas = 4 falhas >= limite de 3
        with pytest.raises(ChainReadError):
            multi.read_transaction(1, HASH)
    assert multi.availability(1) is ReadAvailability.TEMPORARILY_UNAVAILABLE
    calls_before = len(node.calls)
    with pytest.raises(ChainReadError) as error:
        multi.read_transaction(1, HASH)
    assert error.value.failure is ReadFailure.CIRCUIT_OPEN
    assert len(node.calls) == calls_before  # circuito aberto: nenhuma chamada
    clock.now += evm_rpc.BREAKER_COOLDOWN_MS
    node.fail = None
    assert multi.availability(1) is ReadAvailability.AVAILABLE  # meio aberto
    assert multi.read_transaction(1, HASH) is not None


def test_breaker_states() -> None:
    clock = Clock()
    breaker = CircuitBreaker(clock, threshold=2, cooldown_ms=10)
    def state() -> BreakerState:
        return breaker.state

    breaker.failure()
    assert state() is BreakerState.CLOSED
    breaker.failure()
    assert state() is BreakerState.OPEN and not breaker.allows()
    clock.now += 10
    assert state() is BreakerState.HALF_OPEN
    breaker.failure()  # falha no meio aberto reabre
    assert state() is BreakerState.OPEN
    clock.now += 10
    breaker.success()
    assert state() is BreakerState.CLOSED


def test_networks_are_independent() -> None:
    eth, base = FakeNode(chain_id=1), FakeNode(chain_id=8453)
    base.fail = lambda method: (503, b"")
    urls = {"ETHEREUM": ("https://primary.example/", None),
            "BASE": ("https://secondary.example/", None)}
    multi = build_chain_reader(urls, ALLOWED,
                               Router({"primary.example": eth, "secondary.example": base}),
                               Clock())
    for _ in range(2):
        with pytest.raises(ChainReadError):
            multi.read_transaction(8453, HASH)
    assert multi.availability(8453) is ReadAvailability.TEMPORARILY_UNAVAILABLE
    assert multi.availability(1) is ReadAvailability.AVAILABLE
    assert multi.read_transaction(1, HASH) is not None


def test_secret_url_never_reaches_logs_or_errors(caplog: pytest.LogCaptureFixture) -> None:
    node = FakeNode()
    node.fail = lambda method: (503, b"")
    with caplog.at_level(logging.DEBUG), pytest.raises(ChainReadError) as error:
        reader(Router({"primary.example": node, "secondary.example": node})) \
            .read_transaction(1, HASH)
    assert SECRET not in caplog.text and SECRET not in str(error.value)
    assert "primary.example" not in caplog.text  # só o papel do endpoint é registrado
    assert "role=PRIMARY" in caplog.text


@pytest.mark.parametrize("addresses", [
    ["127.0.0.1"], ["10.0.0.5"], ["169.254.169.254"], ["100.64.0.1"], ["::1"],
    ["8.8.8.8", "192.168.0.10"], [],
])
def test_transport_refuses_non_public_addresses(addresses: list[str]) -> None:
    transport = PinnedHttpsTransport(resolver=lambda host, port: addresses)
    with pytest.raises(evm_rpc._Invalid):
        transport.post(Endpoint("primary.example", "/", EndpointRole.PRIMARY), b"{}", 1000)
