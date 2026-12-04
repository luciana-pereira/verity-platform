"""ADR-0021, aplicação: validação da resposta, proxies EIP-1967, cache e falhas isoladas."""

import threading
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

import pytest

from verity.transaction_intelligence.application.chain_types import (
    ChainReadError,
    ContractState,
    EndpointRole,
    ReadFailure,
)
from verity.transaction_intelligence.application.external_abi import (
    ExternalAbiDecoder,
    ExternalReason,
    ExternalStatus,
)
from verity.transaction_intelligence.application.ports import (
    AbiSourceError,
    AbiSourceFailure,
    SourceMatch,
    SourcifyContract,
)
from verity.transaction_intelligence.domain.external_abi import (
    EIP1967_ADMIN_SLOT,
    EIP1967_BEACON_SLOT,
    EIP1967_IMPLEMENTATION_SLOT,
)
from verity.transaction_intelligence.domain.model import DecodedCall, DecodingStatus, Param
from verity.transaction_intelligence.infrastructure.keccak import keccak256

PROXY = bytes.fromhex("5fbdb2315678afecb367f032d93f642f64180aa3")
IMPL = bytes.fromhex("e7f1725e7734ce288f8367e1bb143e90bb3f0512")
BEACON = bytes.fromhex("9fe46736679d2d9a65f0992f2272de9f3c7fa6e0")
SPENDER = bytes.fromhex("70997970c51812dc3a010c7d01b50e0d17dc79c8")
CODE, IMPL_CODE = bytes.fromhex("6080604052"), bytes.fromhex("6080604053")
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
APPROVE_ABI = [{"type": "function", "name": "approve", "inputs": [
    {"name": "spender", "type": "address"}, {"name": "amount", "type": "uint256"}]}]
STAKE_ABI = [{"type": "function", "name": "stake", "inputs": [{"name": "pool", "type": "uint8"}]}]
APPROVE = bytes.fromhex("095ea7b3") + bytes(12) + SPENDER + (5).to_bytes(32, "big")
STAKE = keccak256(b"stake(uint8)")[:4] + (7).to_bytes(32, "big")
CATALOG_APPROVE = DecodedCall(status=DecodingStatus.DECODED, signature="approve(address,uint256)",
                              params=(Param("spender", "address", SPENDER),
                                      Param("amount", "uint256", 5)))
UNKNOWN = DecodedCall(status=DecodingStatus.UNKNOWN_FUNCTION)


def slot_word(address: bytes) -> bytes:
    return bytes(12) + address


@dataclass
class FakeReader:
    codes: dict[bytes, bytes] = field(default_factory=lambda: {PROXY: CODE})
    slots: dict[bytes, bytes] = field(default_factory=dict)
    fail: bool = False
    calls: list[tuple[int, bytes, tuple[bytes, ...]]] = field(default_factory=list)

    def availability(self, chain_id: int) -> Any:
        raise AssertionError

    def configuration(self, chain_id: int) -> Any:
        raise AssertionError

    def read_transaction(self, chain_id: int, tx_hash: bytes) -> Any:
        raise AssertionError

    def read_contract_state(self, chain_id: int, address: bytes, slots: tuple[bytes, ...],
                            budget_ms: int) -> ContractState:
        self.calls.append((chain_id, address, slots))
        if self.fail:
            raise ChainReadError(ReadFailure.INVALID_RESPONSE)
        values = tuple((s, self.slots.get(s, bytes(32))) for s in slots)
        return ContractState(address, self.codes.get(address, b""), values, EndpointRole.PRIMARY)


def contract(address: bytes = PROXY, code: bytes = CODE, abi: object = None, *,
             chain_id: str = "1", match: str | None = "exact_match",
             runtime: str | None = "exact_match", creation: str | None = "exact_match"
             ) -> SourcifyContract:
    def level(value: str | None) -> SourceMatch | None:
        return None if value is None else SourceMatch(value)
    return SourcifyContract(chain_id=chain_id, address="0x" + address.hex().upper(),
                            match=level(match), creation_match=level(creation),
                            runtime_match=level(runtime),
                            abi=APPROVE_ABI if abi is None else abi, runtime_bytecode=code)


@dataclass
class FakeSource:
    answers: dict[tuple[int, bytes], SourcifyContract | AbiSourceFailure | None] = \
        field(default_factory=dict)
    calls: list[tuple[int, bytes, int]] = field(default_factory=list)
    delay_s: float = 0.0

    def fetch(self, chain_id: int, address: bytes, timeout_ms: int) -> SourcifyContract | None:
        self.calls.append((chain_id, address, timeout_ms))
        if self.delay_s:
            time.sleep(self.delay_s)
        answer = self.answers.get((chain_id, address))
        if isinstance(answer, AbiSourceFailure):
            raise AbiSourceError(answer)
        return answer


