from tests.regulatory_support import make_cnpj
from verity.trust.domain.cadastral_evidence import (
    Completeness,
    DatasetFreshness,
    FindingCode,
    MatchLevel,
    RdapEvidence,
    RegulatoryLookup,
    RegulatoryMatch,
    assess_cadastral,
)
from verity.trust.domain.cnpj import normalize_cnpj

DECLARED = normalize_cnpj(make_cnpj("112223330001"))
OTHER_BRANCH = normalize_cnpj(make_cnpj("112223330002"))
OTHER_COMPANY = normalize_cnpj(make_cnpj("445556660001"))


def _match(
    cnpj: str | None,
    source: str = "CVM",
    institution: str = "COMPANHIA_ABERTA",
    status: str | None = "ATIVO",
) -> RegulatoryMatch:
    return RegulatoryMatch(
        cnpj_full=cnpj,
        cnpj_root=DECLARED.root,
        legal_name="EMPRESA SINTETICA S.A.",
        trade_name=None,
        source=source,
        dataset="cvm-cia-aberta",
        institution_type=institution,
        regulatory_category=None,
        status_raw=status,
        secondary_status_raw=None,
        valid_from=None,
        valid_until=None,
        reference_date="2026-12-02",
        source_updated_at=None,
    )


def _fresh(stale: bool = False, dataset: str = "cvm-cia-aberta") -> DatasetFreshness:
    return DatasetFreshness(
        dataset, "CVM", "2026-12-02", None, "2026-12-02T23:00:00.000000Z", 9 if stale else 0, stale
    )


def _lookup(
    exact: tuple[RegulatoryMatch, ...] = (),
    same_root: tuple[RegulatoryMatch, ...] = (),
    *,
    stale: bool = False,
    missing: tuple[str, ...] = (),
) -> RegulatoryLookup:
    return RegulatoryLookup(True, exact, same_root, (_fresh(stale),), missing)


def _codes(assessment) -> set[FindingCode]:  # type: ignore[no-untyped-def]
    return {finding.code for finding in assessment.findings}


def test_full_cnpj_in_the_regulatory_base_is_exact_cadastral_evidence() -> None:
    result = assess_cadastral(DECLARED, _lookup((_match(DECLARED.full),)))
    finding = result.findings[0]
    assert finding.code is FindingCode.REGULATORY_RECORD_FOUND
    assert finding.level is MatchLevel.EXACT
    assert (finding.source, finding.reference_date) == ("CVM", "2026-12-02")
    assert "não" in finding.justification and "garantia" in finding.justification
    assert result.completeness is Completeness.COMPLETE


def test_the_original_status_of_the_source_is_reported_as_is() -> None:
    result = assess_cadastral(DECLARED, _lookup((_match(DECLARED.full, status="CANCELADA"),)))
    assert '"CANCELADA"' in result.findings[0].justification


def test_bcb_open_process_is_never_described_as_an_authorization() -> None:
    match = _match(DECLARED.full, "BCB", "PROCESSO_AUTORIZACAO_EM_ABERTO", "Em Agenda")
    text = assess_cadastral(DECLARED, _lookup((match,))).findings[0].justification
    assert "processo de autorização em aberto" in text
    assert "não significa que a entidade esteja autorizada" in text


def test_same_root_only_is_partial_and_inconclusive() -> None:
    result = assess_cadastral(DECLARED, _lookup(same_root=(_match(OTHER_BRANCH.full),)))
    finding = result.findings[0]
    assert (finding.code, finding.level) == (FindingCode.REGULATORY_ROOT_ONLY, MatchLevel.PARTIAL)
    assert "não comprova" in finding.justification
    assert FindingCode.REGULATORY_RECORD_FOUND not in _codes(result)


def test_absence_from_the_regulatory_base_is_not_fraud() -> None:
    result = assess_cadastral(DECLARED, _lookup())
    finding = result.findings[0]
    assert (finding.code, finding.level) == (
        FindingCode.NOT_FOUND_IN_REGULATORY_SOURCES,
        MatchLevel.NONE,
    )
    assert "não significa fraude" in finding.justification
    assert "tecnologia, varejo, holdings" in finding.justification
    assert not finding.requires_review
    assert result.completeness is Completeness.COMPLETE


def test_without_any_published_dataset_nothing_is_concluded() -> None:
    result = assess_cadastral(DECLARED, RegulatoryLookup(False, (), (), (), ("cvm-intermed",)))
    assert _codes(result) == {FindingCode.REGULATORY_DATA_UNAVAILABLE}
    assert result.completeness is Completeness.PARTIAL


