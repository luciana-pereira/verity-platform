"""Evidências e `CorrelationRuleSet` v1 (ADR-0028 e ADR-0031).

Correlação determinística e versionada das evidências de uma entidade. Produz identificação
técnica, corroboração institucional, sinais e completude. Nunca produz estado do ADR-0009: o
único veredito continua sendo o do registro assinado. Nenhuma regra conclui legitimidade,
segurança ou fraude; ausência de evidência é "não informado", nunca confirmação.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final

from verity.trust.domain.phishing_brands import BRANDS, Brand
from verity.trust.domain.registrable import RegistrableParts

RULESET_VERSION: Final = "correlation-v1"
RECENT_REGISTRATION: Final = timedelta(days=30)
IDENTIFICATION_NOTICE: Final = (
    "Identificação técnica não equivale a canal oficial nem a segurança. Ela informa o que "
    "fontes públicas disseram sobre o domínio ou o endereço; o único resultado de "
    "reconhecimento é o do registro assinado.")


class EvidenceOutcome(StrEnum):
    OK = "OK"
    NOT_FOUND = "NOT_FOUND"
    UNAVAILABLE = "UNAVAILABLE"
    INVALID = "INVALID"
    RATE_LIMITED = "RATE_LIMITED"
    DISABLED = "DISABLED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class SourceKind(StrEnum):
    RDAP = "RDAP"
    DNS = "DNS"
    THREAT_FEED = "THREAT_FEED"
    OFFICIAL_BASE = "OFFICIAL_BASE"  # base local CVM/BCB (ADR-0022)
    EVM_RPC = "EVM_RPC"
    SOURCIFY = "SOURCIFY"


class HolderKind(StrEnum):
    LEGAL_ENTITY = "LEGAL_ENTITY"
    NATURAL_PERSON_WITHHELD = "NATURAL_PERSON_WITHHELD"  # descartado antes de qualquer uso
    UNDISCLOSED = "UNDISCLOSED"


@dataclass(frozen=True)
class Holder:
    kind: HolderKind
    name: str | None = None  # só para pessoa jurídica
    cnpj: str | None = None  # 14 dígitos, só para pessoa jurídica com CNPJ válido


@dataclass(frozen=True)
class RdapFacts:
    status_active: bool | None
    holder: Holder
    registered_at: datetime | None
    expires_at: datetime | None
    registrar: str | None
    nameserver_count: int
    dnssec_signed: bool | None


@dataclass(frozen=True)
class DnsFacts:
    resolves: bool
    nameserver_count: int
    has_mx: bool
    has_spf: bool
    has_dmarc: bool
    # Indicação AD do resolvedor DNS sobre HTTPS: a validação da cadeia é do resolvedor. A VERITY
    # não valida DNSKEY, DS e RRSIG localmente, por isso o nome não diz "validado".
    dnssec_resolver_ad: bool | None


@dataclass(frozen=True)
class OfficialMatch:
    dataset: str
    legal_name: str
    institution_type: str


@dataclass(frozen=True)
class EvmFacts:
    found: bool
    has_code: bool | None = None
    tx_status: str | None = None
    confirmations: int | None = None
    source_match: str | None = None  # nível do Sourcify, quando houver


@dataclass(frozen=True)
class EvidenceItem:
    """Uma consulta: fonte, horário, duração e resultado. Nunca o valor consultado."""
    source: SourceKind
    source_name: str  # host fixo da fonte ou nome do conjunto local
    queried_at: datetime
    duration_ms: int
    outcome: EvidenceOutcome
    cache_age_s: int | None = None
    rdap: RdapFacts | None = None
    dns: DnsFacts | None = None
    feed_listed: bool | None = None
    official: tuple[OfficialMatch, ...] = ()
    evm: EvmFacts | None = None


class DomainIdentification(StrEnum):
    HOLDER_IDENTIFIED = "HOLDER_IDENTIFIED"
    DOMAIN_ACTIVE_HOLDER_UNDISCLOSED = "DOMAIN_ACTIVE_HOLDER_UNDISCLOSED"
    DOMAIN_NOT_FOUND = "DOMAIN_NOT_FOUND"
    IDENTIFICATION_UNAVAILABLE = "IDENTIFICATION_UNAVAILABLE"
    NOT_REQUESTED = "NOT_REQUESTED"


class InstitutionCorroboration(StrEnum):
    HOLDER_IN_OFFICIAL_BASE = "HOLDER_IN_OFFICIAL_BASE"
    HOLDER_NOT_IN_LOADED_BASES = "HOLDER_NOT_IN_LOADED_BASES"
    CORROBORATION_UNAVAILABLE = "CORROBORATION_UNAVAILABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class Signal(StrEnum):
    SAME_REGISTRABLE_DOMAIN_AS_REGISTERED = "SAME_REGISTRABLE_DOMAIN_AS_REGISTERED"  # C-02
    BRAND_NAME_IN_UNRELATED_DOMAIN = "BRAND_NAME_IN_UNRELATED_DOMAIN"  # C-06
    LOOKALIKE_OF_BRAND = "LOOKALIKE_OF_BRAND"  # C-06
    RECENTLY_REGISTERED = "RECENTLY_REGISTERED"  # C-07
    LISTED_IN_THREAT_FEED = "LISTED_IN_THREAT_FEED"  # C-08
    EVIDENCE_CONFLICT = "EVIDENCE_CONFLICT"  # C-09
    RESTRICTED_CATEGORY_DOMAIN = "RESTRICTED_CATEGORY_DOMAIN"  # categoria restrita do .br
    DOMAIN_DOES_NOT_RESOLVE = "DOMAIN_DOES_NOT_RESOLVE"
    PIX_CRC_INVALID = "PIX_CRC_INVALID"
    PIX_KEY_IS_PERSONAL = "PIX_KEY_IS_PERSONAL"  # CPF, telefone ou e-mail: nunca exibido
    ADDRESS_IS_CONTRACT = "ADDRESS_IS_CONTRACT"
    CONTRACT_SOURCE_PUBLISHED = "CONTRACT_SOURCE_PUBLISHED"  # Sourcify, auxiliar


@dataclass(frozen=True)
class SignalItem:
    code: Signal
    rule: str
    source: str | None = None
    detail: str | None = None  # só valores fixos (marca da lista, categoria, nível)


class Completeness(StrEnum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"


@dataclass(frozen=True)
class EntityIdentification:
    domain_identification: DomainIdentification
    institution: InstitutionCorroboration
    holder: Holder | None
    official_matches: tuple[OfficialMatch, ...]
    signals: tuple[SignalItem, ...]
    completeness: Completeness
    unavailable_sources: tuple[str, ...]
    evidence: tuple[EvidenceItem, ...] = field(default=())


def _edit_distance_at_most_one(left: str, right: str) -> bool:
    if left == right or abs(len(left) - len(right)) > 1:
        return left == right
    if len(left) == len(right):
        diffs = [i for i, (a, b) in enumerate(zip(left, right, strict=True)) if a != b]
        return len(diffs) == 1 or (len(diffs) == 2 and diffs[1] == diffs[0] + 1
                                   and left[diffs[0]] == right[diffs[1]]
                                   and left[diffs[1]] == right[diffs[0]])
    short, long = (left, right) if len(left) < len(right) else (right, left)
    return any(long[:i] + long[i + 1:] == short for i in range(len(long)))


def _brand_signals(parts: RegistrableParts, brands: tuple[Brand, ...]) -> list[SignalItem]:
    """C-06: nome de marca ou variação de um caractere fora dos domínios da marca."""
    label = parts.registrable.split(".")[0].replace("-", "")
    found: list[SignalItem] = []
    for brand in brands:
        own = any(parts.registrable == d or parts.host.endswith("." + d) or parts.host == d
                  for d in brand.official_domains)
        if own:
            return []  # domínio da própria marca: nenhum sinal (evita falso positivo)
        for token in brand.tokens:
            if len(token) < 4:
                continue  # tokens curtos ("bb", "b3") geram falso positivo demais
            if token in label and label != token:
                found.append(SignalItem(Signal.BRAND_NAME_IN_UNRELATED_DOMAIN, "C-06",
                                        "BRAND_LIST", brand.name))
            elif label == token or _edit_distance_at_most_one(label, token):
                found.append(SignalItem(Signal.LOOKALIKE_OF_BRAND, "C-06", "BRAND_LIST",
                                        brand.name))
    return found


def correlate_domain(parts: RegistrableParts, evidence: tuple[EvidenceItem, ...],
                     registered_registrables: frozenset[str], registry_exact: bool,
                     now: datetime, brands: tuple[Brand, ...] = BRANDS) -> EntityIdentification:
    """Regras C-02 a C-10 para um domínio. `registry_exact` é o resultado de C-01."""
    by_source = {item.source: item for item in evidence}
    signals: list[SignalItem] = []
    unavailable = sorted({f"{i.source.value}:{i.source_name}" for i in evidence
                          if i.outcome in (EvidenceOutcome.UNAVAILABLE, EvidenceOutcome.INVALID,
                                           EvidenceOutcome.RATE_LIMITED)})
    if not registry_exact and parts.registrable in registered_registrables:
        signals.append(SignalItem(Signal.SAME_REGISTRABLE_DOMAIN_AS_REGISTERED, "C-02",
                                  "SIGNED_REGISTRY"))
    if parts.restricted_category is not None:
        signals.append(SignalItem(Signal.RESTRICTED_CATEGORY_DOMAIN, "C-11", "SUFFIX_TABLE",
                                  parts.restricted_category))
    # C-03: titular pela fonte autoritativa (RDAP).
    rdap = by_source.get(SourceKind.RDAP)
    holder: Holder | None = None
    if rdap is None or rdap.outcome in (EvidenceOutcome.DISABLED,
                                        EvidenceOutcome.NOT_APPLICABLE):
        identification = DomainIdentification.NOT_REQUESTED
    elif rdap.outcome is EvidenceOutcome.NOT_FOUND:
        identification = DomainIdentification.DOMAIN_NOT_FOUND
    elif rdap.outcome is not EvidenceOutcome.OK or rdap.rdap is None:
        identification = DomainIdentification.IDENTIFICATION_UNAVAILABLE
    else:
        holder = rdap.rdap.holder
        identification = (DomainIdentification.HOLDER_IDENTIFIED
                          if holder.kind is HolderKind.LEGAL_ENTITY and holder.cnpj
                          else DomainIdentification.DOMAIN_ACTIVE_HOLDER_UNDISCLOSED)
        registered = rdap.rdap.registered_at
        if registered is not None and now - registered < RECENT_REGISTRATION:
            signals.append(SignalItem(Signal.RECENTLY_REGISTERED, "C-07", rdap.source_name))
    # C-04: titular na base oficial local.
    official = by_source.get(SourceKind.OFFICIAL_BASE)
    matches: tuple[OfficialMatch, ...] = ()
    if holder is None or holder.cnpj is None:
        institution = InstitutionCorroboration.NOT_APPLICABLE
    elif official is None or official.outcome not in (EvidenceOutcome.OK,
                                                      EvidenceOutcome.NOT_FOUND):
        institution = InstitutionCorroboration.CORROBORATION_UNAVAILABLE
    elif official.official:
        institution, matches = InstitutionCorroboration.HOLDER_IN_OFFICIAL_BASE, official.official
    else:
        institution = InstitutionCorroboration.HOLDER_NOT_IN_LOADED_BASES
    # DNS: só fatos; "não resolve" é sinal informativo, não acusação.
    dns = by_source.get(SourceKind.DNS)
    if dns is not None and dns.outcome is EvidenceOutcome.OK and dns.dns is not None \
            and not dns.dns.resolves:
        signals.append(SignalItem(Signal.DOMAIN_DOES_NOT_RESOLVE, "C-12", dns.source_name))
    # C-08: feed de ameaça local.
    feed = by_source.get(SourceKind.THREAT_FEED)
    if feed is not None and feed.outcome is EvidenceOutcome.OK and feed.feed_listed:
        signals.append(SignalItem(Signal.LISTED_IN_THREAT_FEED, "C-08", feed.source_name))
    # C-06: imitação de marca; não vale para o canal exato do registro.
    brand = [] if registry_exact else _brand_signals(parts, brands)
    signals += brand
    # C-09: conflito. O RDAP diz um titular corroborado, mas o nome imita uma marca listada.
    if brand and institution is InstitutionCorroboration.HOLDER_IN_OFFICIAL_BASE:
        signals.append(SignalItem(Signal.EVIDENCE_CONFLICT, "C-09"))
    completeness = Completeness.PARTIAL if unavailable or identification in (
        DomainIdentification.IDENTIFICATION_UNAVAILABLE,) else Completeness.COMPLETE
    return EntityIdentification(identification, institution, holder, matches, tuple(signals),
                                completeness, tuple(unavailable), evidence)


def correlate_evm(evidence: tuple[EvidenceItem, ...]) -> EntityIdentification:
    signals: list[SignalItem] = []
    unavailable = sorted({f"{i.source.value}:{i.source_name}" for i in evidence
                          if i.outcome in (EvidenceOutcome.UNAVAILABLE, EvidenceOutcome.INVALID,
                                           EvidenceOutcome.RATE_LIMITED)})
    for item in evidence:
        if item.outcome is not EvidenceOutcome.OK or item.evm is None:
            continue
        if item.source is SourceKind.EVM_RPC and item.evm.has_code:
            signals.append(SignalItem(Signal.ADDRESS_IS_CONTRACT, "C-13", item.source_name))
        if item.source is SourceKind.SOURCIFY and item.evm.source_match:
            signals.append(SignalItem(Signal.CONTRACT_SOURCE_PUBLISHED, "C-13", "SOURCIFY",
                                      item.evm.source_match))
    requested = any(i.outcome is not EvidenceOutcome.DISABLED for i in evidence)
    # Endereços e transações não têm titular nem instituição: só fatos de leitura pública.
    return EntityIdentification(
        DomainIdentification.NOT_REQUESTED, InstitutionCorroboration.NOT_APPLICABLE, None, (),
        tuple(signals),
        Completeness.PARTIAL if requested and unavailable else Completeness.COMPLETE,
        tuple(unavailable), evidence)


# Sinais que indicam risco técnico. Os demais (categoria restrita, contrato publicado...) são só
# informativos. Nenhum peso nem pontuação: a lista é a regra, testada.
RISK_SIGNALS: Final = frozenset({
    Signal.BRAND_NAME_IN_UNRELATED_DOMAIN, Signal.LOOKALIKE_OF_BRAND, Signal.RECENTLY_REGISTERED,
    Signal.LISTED_IN_THREAT_FEED, Signal.EVIDENCE_CONFLICT, Signal.DOMAIN_DOES_NOT_RESOLVE,
    Signal.PIX_CRC_INVALID,
})
# Sinais do próprio registro (ADR-0010) que também são risco técnico.
REGISTRY_RISK_REASONS: Final = frozenset({"LOOKALIKE_SUSPECTED", "MIXED_SCRIPT"})


class Finding(StrEnum):
    """Categorias da análise, independentes entre si (podem coexistir)."""
    REGISTERED = "REGISTERED"  # correspondência com o registro institucional assinado
    IDENTIFIED = "IDENTIFIED"  # há evidência técnica sobre a entidade
    CORROBORATED = "CORROBORATED"  # fonte oficial independente sustenta a identificação
    RISK_SIGNALS = "RISK_SIGNALS"  # algum indicador técnico de risco
    INCONCLUSIVE = "INCONCLUSIVE"  # evidência insuficiente ou fonte indisponível


def findings(identification: EntityIdentification | None, registry_state: str,
             registry_reasons: tuple[str, ...]) -> tuple[Finding, ...]:
    """Categorias derivadas só das regras v1 e do estado do registro. Ausência de evidência
    é `INCONCLUSIVE`, nunca risco nem fraude."""
    result: list[Finding] = []
    if registry_state == "RECOGNIZED":
        result.append(Finding.REGISTERED)
    if identification is not None:
        evm_found = any(e.evm is not None and e.evm.found and e.outcome is EvidenceOutcome.OK
                        for e in identification.evidence)
        if identification.domain_identification is DomainIdentification.HOLDER_IDENTIFIED \
                or evm_found:
            result.append(Finding.IDENTIFIED)
        if identification.institution is InstitutionCorroboration.HOLDER_IN_OFFICIAL_BASE:
            result.append(Finding.CORROBORATED)
    risky = identification is not None and any(s.code in RISK_SIGNALS
                                               for s in identification.signals)
    if risky or REGISTRY_RISK_REASONS & set(registry_reasons):
        result.append(Finding.RISK_SIGNALS)
    if identification is None or identification.completeness is Completeness.PARTIAL or (
            Finding.IDENTIFIED not in result and Finding.REGISTERED not in result):
        result.append(Finding.INCONCLUSIVE)
    return tuple(result)


def pix_signals(key_is_personal: bool, crc_valid: bool) -> tuple[SignalItem, ...]:
    signals = []
    if not crc_valid:
        signals.append(SignalItem(Signal.PIX_CRC_INVALID, "C-14", "PIX_EMV_LOCAL"))
    if key_is_personal:
        signals.append(SignalItem(Signal.PIX_KEY_IS_PERSONAL, "C-14", "PIX_EMV_LOCAL"))
    return tuple(signals)
