"""Testes sem Anvil: configuração, allowlist de RPC, ABI e proteções HTTP."""

from __future__ import annotations

import asyncio
import ipaddress
from urllib.parse import urlsplit

import httpx
import pytest

from verity_evm_simulator import abi
from verity_evm_simulator.anvil import EXPECTED_TOKEN, INVESTOR, OPERATOR, RECIPIENT, Token
from verity_evm_simulator.config import (
    ANVIL_HOST,
    ANVIL_PORT,
    ANVIL_RPC_URL,
    ConfigError,
    Settings,
    require_loopback_rpc_url,
)
from verity_evm_simulator.http import RateLimiter, client_key
from verity_evm_simulator.rpc import (
    ALLOWED_METHODS,
    MethodNotAllowedError,
    RpcClient,
    RpcUnavailableError,
)
from verity_evm_simulator.simulation import SimulationRejectedError, TxRequest, validate


def test_rpc_endpoint_is_fixed_to_loopback() -> None:
    assert ANVIL_RPC_URL == "http://127.0.0.1:8545"
    parts = urlsplit(ANVIL_RPC_URL)
    assert (parts.hostname, parts.port) == (ANVIL_HOST, ANVIL_PORT)  # mesmo nó que o Anvil sobe
    # Nenhuma variável de ambiente muda o endpoint do nó.
    assert "rpc" not in " ".join(Settings.__dataclass_fields__).lower()


@pytest.mark.parametrize("method", [
    "anvil_setBalance", "anvil_impersonateAccount", "anvil_setStorageAt", "anvil_mine",
    "hardhat_setBalance", "debug_traceTransaction", "personal_sign", "eth_sign",
    "eth_signTransaction", "eth_sendRawTransaction", "evm_setNextBlockTimestamp",
    "anvil_reset", "anvil_dumpState", "eth_accounts",
])
def test_admin_and_signing_methods_are_blocked_before_any_network(method: str) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "0x1"})

    client = RpcClient(ANVIL_RPC_URL, transport=httpx.MockTransport(handler))
    with pytest.raises(MethodNotAllowedError):
        asyncio.run(client.call(method, []))
    assert calls == []


def test_allowlist_only_contains_reads_send_and_snapshot_control() -> None:
    assert not {m for m in ALLOWED_METHODS if m.startswith(("anvil_", "hardhat_", "debug_",
                                                               "personal_", "eth_sign"))}


def test_rpc_unavailable_is_reported_as_such() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = RpcClient(ANVIL_RPC_URL, transport=httpx.MockTransport(handler))
    with pytest.raises(RpcUnavailableError):
        asyncio.run(client.call("eth_chainId", []))


@pytest.mark.parametrize("signature", list(abi.SIGNATURES.values()))
def test_selectors_match_keccak_of_the_signature(signature: str) -> None:
    assert abi.SIGNATURES[abi.selector(signature)] == signature


def test_event_topics_match_keccak() -> None:
    assert "0x" + abi.keccak_hex(b"Transfer(address,address,uint256)") == abi.TOPIC_TRANSFER
    assert "0x" + abi.keccak_hex(b"Approval(address,address,uint256)") == abi.TOPIC_APPROVAL


def test_eip55_checksum() -> None:
    assert abi.to_checksum("0x5fbdb2315678afecb367f032d93f642f64180aa3") == \
        "0x5FbDB2315678afecb367f032d93F642f64180aa3"
    assert not abi.has_valid_checksum("0x5FBdb2315678afecb367f032d93F642f64180aa3")


def test_encode_call_uses_integers_and_rejects_overflow() -> None:
    data = abi.encode_call(abi.SEL_APPROVE, OPERATOR, abi.MAX_UINT256)
    assert data.endswith("f" * 64) and len(data) == 2 + 8 + 128
    with pytest.raises(ValueError):
        abi.encode_call(abi.SEL_APPROVE, OPERATOR, abi.MAX_UINT256 + 1)


@pytest.mark.parametrize(("origins", "ok"), [
    ("https://verity-platform-two.vercel.app", True),
    ("http://localhost:5173", True),
    ("http://example.com", False),
    ("*", False),
    ("https://a.example/path", False),
    ("https://user:pw@a.example", False),
])
def test_allowed_origins_validation(origins: str, ok: bool) -> None:
    if ok:
        assert Settings.from_env({"SIMULATOR_ALLOWED_ORIGINS": origins}).allowed_origins
    else:
        with pytest.raises(ConfigError):
            Settings.from_env({"SIMULATOR_ALLOWED_ORIGINS": origins})


def test_default_has_no_cross_origin_access() -> None:
    assert Settings.from_env({}).allowed_origins == ()