def test_a_missing_dataset_makes_the_analysis_partial_but_keeps_the_rest() -> None:
    result = assess_cadastral(DECLARED, _lookup(missing=("bcb-processos-autorizacao",)))
    assert result.completeness is Completeness.PARTIAL
    assert {
        FindingCode.NOT_FOUND_IN_REGULATORY_SOURCES,
        FindingCode.REGULATORY_DATA_UNAVAILABLE,
    } <= _codes(result)


def test_stale_data_is_flagged_without_hiding_the_result() -> None:
    result = assess_cadastral(DECLARED, _lookup((_match(DECLARED.full),), stale=True))
    assert {FindingCode.REGULATORY_RECORD_FOUND, FindingCode.REGULATORY_DATA_STALE} <= _codes(
        result
    )
    stale = next(f for f in result.findings if f.code is FindingCode.REGULATORY_DATA_STALE)
    assert "9 dia(s)" in stale.justification


def test_rdap_full_match_is_positive_correspondence() -> None:
    result = assess_cadastral(DECLARED, _lookup(), RdapEvidence(True, DECLARED, "2026-12-02"))
    finding = next(f for f in result.findings if f.source == "RDAP")
    assert (finding.code, finding.level) == (FindingCode.RDAP_CNPJ_FULL_MATCH, MatchLevel.EXACT)


def test_rdap_divergent_cnpj_requires_review_and_does_not_block() -> None:
    result = assess_cadastral(DECLARED, _lookup(), RdapEvidence(True, OTHER_COMPANY))
    finding = next(f for f in result.findings if f.source == "RDAP")
    assert (finding.code, finding.level) == (FindingCode.RDAP_CNPJ_MISMATCH, MatchLevel.NONE)
    assert finding.requires_review
    assert "não é, por si só, indício de fraude" in finding.justification
    assert result.completeness is Completeness.COMPLETE


def test_rdap_with_only_the_same_root_is_partial_and_inconclusive() -> None:
    result = assess_cadastral(DECLARED, _lookup(), RdapEvidence(True, OTHER_BRANCH))
    finding = next(f for f in result.findings if f.source == "RDAP")
    assert (finding.code, finding.level) == (FindingCode.RDAP_CNPJ_ROOT_ONLY, MatchLevel.PARTIAL)
    assert not finding.requires_review


def test_rdap_without_cnpj_is_unavailable_information_not_divergence() -> None:
    result = assess_cadastral(DECLARED, _lookup(), RdapEvidence(True, None))
    finding = next(f for f in result.findings if f.source == "RDAP")
    assert (finding.code, finding.level) == (
        FindingCode.RDAP_CNPJ_UNAVAILABLE,
        MatchLevel.UNAVAILABLE,
    )
    assert not finding.requires_review
    assert FindingCode.RDAP_CNPJ_MISMATCH not in _codes(result)


def test_rdap_not_consulted_adds_no_rdap_finding() -> None:
    result = assess_cadastral(DECLARED, _lookup(), RdapEvidence(False, None))
    assert all(f.source != "RDAP" for f in result.findings)
    assert all(f.source != "RDAP" for f in assess_cadastral(DECLARED, _lookup()).findings)


def test_a_legitimate_company_outside_the_regulated_market_is_not_penalised() -> None:
    result = assess_cadastral(DECLARED, _lookup(), RdapEvidence(True, DECLARED))
    assert all(not f.requires_review for f in result.findings)
    assert {f.level for f in result.findings} == {MatchLevel.NONE, MatchLevel.EXACT}


def test_a_source_that_only_informs_the_root_never_gives_an_exact_match() -> None:
    bcb = _match(None, "BCB", "PROCESSO_AUTORIZACAO_EM_ABERTO", "Em Agenda")
    result = assess_cadastral(DECLARED, _lookup(same_root=(bcb,)))
    [finding] = result.findings
    assert (finding.code, finding.level) == (FindingCode.REGULATORY_ROOT_ONLY, MatchLevel.PARTIAL)
    assert "só a raiz do CNPJ" in finding.justification
    assert "não de autorização concedida" in finding.justification
    assert FindingCode.REGULATORY_RECORD_FOUND not in _codes(result)


def test_an_exact_match_and_a_root_only_source_are_reported_separately() -> None:
    bcb = _match(None, "BCB", "PROCESSO_AUTORIZACAO_EM_ABERTO", "Em Agenda")
    result = assess_cadastral(DECLARED, _lookup((_match(DECLARED.full),), same_root=(bcb,)))
    assert [f.code for f in result.findings] == [
        FindingCode.REGULATORY_RECORD_FOUND,
        FindingCode.REGULATORY_ROOT_ONLY,
    ]
    assert [f.source for f in result.findings] == ["CVM", "BCB"]
