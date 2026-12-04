"""ADR-0021, adaptador do Sourcify v2 com respostas gravadas: nenhuma chamada ao serviço real."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import pytest

from verity.transaction_intelligence.application.ports import (
    AbiSourceError,
    AbiSourceFailure,
    SourceMatch,
)
from verity.transaction_intelligence.infrastructure.evm_rpc import (
    PinnedHttpsTransport,
    _Invalid,
    _Transient,
)
from verity.transaction_intelligence.infrastructure.sourcify import (
    FIELDS,
    SOURCIFY_HOST,
    USER_AGENT,
    SourcifyClient,
    parse_contract,
)

ADDRESS = bytes.fromhex("5fbdb2315678afecb367f032d93f642f64180aa3")
# Formato do OpenAPI oficial (v2.1.0): campos base sempre presentes; abi e bytecode pedidos.
RECORDED_200: dict[str, Any] = {
    "match": "exact_match", "creationMatch": "exact_match", "runtimeMatch": "exact_match",
    "chainId": "1", "address": "0x5FbDB2315678afecb367f032d93F642f64180aa3",
    "verifiedAt": "2026-11-01T10:00:00Z", "matchId": "42",
    "abi": [{"type": "function", "name": "approve", "inputs": []}],
    "runtimeBytecode": {"onchainBytecode": "0x6080604052"},
}
RECORDED_404 = {"match": None, "creationMatch": None, "runtimeMatch": None, "chainId": "1",
                "address": "0x5FbDB2315678afecb367f032d93F642f64180aa3"}


@dataclass
class FakeGet:
    status: int = 200
    body: Any = field(default_factory=lambda: RECORDED_200)
    retry_after: str | None = None
    error: Exception | None = None
    calls: list[tuple[str, str, dict[str, str], int]] = field(default_factory=list)

    def __call__(self, host: str, path: str, headers: Mapping[str, str],
                 timeout_ms: int) -> tuple[int, str | None, bytes]:
        self.calls.append((host, path, dict(headers), timeout_ms))
        if self.error is not None:
            raise self.error
        raw = self.body if isinstance(self.body, bytes) else json.dumps(self.body).encode()
        return self.status, self.retry_after, raw


class Clock:
    def __init__(self) -> None:
        self.ms = 10_000_000

    def __call__(self) -> int:
        return self.ms


def client(get: FakeGet, clock: Clock | None = None, **kwargs: Any) -> SourcifyClient:
    return SourcifyClient(transport=get, clock=clock or Clock(), **kwargs)


def failure_of(c: SourcifyClient) -> AbiSourceFailure:
    with pytest.raises(AbiSourceError) as caught:
        c.fetch(1, ADDRESS, 2500)
    return caught.value.failure


def test_the_request_uses_the_v2_endpoint_only_the_needed_fields_and_a_descriptive_agent() -> None:
    get = FakeGet()
    contract = client(get).fetch(1, ADDRESS, 2500)
    host, path, headers, timeout = get.calls[0]
    assert host == SOURCIFY_HOST == "sourcify.dev"
    assert path == f"/server/v2/contract/1/0x{ADDRESS.hex()}?fields={FIELDS}"
    assert FIELDS == "abi,runtimeBytecode.onchainBytecode" and "all" not in path
    assert headers["User-Agent"] == USER_AGENT
    assert "VERITY" in USER_AGENT and "+https://" in USER_AGENT
    assert timeout == 2500
    assert contract is not None and contract.match is SourceMatch.EXACT_MATCH
    assert contract.runtime_bytecode == bytes.fromhex("6080604052")


def test_match_is_never_converted_to_exact_match() -> None:
    body = {**RECORDED_200, "match": "match", "runtimeMatch": "match", "creationMatch": None}
    contract = client(FakeGet(body=body)).fetch(1, ADDRESS, 2500)
    assert contract is not None
    assert (contract.match, contract.runtime_match, contract.creation_match) == (
        SourceMatch.MATCH, SourceMatch.MATCH, None)


def test_not_verified_is_none() -> None:
    assert client(FakeGet(status=404, body=RECORDED_404)).fetch(1, ADDRESS, 2500) is None


def test_429_backs_off_respecting_retry_after_without_calling_again() -> None:
    clock, get = Clock(), FakeGet(status=429, retry_after="120", body=b"")
    c = client(get, clock)
    assert failure_of(c) is AbiSourceFailure.RATE_LIMITED
    clock.ms += 119_000
    assert failure_of(c) is AbiSourceFailure.RATE_LIMITED
    assert len(get.calls) == 1
    clock.ms += 2_000
    get.status, get.body = 200, RECORDED_200
    assert c.fetch(1, ADDRESS, 2500) is not None


@pytest.mark.parametrize("status", [500, 502, 503])
def test_5xx_is_unavailable_and_backs_off(status: int) -> None:
    get = FakeGet(status=status, body=b"")
    c = client(get)
    assert failure_of(c) is AbiSourceFailure.UNAVAILABLE
    assert failure_of(c) is AbiSourceFailure.RATE_LIMITED  # espera antes do próximo pedido
    assert len(get.calls) == 1


def test_timeouts_and_transport_errors_are_classified() -> None:
    assert failure_of(client(FakeGet(error=_Transient("TimeoutError")))) is \
        AbiSourceFailure.TIMEOUT
    assert failure_of(client(FakeGet(error=_Transient("ConnectionRefusedError")))) is \
        AbiSourceFailure.UNAVAILABLE
    assert failure_of(client(FakeGet(error=_Invalid("address not public")))) is \
        AbiSourceFailure.INVALID_RESPONSE


@pytest.mark.parametrize("status", [301, 302, 400, 403])
def test_redirects_and_other_statuses_are_invalid(status: int) -> None:
    assert failure_of(client(FakeGet(status=status, body=b""))) is \
        AbiSourceFailure.INVALID_RESPONSE


@pytest.mark.parametrize("body", [
    b"not json", b"[]",
    {**RECORDED_200, "chainId": 1},
    {**RECORDED_200, "chainId": "one"},
    {**RECORDED_200, "address": "0x123"},
    {**RECORDED_200, "match": "full"},
    {k: v for k, v in RECORDED_200.items() if k != "runtimeMatch"},
    {**RECORDED_200, "runtimeBytecode": {"onchainBytecode": "zz"}},
    {**RECORDED_200, "runtimeBytecode": {"onchainBytecode": "0x" + "00" * 49_153}},
    {**RECORDED_200, "runtimeBytecode": "0x60"},
])
def test_responses_outside_the_schema_are_invalid(body: Any) -> None:
    assert failure_of(client(FakeGet(body=body))) is AbiSourceFailure.INVALID_RESPONSE


def test_repeated_failures_open_the_breaker() -> None:
    get = FakeGet(error=_Invalid("x"))
    c = client(get)
    for _ in range(3):
        failure_of(c)
    assert failure_of(c) is AbiSourceFailure.CIRCUIT_OPEN
    assert len(get.calls) == 3


def test_the_call_budget_limits_requests_per_minute() -> None:
    get = FakeGet(status=404, body=RECORDED_404)
    c = client(get, calls_per_minute=2)
    c.fetch(1, ADDRESS, 2500)
    c.fetch(1, ADDRESS, 2500)
    assert failure_of(c) is AbiSourceFailure.RATE_LIMITED
    assert len(get.calls) == 2


def test_invalid_arguments_never_reach_the_network() -> None:
    get = FakeGet()
    c = client(get)
    for chain_id, address in ((0, ADDRESS), (1, ADDRESS[:19])):
        with pytest.raises(AbiSourceError):
            c.fetch(chain_id, address, 2500)
    assert get.calls == []


def test_parse_keeps_the_raw_abi_for_domain_validation() -> None:
    contract = parse_contract(json.dumps(RECORDED_200).encode())
    assert contract.abi == RECORDED_200["abi"] and contract.chain_id == "1"


# ------------------------------------------------------------------- rede (ADR-0020)

@pytest.mark.parametrize("addresses", [["127.0.0.1"], ["10.1.2.3"], ["169.254.169.254"],
                                       ["::1"], ["104.16.0.1", "192.168.0.1"], []])
def test_the_pinned_get_refuses_non_public_resolutions(addresses: list[str]) -> None:
    transport = PinnedHttpsTransport(resolver=lambda host, port: addresses)
    with pytest.raises(_Invalid):
        transport.get(SOURCIFY_HOST, "/server/v2/contract/1/0x" + "1" * 40, {}, 2500)