class Clock:
    def __init__(self) -> None:
        self.ms = 1_000_000

    def __call__(self) -> int:
        return self.ms


def decoder(reader: FakeReader, source: FakeSource | None, clock: Clock | None = None,
            ttl: int = 600) -> ExternalAbiDecoder:
    return ExternalAbiDecoder(reader, source, keccak256, lambda: NOW, cache_ttl_s=ttl,
                              monotonic=clock or Clock())


def run(d: ExternalAbiDecoder, data: bytes = APPROVE, call: DecodedCall = CATALOG_APPROVE,
        chain_id: int = 1, to: bytes = PROXY) -> Any:
    return d.execute(chain_id=chain_id, to=to, data=data, call=call)


# ------------------------------------------------------------------- correspondência

def test_exact_match_decodes_with_the_external_abi_and_stays_auxiliary() -> None:
    source = FakeSource({(1, PROXY): contract()})
    result = run(decoder(FakeReader(), source))
    assert result.status is ExternalStatus.DECODED
    assert result.match is SourceMatch.EXACT_MATCH
    assert result.runtime_match is SourceMatch.EXACT_MATCH
    assert result.function.signature == "approve(address,uint256)"
    assert [(p.name, p.value) for p in result.params] == [("spender", SPENDER), ("amount", 5)]
    assert result.source == "SOURCIFY" and result.checked_at == NOW
    assert result.bytecode_hash == keccak256(CODE)
    assert {"EXTERNAL_ABI_AUXILIARY_ONLY", "EXTERNAL_ABI_NOT_PROOF_OF_LEGITIMACY"} <= \
        set(result.reasons)
    assert source.calls == [(1, PROXY, 2500)]


def test_a_partial_match_is_kept_as_match_and_labelled() -> None:
    source = FakeSource({(1, PROXY): contract(match="match", runtime="match", creation=None)})
    result = run(decoder(FakeReader(), source))
    assert result.status is ExternalStatus.DECODED
    assert result.match is SourceMatch.MATCH and result.runtime_match is SourceMatch.MATCH
    assert ExternalReason.PARTIAL_SOURCE_MATCH.value in result.reasons


def test_a_contract_not_found_on_sourcify_is_not_verified_not_suspicious() -> None:
    result = run(decoder(FakeReader(), FakeSource({(1, PROXY): None})))
    assert result.status is ExternalStatus.NOT_VERIFIED and result.params == ()
    assert ExternalReason.NOT_VERIFIED.value in result.reasons


def test_without_runtime_correspondence_the_match_is_insufficient() -> None:
    source = FakeSource({(1, PROXY): contract(match="match", runtime=None, creation="match")})
    result = run(decoder(FakeReader(), source))
    assert result.status is ExternalStatus.NOT_VERIFIED and result.function is None
    assert ExternalReason.INSUFFICIENT_MATCH.value in result.reasons


# ------------------------------------------------------------------- falhas da fonte

@pytest.mark.parametrize("failure", [
    AbiSourceFailure.UNAVAILABLE, AbiSourceFailure.TIMEOUT, AbiSourceFailure.RATE_LIMITED,
    AbiSourceFailure.INVALID_RESPONSE, AbiSourceFailure.CIRCUIT_OPEN,
])
def test_source_failures_are_isolated_and_never_cached(failure: AbiSourceFailure) -> None:
    source = FakeSource({(1, PROXY): failure})
    d = decoder(FakeReader(), source)
    result = run(d)
    assert result.status is ExternalStatus.SOURCE_UNAVAILABLE
    assert failure.value in result.reasons and result.params == ()
    run(d)
    assert len(source.calls) == 2 and len(d.cache) == 0


# ------------------------------------------------------------------- respostas inconsistentes

