"""Decodificação auxiliar por ABI do Sourcify v2, com resolução de proxy EIP-1967 (ADR-0021).

Complementar ao catálogo fechado (ADR-0016): o resultado só acrescenta nomes e tipos de
parâmetros para exibição e limitações explícitas. Nunca altera a análise determinística, as
regras de risco, o nível, os `reason_codes` nem a semântica do perfil de contrato.

Fluxo, todo somente leitura:
1. `eth_getCode` e os três slots EIP-1967 do destino, pelo adaptador RPC existente.
2. ABI do próprio contrato no Sourcify, aceita só se a rede, o endereço e o hash do bytecode
   devolvidos baterem com o que a VERITY leu na cadeia e se houver correspondência do runtime.
3. Se o seletor não estiver na ABI do contrato (ou o contrato não estiver verificado) e o slot de
   implementação EIP-1967 tiver um endereço válido com código, a ABI da implementação.
   Beacon não é resolvido (seria preciso uma chamada ao beacon): `BEACON_PROXY_NOT_RESOLVED`.
4. Decodificação canônica no domínio; divergência com o catálogo descarta a auxiliar.
Qualquer falha resulta em decodificação parcial ou inconclusiva, nunca em suposição.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Final

from verity.transaction_intelligence.application.chain_types import (
    ChainReadError,
    ContractState,
    ReadFailure,
)
from verity.transaction_intelligence.application.ports import (
    AbiSourceError,
    AbiSourceFailure,
    ChainReaderPort,
    ContractAbiSourcePort,
    SourceMatch,
    SourcifyContract,
)
from verity.transaction_intelligence.domain.external_abi import (
    EIP1967_ADMIN_SLOT,
    EIP1967_BEACON_SLOT,
    EIP1967_IMPLEMENTATION_SLOT,
    EIP1967_SLOTS,
    AbiFunction,
    AuxDecoding,
    AuxParam,
    AuxStatus,
    InvalidAbiError,
    Keccak,
    decode_with_abi,
    diverges_from_catalog,
    parse_abi,
    slot_address,
    slot_is_malformed,
)
from verity.transaction_intelligence.domain.model import DecodedCall

SOURCE_NAME: Final = "SOURCIFY"
SOURCE_TIMEOUT_MS: Final = 2500  # ADR-0020: 2 a 3 s por fonte
DEFAULT_BUDGET_MS: Final = 6000
NOT_VERIFIED_TTL_S: Final = 600  # contrato ainda não verificado: reconsultar depois de 10 min
CACHE_MAX_ENTRIES: Final = 512


def monotonic_ms() -> int:
    """Relógio monotônico em milissegundos inteiros (o contexto não usa ponto flutuante)."""
    return time.monotonic_ns() // 1_000_000


class ExternalStatus(StrEnum):
    DECODED = "DECODED_WITH_EXTERNAL_ABI"
    PARTIAL = "PARTIAL"
    INCONCLUSIVE = "INCONCLUSIVE"
    NOT_VERIFIED = "NOT_VERIFIED"
    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
    DISABLED = "DISABLED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class ExternalReason(StrEnum):
    AUXILIARY_ONLY = "EXTERNAL_ABI_AUXILIARY_ONLY"
    NOT_PROOF_OF_LEGITIMACY = "EXTERNAL_ABI_NOT_PROOF_OF_LEGITIMACY"
    PARTIAL_SOURCE_MATCH = "SOURCIFY_PARTIAL_MATCH"
    INSUFFICIENT_MATCH = "SOURCIFY_INSUFFICIENT_MATCH"
    NOT_VERIFIED = "CONTRACT_NOT_VERIFIED_ON_SOURCIFY"
    SELECTOR_NOT_IN_ABI = "SELECTOR_NOT_IN_EXTERNAL_ABI"
    AMBIGUOUS_SELECTOR = "AMBIGUOUS_SELECTOR_IN_EXTERNAL_ABI"
    UNSUPPORTED_TYPES = "EXTERNAL_ABI_UNSUPPORTED_PARAMETER_TYPES"
    CALLDATA_INCOMPATIBLE = "CALLDATA_INCOMPATIBLE_WITH_EXTERNAL_ABI"
    DIVERGES_FROM_CATALOG = "EXTERNAL_ABI_DIVERGES_FROM_CATALOG"
    INVALID_ABI = "EXTERNAL_ABI_INVALID"
    RESPONSE_INCONSISTENT = "SOURCIFY_RESPONSE_INCONSISTENT"
    BYTECODE_MISMATCH = "SOURCIFY_BYTECODE_MISMATCH"
    PROXY_EIP1967 = "PROXY_EIP1967_IMPLEMENTATION_USED"
    IMPLEMENTATION_NOT_DETERMINED = "IMPLEMENTATION_NOT_DETERMINED"
    BEACON_NOT_RESOLVED = "BEACON_PROXY_NOT_RESOLVED"
    PROXY_SLOT_MALFORMED = "PROXY_SLOT_MALFORMED"
    RPC_STATE_UNAVAILABLE = "RPC_STATE_UNAVAILABLE"
    NOT_A_CONTRACT = "DESTINATION_HAS_NO_CODE"
    NO_CALLDATA = "NO_CALLDATA"
    DEADLINE = "EXTERNAL_DECODING_DEADLINE"


@dataclass(frozen=True)
class ProxyInfo:
    standard: str  # "EIP-1967"
    implementation: bytes | None
    beacon: bytes | None
    admin: bytes | None


@dataclass(frozen=True)
class ExternalDecoding:
    status: ExternalStatus
    reasons: tuple[str, ...]
    chain_id: int
    contract: bytes
    checked_at: datetime
    source: str = SOURCE_NAME
    abi_address: bytes | None = None  # contrato cuja ABI foi usada (implementação, se proxy)
    match: SourceMatch | None = None
    runtime_match: SourceMatch | None = None
    creation_match: SourceMatch | None = None
    bytecode_hash: bytes | None = None  # keccak256 do código lido na cadeia (abi_address)
    function: AbiFunction | None = None
    params: tuple[AuxParam, ...] = ()
    proxy: ProxyInfo | None = None


# ------------------------------------------------------------------ cache

@dataclass(frozen=True)
class _Record:
    """Resultado validado de uma consulta. `functions` None: não verificado / insuficiente."""
    functions: tuple[AbiFunction, ...] | None
    reason: ExternalReason | None
    match: SourceMatch | None
    runtime_match: SourceMatch | None
    creation_match: SourceMatch | None


CacheKey = tuple[int, bytes, bytes]  # (chain_id, endereço, keccak256 do bytecode)


class AbiCache:
    """Só em memória. A chave inclui o hash do bytecode: código diferente nunca reusa ABI.
    Respostas inválidas ou inconsistentes não entram; "não verificado" tem TTL curto."""

    def __init__(self, ttl_s: int, monotonic: Callable[[], int],
                 max_entries: int = CACHE_MAX_ENTRIES) -> None:
        self._ttl_s = ttl_s
        self._monotonic = monotonic
        self._max = max_entries
        self._items: OrderedDict[CacheKey, tuple[int, _Record]] = OrderedDict()
        self._lock = threading.Lock()
        self._inflight: dict[CacheKey, threading.Lock] = {}

    def get(self, key: CacheKey) -> _Record | None:
        with self._lock:
            item = self._items.get(key)
            if item is None:
                return None
            if self._monotonic() >= item[0]:
                del self._items[key]
                return None
            self._items.move_to_end(key)
            return item[1]

    def put(self, key: CacheKey, record: _Record) -> None:
        ttl = self._ttl_s if record.functions is not None else min(self._ttl_s,
                                                                    NOT_VERIFIED_TTL_S)
        if ttl <= 0:
            return
        with self._lock:
            self._items[key] = (self._monotonic() + ttl * 1000, record)
            self._items.move_to_end(key)
            while len(self._items) > self._max:
                self._items.popitem(last=False)

    def key_lock(self, key: CacheKey) -> threading.Lock:
        """Uma consulta por vez para a mesma chave (evita pedidos simultâneos idênticos)."""
        with self._lock:
            return self._inflight.setdefault(key, threading.Lock())

    def __len__(self) -> int:
        return len(self._items)


class _Rejected(Exception):  # noqa: N818 - sinal interno: resposta não serve como evidência
    def __init__(self, reason: ExternalReason) -> None:
        super().__init__(reason.value)
        self.reason = reason


# ------------------------------------------------------------------ caso de uso

class ExternalAbiDecoder:
    def __init__(self, reader: ChainReaderPort, source: ContractAbiSourcePort | None,
                 keccak: Keccak, now: Callable[[], datetime], *, cache_ttl_s: int = 21_600,
                 monotonic: Callable[[], int] = monotonic_ms) -> None:
        self._reader = reader
        self._source = source
        self._keccak = keccak
        self._now = now
        self._monotonic = monotonic
        self.cache = AbiCache(cache_ttl_s, monotonic)

    @property
    def enabled(self) -> bool:
        return self._source is not None

    def execute(self, *, chain_id: int, to: bytes, data: bytes, call: DecodedCall,
                budget_ms: int = DEFAULT_BUDGET_MS) -> ExternalDecoding:
        checked_at = self._now()

        def result(status: ExternalStatus, *reasons: ExternalReason | AbiSourceFailure,
                   **fields: Any) -> ExternalDecoding:
            base = [ExternalReason.AUXILIARY_ONLY.value]
            if status not in {ExternalStatus.DISABLED, ExternalStatus.NOT_APPLICABLE}:
                base.append(ExternalReason.NOT_PROOF_OF_LEGITIMACY.value)
            ordered = tuple(dict.fromkeys([*base, *(r.value for r in reasons)]))
            return ExternalDecoding(status, ordered, chain_id, to, checked_at, **fields)

        if self._source is None:
            return result(ExternalStatus.DISABLED)
        if len(data) < 4:
            return result(ExternalStatus.NOT_APPLICABLE, ExternalReason.NO_CALLDATA)
        deadline = self._monotonic() + budget_ms
        try:
            state = self._reader.read_contract_state(chain_id, to, EIP1967_SLOTS,
                                                     self._left(deadline))
        except ChainReadError:
            return result(ExternalStatus.INCONCLUSIVE, ExternalReason.RPC_STATE_UNAVAILABLE)
        if not state.code:
            return result(ExternalStatus.NOT_APPLICABLE, ExternalReason.NOT_A_CONTRACT)
        code_hash = self._keccak(state.code)
        try:
            own = self._record(chain_id, to, code_hash, deadline)
        except AbiSourceError as error:
            return result(ExternalStatus.SOURCE_UNAVAILABLE, error.failure)
        except _Rejected as rejected:
            return result(ExternalStatus.INCONCLUSIVE, rejected.reason)

        if own.functions is not None:
            own_aux = decode_with_abi(data, own.functions)
            if own_aux.status is not AuxStatus.SELECTOR_NOT_IN_ABI:
                return self._finish(result, own_aux, own, call, to, code_hash, None)

        proxy, reasons = self._proxy(state)
        implementation = proxy.implementation if proxy else None
        if implementation is None:
            if own.functions is None:
                status = (ExternalStatus.NOT_VERIFIED if own.reason in {
                    ExternalReason.NOT_VERIFIED, ExternalReason.INSUFFICIENT_MATCH}
                    else ExternalStatus.INCONCLUSIVE)
                return result(status, *([own.reason] if own.reason else []), *reasons,
                              proxy=proxy, bytecode_hash=code_hash)
            return result(ExternalStatus.PARTIAL, ExternalReason.SELECTOR_NOT_IN_ABI, *reasons,
                          abi_address=to, match=own.match, runtime_match=own.runtime_match,
                          creation_match=own.creation_match, bytecode_hash=code_hash,
                          proxy=proxy)
        try:
            impl_state = self._reader.read_contract_state(chain_id, implementation, (),
                                                          self._left(deadline))
        except ChainReadError:
            return result(ExternalStatus.INCONCLUSIVE, ExternalReason.RPC_STATE_UNAVAILABLE,
                          ExternalReason.IMPLEMENTATION_NOT_DETERMINED, proxy=proxy)
        if not impl_state.code:
            return result(ExternalStatus.INCONCLUSIVE,
                          ExternalReason.IMPLEMENTATION_NOT_DETERMINED, proxy=proxy)
        impl_hash = self._keccak(impl_state.code)
        try:
            impl = self._record(chain_id, implementation, impl_hash, deadline)
        except AbiSourceError as error:
            return result(ExternalStatus.SOURCE_UNAVAILABLE, error.failure, proxy=proxy)
        except _Rejected as rejected:
            return result(ExternalStatus.INCONCLUSIVE, rejected.reason, proxy=proxy)
        if impl.functions is None:
            return result(ExternalStatus.NOT_VERIFIED,
                          *([impl.reason] if impl.reason else []), proxy=proxy,
                          abi_address=implementation, bytecode_hash=impl_hash)
        aux = decode_with_abi(data, impl.functions)
        return self._finish(result, aux, impl, call, implementation, impl_hash, proxy,
                            ExternalReason.PROXY_EIP1967)

    # -------------------------------------------------------------- auxiliares

    def _left(self, deadline: int) -> int:
        left = deadline - self._monotonic()
        if left <= 0:
            raise ChainReadError(ReadFailure.UNAVAILABLE)
        return left

    def _proxy(self, state: ContractState) -> tuple[ProxyInfo | None, list[ExternalReason]]:
        words = {slot: state.slot(slot) for slot in EIP1967_SLOTS}
        if any(slot_is_malformed(word) for word in words.values()):
            return None, [ExternalReason.PROXY_SLOT_MALFORMED,
                          ExternalReason.IMPLEMENTATION_NOT_DETERMINED]
        implementation = slot_address(words[EIP1967_IMPLEMENTATION_SLOT])
        beacon = slot_address(words[EIP1967_BEACON_SLOT])
        admin = slot_address(words[EIP1967_ADMIN_SLOT])
        if implementation is None and beacon is None and admin is None:
            return None, []  # sem indício de proxy EIP-1967 (não diz nada sobre segurança)
        proxy = ProxyInfo("EIP-1967", implementation, beacon, admin)
        if implementation is None:
            reasons = [ExternalReason.IMPLEMENTATION_NOT_DETERMINED]
            if beacon is not None:
                reasons.insert(0, ExternalReason.BEACON_NOT_RESOLVED)
            return proxy, reasons
        return proxy, []

    def _record(self, chain_id: int, address: bytes, code_hash: bytes,
                deadline: int) -> _Record:
        key: CacheKey = (chain_id, address, code_hash)
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        with self.cache.key_lock(key):
            cached = self.cache.get(key)  # outra thread pode ter acabado de consultar
            if cached is not None:
                return cached
            left = deadline - self._monotonic()
            if left <= 0:
                raise AbiSourceError(AbiSourceFailure.TIMEOUT)
            if self._source is None:  # protegido por `execute`; mantém o tipo explícito
                raise AbiSourceError(AbiSourceFailure.DISABLED)
            raw = self._source.fetch(chain_id, address, min(SOURCE_TIMEOUT_MS, left))
            record = self._validate(raw, chain_id, address, code_hash)
            self.cache.put(key, record)
            return record

    def _validate(self, raw: SourcifyContract | None, chain_id: int, address: bytes,
                  code_hash: bytes) -> _Record:
        if raw is None:
            return _Record(None, ExternalReason.NOT_VERIFIED, None, None, None)
        if raw.chain_id != str(chain_id):
            raise _Rejected(ExternalReason.RESPONSE_INCONSISTENT)
        if raw.address.lower() != "0x" + address.hex():
            raise _Rejected(ExternalReason.RESPONSE_INCONSISTENT)
        if raw.match is None and raw.runtime_match is None and raw.creation_match is None:
            return _Record(None, ExternalReason.NOT_VERIFIED, None, None, None)
        if raw.runtime_match is None:  # a calldata executa o runtime: sem ele, insuficiente
            return _Record(None, ExternalReason.INSUFFICIENT_MATCH, raw.match, None,
                           raw.creation_match)
        if raw.runtime_bytecode is None:
            raise _Rejected(ExternalReason.RESPONSE_INCONSISTENT)
        if self._keccak(raw.runtime_bytecode) != code_hash:
            raise _Rejected(ExternalReason.BYTECODE_MISMATCH)
        try:
            functions = parse_abi(raw.abi, self._keccak)
        except InvalidAbiError as error:
            raise _Rejected(ExternalReason.INVALID_ABI) from error
        return _Record(functions, None, raw.match, raw.runtime_match, raw.creation_match)

    def _finish(self, result: Callable[..., ExternalDecoding], aux: AuxDecoding, record: _Record,
                call: DecodedCall, abi_address: bytes, code_hash: bytes,
                proxy: ProxyInfo | None, *extra: ExternalReason) -> ExternalDecoding:
        fields = {"abi_address": abi_address, "match": record.match,
                  "runtime_match": record.runtime_match, "creation_match": record.creation_match,
                  "bytecode_hash": code_hash, "proxy": proxy}
        partial = ([ExternalReason.PARTIAL_SOURCE_MATCH]
                   if record.runtime_match is not SourceMatch.EXACT_MATCH else [])
        if aux.status is AuxStatus.DECODED:
            if diverges_from_catalog(aux, call):
                return result(ExternalStatus.PARTIAL, ExternalReason.DIVERGES_FROM_CATALOG,
                              *extra, *partial, **fields)
            return result(ExternalStatus.DECODED, *extra, *partial, function=aux.function,
                          params=aux.params, **fields)
        reason = {
            AuxStatus.SELECTOR_NOT_IN_ABI: ExternalReason.SELECTOR_NOT_IN_ABI,
            AuxStatus.AMBIGUOUS_SELECTOR: ExternalReason.AMBIGUOUS_SELECTOR,
            AuxStatus.UNSUPPORTED_PARAMETER_TYPES: ExternalReason.UNSUPPORTED_TYPES,
        }.get(aux.status)
        if reason is not None:
            return result(ExternalStatus.PARTIAL, reason, *extra, *partial, **fields)
        return result(ExternalStatus.INCONCLUSIVE, ExternalReason.CALLDATA_INCOMPATIBLE, *extra,
                      *partial, **fields)
