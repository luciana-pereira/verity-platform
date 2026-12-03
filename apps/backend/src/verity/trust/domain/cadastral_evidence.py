"""Cruzamento entre CNPJ declarado, base cadastral CVM/BCB e evidência RDAP (ADR-0022).

O resultado é evidência complementar. Ele não cria estados de veredito (ADR-0009): usa
`completeness` e achados com fonte, data de referência, nível de correspondência e justificativa.
Divergência de CNPJ não bloqueia nem acusa; ausência nas bases não é fraude; a raiz do CNPJ,
sozinha, é correspondência parcial e inconclusiva.
"""

from dataclasses import dataclass
from enum import StrEnum

from verity.trust.domain.cnpj import Cnpj


class MatchLevel(StrEnum):
    EXACT = "EXACT"  # CNPJ completo coincidente
    PARTIAL = "PARTIAL"  # só a raiz coincide: inconclusivo
    NONE = "NONE"  # consultado e sem correspondência
    UNAVAILABLE = "UNAVAILABLE"  # fonte ou informação indisponível
    NOT_APPLICABLE = "NOT_APPLICABLE"  # achado informativo


class FindingCode(StrEnum):
    RDAP_CNPJ_FULL_MATCH = "RDAP_CNPJ_FULL_MATCH"
    RDAP_CNPJ_ROOT_ONLY = "RDAP_CNPJ_ROOT_ONLY"
    RDAP_CNPJ_MISMATCH = "RDAP_CNPJ_MISMATCH"
    RDAP_CNPJ_UNAVAILABLE = "RDAP_CNPJ_UNAVAILABLE"
    REGULATORY_RECORD_FOUND = "REGULATORY_RECORD_FOUND"
    REGULATORY_ROOT_ONLY = "REGULATORY_ROOT_ONLY"
    NOT_FOUND_IN_REGULATORY_SOURCES = "NOT_FOUND_IN_REGULATORY_SOURCES"
    REGULATORY_DATA_UNAVAILABLE = "REGULATORY_DATA_UNAVAILABLE"
    REGULATORY_DATA_STALE = "REGULATORY_DATA_STALE"