@pytest.mark.parametrize(("answer", "reason"), [
    (contract(chain_id="137"), ExternalReason.RESPONSE_INCONSISTENT),        # outra rede
    (contract(address=IMPL), ExternalReason.RESPONSE_INCONSISTENT),          # outro endereço
    (contract(code=IMPL_CODE), ExternalReason.BYTECODE_MISMATCH),            # outro bytecode
    (replace(contract(), runtime_bytecode=None), ExternalReason.RESPONSE_INCONSISTENT),
    (contract(abi="not a list"), ExternalReason.INVALID_ABI),
    (contract(abi=[{"type": "function", "name": "x y"}]), ExternalReason.INVALID_ABI),
])
def test_inconsistent_answers_are_rejected_and_not_cached(answer: SourcifyContract,
                                                          reason: ExternalReason) -> None:
    d = decoder(FakeReader(), FakeSource({(1, PROXY): answer}))
    result = run(d)
    assert result.status is ExternalStatus.INCONCLUSIVE and result.params == ()
    assert reason.value in result.reasons
    assert len(d.cache) == 0


# ------------------------------------------------------------------- decodificação

def test_an_unknown_selector_stays_unknown_and_partial() -> None:
    result = run(decoder(FakeReader(), FakeSource({(1, PROXY): contract()})),
                 data=bytes.fromhex("deadbeef") + bytes(32), call=UNKNOWN)
    assert result.status is ExternalStatus.PARTIAL and result.function is None
    assert ExternalReason.SELECTOR_NOT_IN_ABI.value in result.reasons


def test_calldata_incompatible_with_the_abi_is_inconclusive() -> None:
    result = run(decoder(FakeReader(), FakeSource({(1, PROXY): contract()})),
                 data=APPROVE + b"\0", call=UNKNOWN)
    assert result.status is ExternalStatus.INCONCLUSIVE and result.params == ()
    assert ExternalReason.CALLDATA_INCOMPATIBLE.value in result.reasons


def test_a_divergence_from_the_catalog_discards_the_external_decoding() -> None:
    catalog = replace(CATALOG_APPROVE, params=(Param("spender", "address", SPENDER),
                                               Param("amount", "uint256", 6)))
    result = run(decoder(FakeReader(), FakeSource({(1, PROXY): contract()})), call=catalog)
    assert result.status is ExternalStatus.PARTIAL and result.params == ()
    assert ExternalReason.DIVERGES_FROM_CATALOG.value in result.reasons


def test_no_calldata_or_no_code_is_not_applicable_and_never_queries() -> None:
    source = FakeSource({(1, PROXY): contract()})
    assert run(decoder(FakeReader(), source), data=b"").status is ExternalStatus.NOT_APPLICABLE
    result = run(decoder(FakeReader(codes={}), source))
    assert result.status is ExternalStatus.NOT_APPLICABLE
    assert ExternalReason.NOT_A_CONTRACT.value in result.reasons and source.calls == []


def test_disabled_never_touches_rpc_or_source() -> None:
    reader = FakeReader()
    result = run(decoder(reader, None))
    assert result.status is ExternalStatus.DISABLED and reader.calls == []


def test_an_invalid_rpc_answer_is_inconclusive_without_querying_the_source() -> None:
    source = FakeSource({(1, PROXY): contract()})
    result = run(decoder(FakeReader(fail=True), source))
    assert result.status is ExternalStatus.INCONCLUSIVE
    assert ExternalReason.RPC_STATE_UNAVAILABLE.value in result.reasons and source.calls == []


# ------------------------------------------------------------------- cache

def test_a_verified_answer_is_reused_until_the_ttl() -> None:
    clock, source = Clock(), FakeSource({(1, PROXY): contract()})
    d = decoder(FakeReader(), source, clock, ttl=600)
    run(d)
    run(d)
    assert len(source.calls) == 1
    clock.ms += 600_000
    run(d)
    assert len(source.calls) == 2


def test_a_not_verified_answer_is_cached_for_a_shorter_time() -> None:
    clock, source = Clock(), FakeSource({(1, PROXY): None})
    d = decoder(FakeReader(), source, clock, ttl=21_600)
    run(d)
    clock.ms += 599_000
    run(d)
    assert len(source.calls) == 1
    clock.ms += 2_000
    run(d)
    assert len(source.calls) == 2


def test_a_new_bytecode_invalidates_the_cached_abi() -> None:
    reader, source = FakeReader(), FakeSource({(1, PROXY): contract()})
    d = decoder(reader, source)
    assert run(d).status is ExternalStatus.DECODED
    reader.codes[PROXY] = IMPL_CODE  # código mudou no mesmo endereço
    result = run(d)
    assert len(source.calls) == 2
    assert result.status is ExternalStatus.INCONCLUSIVE  # a resposta antiga não serve
    assert ExternalReason.BYTECODE_MISMATCH.value in result.reasons


