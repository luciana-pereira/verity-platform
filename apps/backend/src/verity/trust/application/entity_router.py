"""Roteador Unificado de Entidades (ADR-0028): caso de uso.

1. Extração pura das entidades (`domain/entities.py`).
2. Verificação **síncrona e local** de cada entidade no registro assinado: o único veredito
   (ADR-0009). Nenhuma evidência externa muda esse estado nem produz `RECOGNIZED`.
3. Só com `evidence_enabled`, coleta paralela das evidências permitidas pela D-D7, dentro do
   prazo global (7,5 s) e com timeout por fonte (2,5 s): RDAP e DNS para domínio registrável;
   RPC e Sourcify para endereço e hash EVM; feed local; base local CVM/BCB por CNPJ do titular
   ou da chave Pix.
4. Correlação determinística (`CorrelationRuleSet` v1).

Este módulo não abre rede: as fontes ficam atrás das portas de `application/ports.py`.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from verity.shared.kernel.clock import ClockPort
from verity.trust.application.ports import (
    DnsEvidencePort,
    DomainRegistrationPort,
    EvmEvidencePort,
    SourceUnavailableError,
    ThreatFeedPort,
    TrustAnchorSource,
)
from verity.trust.application.registry_state import RegistryStatus, TrustRegistryState
from verity.trust.application.regulatory import LookupRegulatory
from verity.trust.application.verification import VerifyIdentifier
from verity.trust.domain.cnpj import InvalidCnpjError, normalize_cnpj
from verity.trust.domain.correlation import (
    EntityIdentification,
    EvidenceItem,
    EvidenceOutcome,
    OfficialMatch,
    SignalItem,
    SourceKind,
    correlate_domain,
    correlate_evm,
    pix_signals,
)
from verity.trust.domain.entities import Entity, EntityType, InputKind, extract_entities
from verity.trust.domain.model import (
    HOST_TYPES,
    EntryStatus,
    KeyStatus,
    NormalizedIdentifier,
    RegistryVersion,
    VerificationResult,
)
from verity.trust.domain.pix import PixKeyType
from verity.trust.domain.policy import build_result, unable
from verity.trust.domain.ports import SignatureVerifierPort, UrlParserPort
from verity.trust.domain.reason_codes import ReasonCode, VerificationState
from verity.trust.domain.registrable import registrable_domain
from verity.trust.domain.seal import SealCredential
from verity.trust.domain.signals import host_of

GLOBAL_DEADLINE_S: Final = 7.5  # ADR-0020 (padrão)
SOURCE_TIMEOUT_S: Final = 2.5  # ADR-0020: 2 a 3 s por fonte (padrão)
# Tetos dos valores configuráveis: a resposta inteira cabe nos 10 s do cliente web.
MAX_DEADLINE_S: Final = 9.0
MAX_SOURCE_TIMEOUT_S: Final = 3.0
MAX_NETWORK_ENTITIES: Final = 5  # protege as cotas gratuitas por pedido
RDAP_TTL_S: Final = 21_600.0  # 6 h: registro muda pouco
RDAP_NEGATIVE_TTL_S: Final = 900.0
DNS_TTL_S: Final = 600.0
CACHE_MAX: Final = 2048
SEAL_CONTEXT: Final = b"VERITY-SEAL-v1\n"  # separação de domínio da assinatura do selo

_log = logging.getLogger("verity.trust.entity_router")
# Tipo de entrada das rotas existentes -> tipo do roteador.
_ROUTE_KINDS: Final = {"URL_ORIGIN": InputKind.LINK, "DOMAIN": InputKind.DOMAIN,
                       "EMAIL": InputKind.EMAIL, "WALLET": InputKind.WALLET_OR_TRANSACTION}


@dataclass(frozen=True)
class EntityResult:
    entity: Entity
    registry: VerificationResult | None  # None: o registro não tem esse tipo de canal
    identification: EntityIdentification | None  # None: evidências desligadas
    local_signals: tuple[SignalItem, ...] = ()
    official: tuple[OfficialMatch, ...] = ()  # base local por CNPJ da chave Pix


@dataclass(frozen=True)
class EntityVerification:
    kind: InputKind
    items: tuple[EntityResult, ...]
    rejected: ReasonCode | None
    notices: tuple[str, ...]
    evidence_enabled: bool
    checked_at: datetime


class _TtlCache:
    """Cache em memória por fonte e domínio registrável (sem dado pessoal na chave)."""

    def __init__(self, monotonic: Callable[[], float]) -> None:
        self._monotonic = monotonic
        self._items: dict[tuple[str, str], tuple[float, float, EvidenceItem]] = {}
        self._lock = threading.Lock()

    def get(self, key: tuple[str, str]) -> tuple[EvidenceItem, int] | None:
        with self._lock:
            item = self._items.get(key)
            if item is None:
                return None
            stored, expires, evidence = item
            if self._monotonic() >= expires:
                del self._items[key]
                return None
            return evidence, int(self._monotonic() - stored)

    def put(self, key: tuple[str, str], evidence: EvidenceItem, ttl_s: float) -> None:
        if evidence.outcome not in (EvidenceOutcome.OK, EvidenceOutcome.NOT_FOUND):
            return  # falha não é guardada: a próxima consulta tenta de novo
        with self._lock:
            if len(self._items) >= CACHE_MAX:
                self._items.pop(next(iter(self._items)))
            now = self._monotonic()
            self._items[key] = (now, now + ttl_s, evidence)


class VerifyEntities:
    def __init__(self, verify: VerifyIdentifier, state: TrustRegistryState,
                 anchors: TrustAnchorSource, verifier: SignatureVerifierPort,
                 parser: UrlParserPort, clock: ClockPort, *,
                 regulatory: LookupRegulatory | None = None,
                 rdap: DomainRegistrationPort | None = None,
                 dns: DnsEvidencePort | None = None,
                 feed: ThreatFeedPort | None = None,
                 evm: EvmEvidencePort | None = None,
                 evidence_enabled: bool = False,
                 monotonic: Callable[[], float] = time.monotonic,
                 deadline_s: float = GLOBAL_DEADLINE_S,
                 source_timeout_s: float = SOURCE_TIMEOUT_S) -> None:
        self._verify = verify
        self._state = state
        self._anchors = anchors
        self._verifier = verifier
        self._parser = parser
        self._clock = clock
        self._regulatory = regulatory
        self._rdap, self._dns, self._feed, self._evm = rdap, dns, feed, evm
        self.evidence_enabled = evidence_enabled
        self._monotonic = monotonic
        self._deadline_s = min(deadline_s, MAX_DEADLINE_S)
        self._timeout_s = min(source_timeout_s, MAX_SOURCE_TIMEOUT_S)
        self._cache = _TtlCache(monotonic)
        self._executor = ThreadPoolExecutor(max_workers=6, thread_name_prefix="evidence") \
            if evidence_enabled else None

    def close(self) -> None:
        if self._executor is not None:
            self._executor.shutdown(wait=False, cancel_futures=True)

    # ---------------------------------------------------------------- caso de uso

    def execute(self, kind: InputKind, raw: str, chain_id: int | None = None
                ) -> EntityVerification:
        started = self._monotonic()
        now = self._clock.now()
        status = self._state.current()
        prefixes = () if status.document is None else status.document.payload.code_prefixes
        extraction = extract_entities(kind, raw, self._parser, prefixes)
        registered = self._registered_registrables(status)
        items = []
        network_budget = MAX_NETWORK_ENTITIES
        for entity in extraction.entities:
            registry = self._registry(entity, now, chain_id)
            identification: EntityIdentification | None = None
            local: tuple[SignalItem, ...] = ()
            official: tuple[OfficialMatch, ...] = ()
            if entity.type is EntityType.PIX_EMV_PAYLOAD and entity.pix is not None:
                local = pix_signals(entity.pix.key_type in (PixKeyType.CPF, PixKeyType.PHONE,
                                                            PixKeyType.EMAIL),
                                    entity.pix.crc_valid)
                if entity.pix.key_cnpj is not None:
                    official = self._official(entity.pix.key_cnpj, now).official
            if self.evidence_enabled and entity.network_eligible and network_budget > 0:
                network_budget -= 1
                identification = self._identify(entity, registry, registered, chain_id,
                                                started, now)
            items.append(EntityResult(entity, registry, identification, local, official))
        _log.info("entity_verification kind=%s entities=%d evidence=%s duration_ms=%d",
                  kind.value, len(items), self.evidence_enabled,
                  int((self._monotonic() - started) * 1000))
        return EntityVerification(kind, tuple(items), extraction.rejected, extraction.notices,
                                  self.evidence_enabled, now)

    # ---------------------------------------------------------------- rota principal

    def identify_identifiers(self, requests: list[tuple[str, str, VerificationResult]],
                             chain_id: int | None = None
                             ) -> list[tuple[Entity, EntityIdentification] | None]:
        """Evidências para identificadores já verificados pelas rotas existentes
        (`/verifications` e `/verifications/message`), sem refazer o veredito.

        Cada pedido é (tipo de entrada, valor como recebido ou normalizado, veredito). Só site,
        domínio, e-mail e carteira têm entidade de rede (D-D7); os demais devolvem None.
        Um único prazo vale para todos os itens. Sem `evidence_enabled`, tudo é None."""
        if not self.evidence_enabled:
            return [None] * len(requests)
        started = self._monotonic()
        now = self._clock.now()
        registered = self._registered_registrables(self._state.current())
        results: list[tuple[Entity, EntityIdentification] | None] = []
        budget = MAX_NETWORK_ENTITIES
        for input_type, value, registry in requests:
            kind = _ROUTE_KINDS.get(input_type)
            entity = None if kind is None else next(
                (e for e in extract_entities(kind, value, self._parser).entities
                 if e.network_eligible), None)
            if entity is None or budget <= 0:
                results.append(None)
                continue
            budget -= 1
            results.append((entity, self._identify(entity, registry, registered, chain_id,
                                                   started, now)))
        return results

    # ---------------------------------------------------------------- veredito do registro

    def _registry(self, entity: Entity, now: datetime,
                  chain_id: int | None = None) -> VerificationResult | None:
        if entity.type is EntityType.SEAL_CREDENTIAL and entity.seal is not None:
            return self._seal(entity.seal, now)
        if entity.type is EntityType.SESSION_CODE:
            # Nenhuma fonte confiável de códigos de sessão existe nesta versão.
            return unable((ReasonCode.INPUT_TYPE_NOT_SUPPORTED,), now)
        if entity.registry_type is None or entity.registry_value is None:
            return None
        # Carteira: rede escolhida no pedido ou indicada no próprio texto (EIP-681).
        chain = chain_id if chain_id is not None else entity.chain_id_hint
        return self._verify.execute(entity.registry_type.value, entity.registry_value, chain)

    def _seal(self, seal: SealCredential, now: datetime) -> VerificationResult:
        try:
            anchors = self._anchors.load()
        except SourceUnavailableError:
            return unable((ReasonCode.REGISTRY_UNAVAILABLE,), now)
        key = anchors.keys.get(seal.key_id)
        if key is None:
            return unable((ReasonCode.KEY_UNKNOWN,), now)
        if key.status is KeyStatus.REVOKED:
            return unable((ReasonCode.KEY_REVOKED,), now)
        if not self._verifier(key.public_key, SEAL_CONTEXT + seal.signed_bytes, seal.signature):
            return unable((ReasonCode.SIGNATURE_INVALID,), now)
        status = self._state.current()
        if status.document is None:
            return unable(status.reasons, now)
        version = status.document.payload
        registry_version = RegistryVersion(version.trust_epoch, version.sequence)
        if seal.registry_id != anchors.registry_id or seal.registry_id != version.registry_id:
            return build_result(VerificationState.NOT_RECOGNIZED, (ReasonCode.NO_MATCH,),
                                registry_version, now)
        if now < seal.issued_at:
            return build_result(VerificationState.NOT_RECOGNIZED,
                                (ReasonCode.ENTRY_NOT_YET_VALID,), registry_version, now)
        if now >= seal.expires_at:
            return build_result(VerificationState.NOT_RECOGNIZED, (ReasonCode.ENTRY_EXPIRED,),
                                registry_version, now)
        entry = next((e for e in version.entries if e.entry_id == seal.entry_id), None)
        if entry is None:
            return build_result(VerificationState.NOT_RECOGNIZED, (ReasonCode.NO_MATCH,),
                                registry_version, now)
        # O estado é o da própria entrada no registro vigente (ativa, revogada ou vencida).
        return self._verify.check(NormalizedIdentifier(entry.channel_type, entry.normalized_value,
                                                       entry.chain_id), status, now)

    def _registered_registrables(self, status: RegistryStatus) -> frozenset[str]:
        document = status.document
        if document is None:
            return frozenset()
        found = set()
        for entry in document.payload.entries:
            if entry.channel_type in HOST_TYPES and entry.status is EntryStatus.ACTIVE:
                host = host_of(entry.channel_type, entry.normalized_value)
                parts = None if host is None else registrable_domain(host)
                if parts is not None:
                    found.add(parts.registrable)
        return frozenset(found)

    # ---------------------------------------------------------------- evidências

    def _identify(self, entity: Entity, registry: VerificationResult | None,
                  registered: frozenset[str], chain_id: int | None, started: float,
                  now: datetime) -> EntityIdentification:
        if entity.type is EntityType.REGISTRABLE_DOMAIN and entity.domain is not None:
            registrable = entity.domain.registrable
            jobs: dict[SourceKind, Callable[[], EvidenceItem]] = {}
            if self._rdap is not None and entity.domain.private_suffix:
                # Sufixo PRIVATE da PSL (ex.: github.io): o titular do registro de domínio é o
                # da plataforma, não o do endereço. Nenhuma consulta; fonte "não se aplica".
                jobs[SourceKind.RDAP] = lambda: EvidenceItem(
                    SourceKind.RDAP, "RDAP", now, 0, EvidenceOutcome.NOT_APPLICABLE)
            elif self._rdap is not None:
                rdap = self._rdap
                jobs[SourceKind.RDAP] = lambda: self._cached(
                    "RDAP", registrable, lambda: rdap.lookup(registrable, self._timeout_s),
                    RDAP_TTL_S)
            if self._dns is not None:
                dns = self._dns
                jobs[SourceKind.DNS] = lambda: self._cached(
                    "DNS", registrable, lambda: dns.inspect(registrable, self._timeout_s),
                    DNS_TTL_S)
            if self._feed is not None:
                feed = self._feed
                jobs[SourceKind.THREAT_FEED] = lambda: feed.check(registrable)
            evidence = list(self._gather(jobs, started, now))
            rdap_item = next((e for e in evidence if e.source is SourceKind.RDAP), None)
            holder = None if rdap_item is None or rdap_item.rdap is None \
                else rdap_item.rdap.holder
            if holder is not None and holder.cnpj is not None:
                evidence.append(self._official(holder.cnpj, now))
            exact = registry is not None and registry.state is VerificationState.RECOGNIZED
            return correlate_domain(entity.domain, tuple(evidence), registered, exact, now)
        chain = chain_id if chain_id is not None else entity.chain_id_hint
        if chain is None or self._evm is None or entity.evm_value is None:
            return correlate_evm((self._skipped(SourceKind.EVM_RPC, "EVM_RPC", now),))
        evm, value = self._evm, entity.evm_value
        fetch: Callable[[], tuple[EvidenceItem, ...]] = (
            (lambda: evm.address(chain, value, self._timeout_s))
            if entity.type is EntityType.EVM_ADDRESS
            else (lambda: evm.transaction(chain, value, self._timeout_s)))
        return correlate_evm(self._run_many(fetch, started, now))

    def _cached(self, source: str, registrable: str, call: Callable[[], EvidenceItem],
                ttl_s: float) -> EvidenceItem:
        key = (source, registrable)
        hit = self._cache.get(key)
        if hit is not None:
            evidence, age = hit
            return EvidenceItem(evidence.source, evidence.source_name, evidence.queried_at,
                                evidence.duration_ms, evidence.outcome, age, evidence.rdap,
                                evidence.dns, evidence.feed_listed, evidence.official,
                                evidence.evm)
        evidence = call()
        ttl = RDAP_NEGATIVE_TTL_S if evidence.outcome is EvidenceOutcome.NOT_FOUND \
            and source == "RDAP" else ttl_s
        self._cache.put(key, evidence, ttl)
        return evidence

    def _gather(self, jobs: dict[SourceKind, Callable[[], EvidenceItem]], started: float,
                now: datetime) -> list[EvidenceItem]:
        if self._executor is None:
            return []
        futures: dict[SourceKind, Future[EvidenceItem]] = {
            kind: self._executor.submit(job) for kind, job in jobs.items()}
        results = []
        for kind, future in futures.items():
            remaining = self._deadline_s - (self._monotonic() - started)
            try:
                results.append(future.result(timeout=max(remaining, 0.0)))
            except FutureTimeoutError:
                future.cancel()
                results.append(self._failed(kind, now))
            except Exception:  # adaptador nunca derruba a verificação
                results.append(self._failed(kind, now))
        return results

    def _run_many(self, call: Callable[[], tuple[EvidenceItem, ...]], started: float,
                  now: datetime) -> tuple[EvidenceItem, ...]:
        if self._executor is None:
            return ()
        future = self._executor.submit(call)
        try:
            return future.result(timeout=max(self._deadline_s - (self._monotonic() - started),
                                             0.0))
        except Exception:
            future.cancel()
            return (self._failed(SourceKind.EVM_RPC, now),)

    def _official(self, cnpj: str, now: datetime) -> EvidenceItem:
        """Base local CVM/BCB (ADR-0022). O CNPJ nunca sai da VERITY."""
        started = self._monotonic()
        if self._regulatory is None:
            return self._skipped(SourceKind.OFFICIAL_BASE, "CVM_BCB_LOCAL", now)
        try:
            lookup = self._regulatory.execute(normalize_cnpj(cnpj))
        except InvalidCnpjError:
            return EvidenceItem(SourceKind.OFFICIAL_BASE, "CVM_BCB_LOCAL", now, 0,
                                EvidenceOutcome.INVALID)
        except Exception:
            return self._failed(SourceKind.OFFICIAL_BASE, now)
        duration = int((self._monotonic() - started) * 1000)
        if not lookup.available:
            return EvidenceItem(SourceKind.OFFICIAL_BASE, "CVM_BCB_LOCAL", now, duration,
                                EvidenceOutcome.UNAVAILABLE)
        matches = tuple(OfficialMatch(m.dataset, m.legal_name, m.institution_type)
                        for m in lookup.exact)
        return EvidenceItem(SourceKind.OFFICIAL_BASE, "CVM_BCB_LOCAL", now, duration,
                            EvidenceOutcome.OK if matches else EvidenceOutcome.NOT_FOUND,
                            official=matches)

    @staticmethod
    def _failed(kind: SourceKind, now: datetime) -> EvidenceItem:
        return EvidenceItem(kind, kind.value, now, 0, EvidenceOutcome.UNAVAILABLE)

    @staticmethod
    def _skipped(kind: SourceKind, name: str, now: datetime) -> EvidenceItem:
        return EvidenceItem(kind, name, now, 0, EvidenceOutcome.DISABLED)
