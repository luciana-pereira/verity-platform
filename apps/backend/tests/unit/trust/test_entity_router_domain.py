"""Roteador Unificado de Entidades: camada pura (ADR-0028, ADR-0031, ADR-0032)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from trust_core import b64url_encode
from trust_core.jcs import canonicalize

from verity.trust.domain.correlation import (
    DomainIdentification,
    EvidenceItem,
    EvidenceOutcome,
    Finding,
    Holder,
    HolderKind,
    InstitutionCorroboration,
    OfficialMatch,
    RdapFacts,
    Signal,
    SourceKind,
    correlate_domain,
    findings,
)
from verity.trust.domain.entities import NETWORK_ELIGIBLE, EntityType, InputKind, extract_entities
from verity.trust.domain.model import ChannelType
from verity.trust.domain.pix import PixKeyType, PixParseError, crc16_ccitt, parse_pix
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.domain.registrable import registrable_domain
from verity.trust.domain.seal import SealParseError, parse_seal
from verity.trust.infrastructure.url_parser import AdaUrlParser

PARSER = AdaUrlParser()
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
CNPJ = "06990590000123"  # Google Brasil Internet Ltda (titular público do RDAP)


def tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def pix(key: str | None = "pix@exemplo.com", url: str | None = None, amount: str | None = "10.50",
        corrupt: bool = False) -> str:
    account = tlv("00", "br.gov.bcb.pix") + (tlv("01", key) if key else "") \
        + (tlv("25", url) if url else "")
    body = (tlv("00", "01") + tlv("01", "12" if url else "11") + tlv("26", account)
            + tlv("52", "0000") + tlv("53", "986") + (tlv("54", amount) if amount else "")
            + tlv("58", "BR") + tlv("59", "Fulano de Tal") + tlv("60", "SAO PAULO")
            + tlv("62", tlv("05", "TX123")) + "6304")
    crc = format(crc16_ccitt(body.encode()), "04X")
    return body + ("0000" if corrupt and crc != "0000" else crc)


def kinds(kind: InputKind, raw: str) -> list[EntityType]:
    return [e.type for e in extract_entities(kind, raw, PARSER).entities]


# ---------------------------------------------------------------- os 10 tipos


def test_link_domain_and_email_become_registrable_domains() -> None:
    link = extract_entities(InputKind.LINK, "https://www.google.com.br/", PARSER).entities[0]
    assert (link.type, link.registry_type, link.registry_value) == (
        EntityType.REGISTRABLE_DOMAIN, ChannelType.URL_ORIGIN, "https://www.google.com.br")
    assert link.domain is not None and link.domain.registrable == "google.com.br"
    domain = extract_entities(InputKind.DOMAIN, "WWW.Glina.example.", PARSER).entities[0]
    assert domain.domain is not None and domain.domain.registrable == "glina.example"
    email = extract_entities(InputKind.EMAIL, "pessoa@mail.banco.com.br", PARSER).entities[0]
    assert email.domain is not None and email.domain.registrable == "banco.com.br"
    assert email.registry_type is ChannelType.EMAIL  # só para o registro local


def test_phone_reference_and_session_codes_are_local_only() -> None:
    phone = extract_entities(InputKind.PHONE, "+55 (11) 99999-0000", PARSER).entities[0]
    assert (phone.type, phone.registry_value) == (EntityType.PHONE_E164, "+5511999990000")
    code = extract_entities(InputKind.REFERENCE_CODE, "gln-2026 11", PARSER).entities[0]
    assert (code.type, code.registry_value) == (EntityType.REFERENCE_CODE, "GLN202611")
    session = extract_entities(InputKind.SESSION_CODE, "ab12-cd34", PARSER).entities[0]
    assert (session.type, session.registry_value) == (EntityType.SESSION_CODE, "AB12CD34")
    assert not {phone.type, code.type, session.type} & NETWORK_ELIGIBLE


def test_wallet_or_transaction_accepts_only_exact_evm_values() -> None:
    assert kinds(InputKind.WALLET_OR_TRANSACTION, "0x" + "ab" * 20) == [EntityType.EVM_ADDRESS]
    assert kinds(InputKind.WALLET_OR_TRANSACTION, "0x" + "cd" * 32) == [EntityType.EVM_TX_HASH]
    result = extract_entities(InputKind.WALLET_OR_TRANSACTION, "0x1234", PARSER)
    assert result.entities == () and result.rejected is ReasonCode.INPUT_INVALID


def test_message_is_split_into_typed_entities() -> None:
    text = ("Acesse https://login.banco-falso.example/ ou escreva para suporte@glina.example, "
            "ligue +5511999990000, código GLN202611, carteira 0x" + "ab" * 20
            + " e pague " + pix())
    found = kinds(InputKind.MESSAGE, text)
    # A chave Pix (pix@exemplo.com) fica dentro do payload: não vira domínio.
    assert found.count(EntityType.REGISTRABLE_DOMAIN) == 2, found
    assert {EntityType.PHONE_E164, EntityType.EVM_ADDRESS, EntityType.PIX_EMV_PAYLOAD} <= set(found)


def test_qr_code_content_routes_by_format() -> None:
    assert kinds(InputKind.QR_CODE, pix()) == [EntityType.PIX_EMV_PAYLOAD]
    dynamic = extract_entities(InputKind.QR_CODE, pix(None, "pix.banco.com.br/qr/v2/abc"),
                               PARSER).entities
    assert [e.type for e in dynamic] == [EntityType.PIX_EMV_PAYLOAD, EntityType.REGISTRABLE_DOMAIN]
    assert dynamic[1].domain is not None and dynamic[1].domain.registrable == "banco.com.br"
    assert dynamic[1].registry_type is None  # host de cobrança não é canal do registro
    eip681 = extract_entities(InputKind.QR_CODE, "ethereum:0x" + "ab" * 20 + "@137",
                              PARSER).entities[0]
    assert (eip681.type, eip681.chain_id_hint) == (EntityType.EVM_ADDRESS, 137)
    assert kinds(InputKind.QR_CODE, "https://glina.example/promo") == [
        EntityType.REGISTRABLE_DOMAIN]
    nothing = extract_entities(InputKind.QR_CODE, "texto qualquer sem identificador", PARSER)
    assert nothing.rejected is ReasonCode.NO_IDENTIFIER_FOUND


def test_seal_is_parsed_only_in_canonical_form() -> None:
    payload = {"v": 1, "registry_id": "verity-demo", "key_id": "ed25519:x", "entry_id": "e-site",
               "issued_at": "2026-12-04T00:00:00Z", "expires_at": "2026-12-05T00:00:00Z"}
    encoded = b64url_encode(canonicalize(payload))
    seal = parse_seal(f"VSEAL1.{encoded}.{b64url_encode(b'sig')}")
    assert (seal.entry_id, seal.signature) == ("e-site", b"sig")
    assert kinds(InputKind.SEAL, f"VSEAL1.{encoded}.{b64url_encode(b'sig')}") == [
        EntityType.SEAL_CREDENTIAL]
    pretty = b64url_encode(json.dumps(payload, indent=1).encode())
    for bad in (f"VSEAL1.{pretty}.AA", "VSEAL1.x", "SEAL." + encoded,
                f"VSEAL1.{b64url_encode(canonicalize({**payload, 'extra': 1}))}.AA"):
        with pytest.raises(SealParseError):
            parse_seal(bad)


def test_all_ten_kinds_are_routed() -> None:
    assert len(InputKind) == 10


# ---------------------------------------------------------------- domínio registrável


@pytest.mark.parametrize(("host", "registrable", "category"), [
    ("www.google.com.br", "google.com.br", None), ("google.com", "google.com", None),
    ("servicos.receita.fazenda.gov.br", "fazenda.gov.br", "GOVERNMENT"),
    ("app.itau.b.br", "itau.b.br", "BANK"), ("www.bbc.co.uk", "bbc.co.uk", None),
])
def test_registrable_domain(host: str, registrable: str, category: str | None) -> None:
    parts = registrable_domain(host)
    assert parts is not None and (parts.registrable, parts.restricted_category) == (
        registrable, category)


def test_a_public_suffix_alone_is_not_registrable() -> None:
    assert registrable_domain("com.br") is None and registrable_domain("localhost") is None


# ---------------------------------------------------------------- Pix EMV local


def test_pix_payload_is_parsed_with_crc_and_never_exposes_the_key() -> None:
    parsed = parse_pix(pix())
    assert parsed.crc_valid and parsed.key_type is PixKeyType.EMAIL
    assert parsed.amount_cents == 1050 and parsed.currency_brl and parsed.country_br
    assert parsed.merchant_name_present and parsed.txid_present
    assert "pix@exemplo" not in repr(parsed) and "Fulano" not in repr(parsed)
    assert parse_pix(pix(corrupt=True)).crc_valid is False


@pytest.mark.parametrize(("key", "expected", "cnpj"), [
    ("12345678909", PixKeyType.CPF, None), (CNPJ, PixKeyType.CNPJ, CNPJ),
    ("+5511999990000", PixKeyType.PHONE, None),
    ("123e4567-e89b-12d3-a456-426614174000", PixKeyType.RANDOM, None),
])
def test_pix_key_types(key: str, expected: PixKeyType, cnpj: str | None) -> None:
    parsed = parse_pix(pix(key))
    assert (parsed.key_type, parsed.key_cnpj) == (expected, cnpj)


@pytest.mark.parametrize("bad", ["000201", "0002010102", "ABCD", "0002" + "x" * 600])
def test_malformed_pix_is_rejected(bad: str) -> None:
    with pytest.raises(PixParseError):
        parse_pix(bad)


# ---------------------------------------------------------------- correlação v1


def rdap(holder: Holder, registered: datetime = NOW - timedelta(days=9000),
         outcome: EvidenceOutcome = EvidenceOutcome.OK) -> EvidenceItem:
    facts = RdapFacts(True, holder, registered, None, None, 4, False)
    return EvidenceItem(SourceKind.RDAP, "rdap.registro.br", NOW, 120, outcome,
                        rdap=facts if outcome is EvidenceOutcome.OK else None)


def official(*matches: OfficialMatch) -> EvidenceItem:
    return EvidenceItem(SourceKind.OFFICIAL_BASE, "CVM_BCB_LOCAL", NOW, 3,
                        EvidenceOutcome.OK if matches else EvidenceOutcome.NOT_FOUND,
                        official=matches)


def domain(host: str):  # type: ignore[no-untyped-def]
    parts = registrable_domain(host)
    assert parts is not None
    return parts


def test_legal_entity_holder_is_identified_but_never_called_official() -> None:
    result = correlate_domain(domain("www.google.com.br"), (
        rdap(Holder(HolderKind.LEGAL_ENTITY, "Google Brasil Internet Ltda", CNPJ)),
        official()), frozenset(), False, NOW)
    assert result.domain_identification is DomainIdentification.HOLDER_IDENTIFIED
    assert result.institution is InstitutionCorroboration.HOLDER_NOT_IN_LOADED_BASES
    assert result.signals == ()


def test_natural_person_and_unavailable_sources_never_become_identification() -> None:
    person = correlate_domain(domain("fulano.com.br"),
                              (rdap(Holder(HolderKind.NATURAL_PERSON_WITHHELD)),),
                              frozenset(), False, NOW)
    assert person.domain_identification is DomainIdentification.DOMAIN_ACTIVE_HOLDER_UNDISCLOSED
    assert person.holder is not None and person.holder.name is None
    down = correlate_domain(domain("x.com.br"), (rdap(Holder(HolderKind.UNDISCLOSED),
                                                     outcome=EvidenceOutcome.UNAVAILABLE),),
                            frozenset(), False, NOW)
    assert down.domain_identification is DomainIdentification.IDENTIFICATION_UNAVAILABLE
    assert down.completeness.value == "PARTIAL" and down.unavailable_sources


def test_official_base_corroborates_and_brand_imitation_conflicts() -> None:
    match = OfficialMatch("cvm-intermed", "BANCO EXEMPLO S.A.", "INTERMEDIARIO")
    holder = Holder(HolderKind.LEGAL_ENTITY, "Banco Exemplo", CNPJ)
    plain = correlate_domain(domain("bancoexemplo.com.br"), (rdap(holder), official(match)),
                             frozenset(), False, NOW)
    assert plain.institution is InstitutionCorroboration.HOLDER_IN_OFFICIAL_BASE
    conflict = correlate_domain(domain("itau-seguranca.com.br"),
                                (rdap(holder), official(match)), frozenset(), False, NOW)
    codes = {s.code for s in conflict.signals}
    assert {Signal.BRAND_NAME_IN_UNRELATED_DOMAIN, Signal.EVIDENCE_CONFLICT} <= codes


@pytest.mark.parametrize(("host", "signal"), [
    ("itau-seguranca.com", Signal.BRAND_NAME_IN_UNRELATED_DOMAIN),
    ("bradesko.com.br", Signal.LOOKALIKE_OF_BRAND), ("itau.com", Signal.LOOKALIKE_OF_BRAND),
])
def test_brand_imitation_signals(host: str, signal: Signal) -> None:
    result = correlate_domain(domain(host), (), frozenset(), False, NOW)
    assert signal in {s.code for s in result.signals}


def test_brand_own_domains_and_unrelated_domains_have_no_signal() -> None:
    for host in ("www.itau.com.br", "google.com.br", "exemplo.com"):
        assert not correlate_domain(domain(host), (), frozenset(), False, NOW).signals


def test_recent_registration_feed_and_same_registrable_domain() -> None:
    feed = EvidenceItem(SourceKind.THREAT_FEED, "feed.txt", NOW, 1, EvidenceOutcome.OK,
                        feed_listed=True)
    result = correlate_domain(
        domain("promo.glina.example"),
        (rdap(Holder(HolderKind.UNDISCLOSED), registered=NOW - timedelta(days=3)), feed),
        frozenset({"glina.example"}), False, NOW)
    codes = {s.code for s in result.signals}
    assert {Signal.RECENTLY_REGISTERED, Signal.LISTED_IN_THREAT_FEED,
            Signal.SAME_REGISTRABLE_DOMAIN_AS_REGISTERED} <= codes


def test_disabled_sources_mean_not_requested() -> None:
    result = correlate_domain(domain("google.com.br"), (), frozenset(), False, NOW)
    assert result.domain_identification is DomainIdentification.NOT_REQUESTED
    assert result.institution is InstitutionCorroboration.NOT_APPLICABLE


# ---------------------------------------------------------------- categorias (findings)


def test_findings_separate_registered_identified_corroborated_and_risk() -> None:
    holder = Holder(HolderKind.LEGAL_ENTITY, "Banco Exemplo", CNPJ)
    match = OfficialMatch("cvm-intermed", "BANCO EXEMPLO S.A.", "INTERMEDIARIO")
    full = correlate_domain(domain("bancoexemplo.com.br"), (rdap(holder), official(match)),
                            frozenset(), False, NOW)
    assert findings(full, "NOT_RECOGNIZED", ("NO_MATCH",)) == (
        Finding.IDENTIFIED, Finding.CORROBORATED)
    assert findings(full, "RECOGNIZED", ("EXACT_MATCH",))[0] is Finding.REGISTERED
    risky = correlate_domain(domain("itau-seguranca.com"), (rdap(holder),), frozenset(),
                             False, NOW)
    assert Finding.RISK_SIGNALS in findings(risky, "NOT_RECOGNIZED", ("NO_MATCH",))


def test_absence_of_evidence_is_inconclusive_never_risk() -> None:
    empty = correlate_domain(domain("exemplo.com"), (), frozenset(), False, NOW)
    assert findings(empty, "NOT_RECOGNIZED", ("NO_MATCH",)) == (Finding.INCONCLUSIVE,)
    assert findings(None, "UNABLE_TO_CONFIRM", ("REGISTRY_UNAVAILABLE",)) == (
        Finding.INCONCLUSIVE,)
    homograph = findings(None, "NOT_RECOGNIZED", ("NO_MATCH", "LOOKALIKE_SUSPECTED"))
    assert Finding.RISK_SIGNALS in homograph