def test_networks_never_share_cache_entries() -> None:
    source = FakeSource({(1, PROXY): contract(), (137, PROXY): contract(chain_id="137")})
    d = decoder(FakeReader(), source)
    run(d, chain_id=1)
    assert run(d, chain_id=137).status is ExternalStatus.DECODED
    assert [c[0] for c in source.calls] == [1, 137]


def test_concurrent_identical_lookups_query_the_source_once() -> None:
    source = FakeSource({(1, PROXY): contract()}, delay_s=0.2)
    d = decoder(FakeReader(), source)
    results: list[Any] = []
    threads = [threading.Thread(target=lambda: results.append(run(d))) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(source.calls) == 1
    assert all(r.status is ExternalStatus.DECODED for r in results)


# ------------------------------------------------------------------- proxies EIP-1967

def test_a_valid_eip1967_implementation_is_resolved_and_identified() -> None:
    reader = FakeReader(codes={PROXY: CODE, IMPL: IMPL_CODE},
                        slots={EIP1967_IMPLEMENTATION_SLOT: slot_word(IMPL),
                               EIP1967_ADMIN_SLOT: slot_word(SPENDER)})
    source = FakeSource({(1, PROXY): contract(abi=[]),
                         (1, IMPL): contract(address=IMPL, code=IMPL_CODE, abi=STAKE_ABI)})
    result = run(decoder(reader, source), data=STAKE, call=UNKNOWN)
    assert result.status is ExternalStatus.DECODED
    assert result.contract == PROXY and result.abi_address == IMPL
    assert result.proxy.implementation == IMPL and result.proxy.admin == SPENDER
    assert result.bytecode_hash == keccak256(IMPL_CODE)
    assert ExternalReason.PROXY_EIP1967.value in result.reasons
    assert [c[1] for c in source.calls] == [PROXY, IMPL]
    assert reader.calls[0][2] == (EIP1967_IMPLEMENTATION_SLOT, EIP1967_BEACON_SLOT,
                                  EIP1967_ADMIN_SLOT)


def test_an_unverified_proxy_with_a_verified_implementation_is_still_decoded() -> None:
    reader = FakeReader(codes={PROXY: CODE, IMPL: IMPL_CODE},
                        slots={EIP1967_IMPLEMENTATION_SLOT: slot_word(IMPL)})
    source = FakeSource({(1, PROXY): None,
                         (1, IMPL): contract(address=IMPL, code=IMPL_CODE, abi=STAKE_ABI)})
    assert run(decoder(reader, source), data=STAKE, call=UNKNOWN).status is \
        ExternalStatus.DECODED


def test_empty_proxy_slots_mean_nothing_and_no_implementation_is_guessed() -> None:
    source = FakeSource({(1, PROXY): None})
    result = run(decoder(FakeReader(), source), data=STAKE, call=UNKNOWN)
    assert result.status is ExternalStatus.NOT_VERIFIED and result.proxy is None
    assert ExternalReason.IMPLEMENTATION_NOT_DETERMINED.value not in result.reasons
    assert len(source.calls) == 1


def test_a_beacon_proxy_is_not_resolved() -> None:
    reader = FakeReader(slots={EIP1967_BEACON_SLOT: slot_word(BEACON)})
    source = FakeSource({(1, PROXY): None})
    result = run(decoder(reader, source), data=STAKE, call=UNKNOWN)
    assert result.proxy.beacon == BEACON and result.proxy.implementation is None
    assert {ExternalReason.BEACON_NOT_RESOLVED.value,
            ExternalReason.IMPLEMENTATION_NOT_DETERMINED.value} <= set(result.reasons)
    assert len(source.calls) == 1  # o beacon não é consultado


def test_a_malformed_slot_or_an_implementation_without_code_is_not_determined() -> None:
    source = FakeSource({(1, PROXY): None})
    dirty = FakeReader(slots={EIP1967_IMPLEMENTATION_SLOT: b"\x01" + bytes(11) + IMPL})
    result = run(decoder(dirty, source), data=STAKE, call=UNKNOWN)
    assert {ExternalReason.PROXY_SLOT_MALFORMED.value,
            ExternalReason.IMPLEMENTATION_NOT_DETERMINED.value} <= set(result.reasons)
    empty_impl = FakeReader(slots={EIP1967_IMPLEMENTATION_SLOT: slot_word(IMPL)})
    result = run(decoder(empty_impl, source), data=STAKE, call=UNKNOWN)
    assert result.status is ExternalStatus.INCONCLUSIVE
    assert ExternalReason.IMPLEMENTATION_NOT_DETERMINED.value in result.reasons