def test_rate_limiter_window() -> None:
    now = [0.0]
    limiter = RateLimiter(2, 60, clock=lambda: now[0])
    assert limiter.allow("a")[0] and limiter.allow("a")[0]
    allowed, retry = limiter.allow("a")
    assert not allowed and retry >= 1
    assert limiter.allow("b")[0]
    now[0] = 61
    assert limiter.allow("a")[0]


def test_client_key_ignores_forwarded_header_unless_proxies_are_trusted() -> None:
    scope = {"client": ("10.0.0.9", 1), "headers": [(b"x-forwarded-for", b"6.6.6.6, 1.2.3.4")]}
    assert client_key(scope, 0) == "10.0.0.9"
    assert client_key(scope, 1) == "1.2.3.4"


TOKEN = Token(address=EXPECTED_TOKEN)


@pytest.mark.parametrize(("request_", "code"), [
    (TxRequest(RECIPIENT.replace("3C44", "3C45"), EXPECTED_TOKEN, 0, "0x"),
     "SENDER_NOT_IN_DEMO_ACCOUNTS"),
    (TxRequest(INVESTOR, "0x000000000000000000000000000000000000dEaD", 0, "0x"),
     "TARGET_NOT_IN_DEMO_CATALOG"),
    (TxRequest(INVESTOR, EXPECTED_TOKEN, 0, "0x40c10f19" + "00" * 64),
     "FUNCTION_NOT_IN_DEMO_CATALOG"),
    (TxRequest(INVESTOR, EXPECTED_TOKEN, 0, "0x"), "FUNCTION_NOT_IN_DEMO_CATALOG"),
    (TxRequest(INVESTOR, EXPECTED_TOKEN, 1, abi.encode_call(abi.SEL_TRANSFER, RECIPIENT, 1)),
     "VALUE_TO_TOKEN_NOT_ALLOWED"),
    (TxRequest(INVESTOR, RECIPIENT, 0, "0x1234"), "CALLDATA_TO_ACCOUNT_NOT_ALLOWED"),
    (TxRequest(INVESTOR, RECIPIENT, 11 * 10**18, "0x"), "VALUE_OUT_OF_RANGE"),
])
def test_requests_outside_the_demo_catalog_are_rejected(request_: TxRequest, code: str) -> None:
    with pytest.raises(SimulationRejectedError) as error:
        validate(request_, TOKEN)
    assert error.value.code == code


# ------------------------------------------------- endpoint RPC e endereço de escuta (Sonar)

@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8545", "http://localhost:8545", "http://[::1]:8545", "http://127.0.0.2:1",
])
def test_rpc_url_accepts_only_the_loopback(url: str) -> None:
    assert require_loopback_rpc_url(url) == url


@pytest.mark.parametrize("url", [
    "http://example.com:8545", "http://10.0.0.5:8545", "http://192.168.0.10:8545",
    "http://0.0.0.0:8545", "https://rpc.example.com", "https://127.0.0.1:8545",
    "http://user:pw@127.0.0.1:8545", "http://127.0.0.1:8545/path", "http://127.0.0.1:8545?x=1",
    "ws://127.0.0.1:8545", "file:///etc/passwd", "",
])
def test_rpc_url_rejects_remote_insecure_or_odd_destinations(url: str) -> None:
    with pytest.raises(ConfigError):
        require_loopback_rpc_url(url)
    with pytest.raises(ConfigError):
        RpcClient(url)


def test_api_binds_to_loopback_by_default() -> None:
    assert Settings.from_env({}).bind_host == "127.0.0.1"
    assert Settings().bind_host == "127.0.0.1"


@pytest.mark.parametrize(("value", "expected"), [("127.0.0.1", "127.0.0.1"), ("::1", "::1")])
def test_api_accepts_an_explicit_loopback_bind(value: str, expected: str) -> None:
    assert Settings.from_env({"SIMULATOR_BIND_HOST": value}).bind_host == expected


def test_all_interfaces_only_inside_the_container() -> None:
    unspecified = str(ipaddress.IPv4Address(0))
    with pytest.raises(ConfigError):
        Settings.from_env({"SIMULATOR_BIND_HOST": unspecified})
    with pytest.raises(ConfigError):
        Settings.from_env({"SIMULATOR_BIND_HOST": unspecified, "SIMULATOR_IN_CONTAINER": "1"})
    inside = {"SIMULATOR_BIND_HOST": unspecified, "SIMULATOR_IN_CONTAINER": "true"}
    assert Settings.from_env(inside).bind_host == unspecified


@pytest.mark.parametrize("value", ["10.0.0.5", "192.168.1.2", "8.8.8.8", "example.com",
                                   "localhost", "0.0.0.0/0", "127.0.0.1:80"])
def test_api_rejects_other_bind_addresses(value: str) -> None:
    with pytest.raises(ConfigError):
        Settings.from_env({"SIMULATOR_BIND_HOST": value, "SIMULATOR_IN_CONTAINER": "true"})