class Completeness(StrEnum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"


NOT_FOUND_TEXT = (
    "A entidade não foi encontrada nas bases regulatórias consultadas. Isso não significa fraude; "
    "empresas de tecnologia, varejo, holdings e outros setores podem não ser instituições "
    "supervisionadas pela CVM ou pelo Banco Central."
)


@dataclass(frozen=True)
class RegulatoryMatch:
    cnpj_full: str | None  # nulo quando a fonte informa só a raiz do CNPJ
    cnpj_root: str
    legal_name: str
    trade_name: str | None
    source: str
    dataset: str
    institution_type: str
    regulatory_category: str | None
    status_raw: str | None
    secondary_status_raw: str | None
    valid_from: str | None
    valid_until: str | None
    reference_date: str | None
    source_updated_at: str | None


@dataclass(frozen=True)
class DatasetFreshness:
    dataset: str
    source: str
    reference_date: str | None
    source_updated_at: str | None
    published_at: str | None
    age_days: int | None
    stale: bool


@dataclass(frozen=True)
class RegulatoryLookup:
    """Resultado da consulta à base local.

    `available` é falso sem nenhuma carga publicada; `missing_datasets` lista os conjuntos
    aprovados que ainda não têm versão publicada (a análise fica parcial).
    """

    available: bool
    exact: tuple[RegulatoryMatch, ...]
    same_root: tuple[RegulatoryMatch, ...]
    freshness: tuple[DatasetFreshness, ...]
    missing_datasets: tuple[str, ...] = ()


@dataclass(frozen=True)
class RdapEvidence:
    """O que o RDAP informou sobre o titular do domínio. `cnpj` nulo = o RDAP não informou."""

    consulted: bool
    cnpj: Cnpj | None
    reference_date: str | None = None


@dataclass(frozen=True)
class CadastralFinding:
    code: FindingCode
    level: MatchLevel
    source: str
    reference_date: str | None
    justification: str
    requires_review: bool = False


@dataclass(frozen=True)
class CadastralAssessment:
    findings: tuple[CadastralFinding, ...]
    completeness: Completeness


def _found_text(match: RegulatoryMatch) -> str:
    status = match.status_raw or "sem situação informada"
    if match.institution_type == "PROCESSO_AUTORIZACAO_EM_ABERTO":
        return (
            f"O CNPJ consta de um processo de autorização em aberto no Banco Central (situação do "
            f"processo: {status}). Isso não significa que a entidade esteja autorizada a funcionar."
        )
    return (
        f"O CNPJ completo consta no conjunto {match.dataset} da {match.source}, com a situação "
        f'"{status}" registrada pela fonte. É correspondência cadastral, não aprovação nem '
        "garantia de segurança."
    )


def _root_only_text(match: RegulatoryMatch) -> str:
    if match.cnpj_full is None:
        process = (
            " Trata-se de processo de autorização em aberto, não de autorização concedida."
            if match.institution_type == "PROCESSO_AUTORIZACAO_EM_ABERTO"
            else ""
        )
        return (
            f"O conjunto {match.dataset} da {match.source} informa só a raiz do CNPJ. A "
            "correspondência é parcial e inconclusiva: a raiz sozinha não comprova que seja o "
            "mesmo estabelecimento nem a mesma empresa ou grupo econômico." + process
        )
    return (
        "Só a raiz do CNPJ consta nas bases regulatórias, em outro estabelecimento. É "
        "correspondência parcial e inconclusiva: a raiz sozinha não comprova relação entre "
        "empresas nem de grupo econômico."
    )


def _rdap_finding(declared: Cnpj, rdap: RdapEvidence) -> CadastralFinding:
    if rdap.cnpj is None:
        return CadastralFinding(
            FindingCode.RDAP_CNPJ_UNAVAILABLE,
            MatchLevel.UNAVAILABLE,
            "RDAP",
            rdap.reference_date,
            "O RDAP não informou CNPJ para este domínio. É informação indisponível, "
            "não divergência.",
        )
    if rdap.cnpj.full == declared.full:
        return CadastralFinding(
            FindingCode.RDAP_CNPJ_FULL_MATCH,
            MatchLevel.EXACT,
            "RDAP",
            rdap.reference_date,
            "O CNPJ completo informado no RDAP coincide com o CNPJ declarado.",
        )
    if rdap.cnpj.root == declared.root:
        return CadastralFinding(
            FindingCode.RDAP_CNPJ_ROOT_ONLY,
            MatchLevel.PARTIAL,
            "RDAP",
            rdap.reference_date,
            "Só a raiz do CNPJ coincide (estabelecimentos diferentes). A raiz sozinha não "
            "comprova que se trata do mesmo estabelecimento nem do mesmo grupo econômico.",
        )
    return CadastralFinding(
        FindingCode.RDAP_CNPJ_MISMATCH,
        MatchLevel.NONE,
        "RDAP",
        rdap.reference_date,
        "O CNPJ informado no RDAP é diferente do CNPJ declarado. É uma inconsistência que exige "
        "análise; não é, por si só, indício de fraude e não bloqueia a verificação.",
        requires_review=True,
    )


def assess_cadastral(
    declared: Cnpj, lookup: RegulatoryLookup, rdap: RdapEvidence | None = None
) -> CadastralAssessment:
    findings: list[CadastralFinding] = []
    completeness = Completeness.COMPLETE

    if not lookup.available:
        completeness = Completeness.PARTIAL
        findings.append(
            CadastralFinding(
                FindingCode.REGULATORY_DATA_UNAVAILABLE,
                MatchLevel.UNAVAILABLE,
                "CVM/BCB",
                None,
                "A base cadastral local não está disponível. Nada pode ser concluído sobre a "
                "presença "
                "da entidade nas bases regulatórias.",
            )
        )
    elif lookup.exact or lookup.same_root:
        for match in lookup.exact:
            findings.append(
                CadastralFinding(
                    FindingCode.REGULATORY_RECORD_FOUND,
                    MatchLevel.EXACT,
                    match.source,
                    match.reference_date,
                    _found_text(match),
                )
            )
        seen: set[str] = set()
        for match in lookup.same_root:  # um achado por conjunto, sempre parcial e inconclusivo
            # Outro estabelecimento só importa quando não há correspondência exata; um registro
            # de fonte que informa apenas a raiz (BCB) é sempre relatado, como parcial.
            if match.dataset in seen or (lookup.exact and match.cnpj_full is not None):
                continue
            seen.add(match.dataset)
            findings.append(
                CadastralFinding(
                    FindingCode.REGULATORY_ROOT_ONLY,
                    MatchLevel.PARTIAL,
                    match.source,
                    match.reference_date,
                    _root_only_text(match),
                )
            )
    else:
        newest = max((f.reference_date for f in lookup.freshness if f.reference_date), default=None)
        findings.append(
            CadastralFinding(
                FindingCode.NOT_FOUND_IN_REGULATORY_SOURCES,
                MatchLevel.NONE,
                "CVM/BCB",
                newest,
                NOT_FOUND_TEXT,
            )
        )
    if lookup.available and lookup.missing_datasets:
        completeness = Completeness.PARTIAL
        findings.append(
            CadastralFinding(
                FindingCode.REGULATORY_DATA_UNAVAILABLE,
                MatchLevel.UNAVAILABLE,
                "CVM/BCB",
                None,
                "Ainda não há versão publicada de: " + ", ".join(lookup.missing_datasets) + ". A "
                "ausência do CNPJ vale só para os conjuntos disponíveis.",
            )
        )

    for item in lookup.freshness:
        if item.stale:
            findings.append(
                CadastralFinding(
                    FindingCode.REGULATORY_DATA_STALE,
                    MatchLevel.NOT_APPLICABLE,
                    item.source,
                    item.reference_date,
                    f"A atualização do conjunto {item.dataset} está atrasada (dados com "
                    f"{item.age_days} dia(s)). A última versão válida continua em uso.",
                )
            )

    if rdap is not None and rdap.consulted:
        findings.append(_rdap_finding(declared, rdap))
    return CadastralAssessment(tuple(findings), completeness)
