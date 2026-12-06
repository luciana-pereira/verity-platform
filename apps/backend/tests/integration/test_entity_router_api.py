"""Roteador Unificado de Entidades pela API (ADR-0028).

O registro é sintético e assinado no próprio teste (`tests/trust_support.py`), com as mesmas
entradas da demonstração, para não depender do registro publicado em `deploy/registry/`, que é
renovado todo dia. Uma segunda chave de teste assina só os selos. Rede sempre falsa: o GET do
cliente de saída é substituído e registra cada URL pedida (zero chamadas reais)."""

import json
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient
from trust_core import b64url_encode, key_id
from trust_core.jcs import canonicalize

from tests.support import BACKEND_DIR, FixedClock
from tests.trust_support import DocumentSigner, anchors, entry, write_json
from verity.lina_chat.domain.analysis_context import project
from verity.main import create_app
from verity.shared.config import Settings
from verity.trust.application.entity_router import SEAL_CONTEXT, VerifyEntities
from verity.trust.infrastructure.regulatory.egress import (
    EgressClient,
    EgressCode,
    EgressError,
    HttpResponse,
)

FIXTURES = BACKEND_DIR / "tests" / "fixtures" / "identification"
ENTITIES = "/api/v1/verifications/entities"
INSIDE = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)  # dentro da vigência do registro sintético
REGISTRY_START = INSIDE - timedelta(hours=1)
SEAL_KEY = Ed25519PrivateKey.generate()
SEAL_PUBLIC = SEAL_KEY.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
SEAL_KEY_ID = key_id(SEAL_PUBLIC)
Factory = Callable[..., TestClient]


class Net:
    """Substitui `EgressClient.get`; responde com gravações e registra as URLs."""

    def __init__(self) -> None:
        self.urls: list[str] = []
        self.fail = False
        self.delay: threading.Event | None = None
        self.responses: dict[str, bytes] = {
            "https://data.iana.org/rdap/dns.json":
                (FIXTURES / "iana_rdap_bootstrap.json").read_bytes(),
            "https://rdap.registro.br/domain/google.com.br":
                (FIXTURES / "rdap_registro_br_google_com_br.json").read_bytes(),
        }

    def get(self, client: EgressClient, url: str,
            headers: dict[str, str] | None = None) -> HttpResponse:
        self.urls.append(url)
        if self.delay is not None:
            self.delay.wait(3)
        if self.fail:
            raise EgressError(EgressCode.UNAVAILABLE)
        if url.startswith("https://cloudflare-dns.com/"):
            return HttpResponse(200, {}, json.dumps({"Status": 0, "AD": False, "Answer": [
                {"type": 2, "data": "ns1.google.com."}]}).encode())  # formato documentado
        if url not in self.responses:
            raise EgressError(EgressCode.HTTP_ERROR, 404)
        return HttpResponse(200, {}, self.responses[url])


@pytest.fixture
def net(monkeypatch: pytest.MonkeyPatch) -> Net:
    fake = Net()
    monkeypatch.setattr(EgressClient, "get", lambda self, url, headers=None:
                        fake.get(self, url, headers))
    return fake


def demo_entries() -> list[dict[str, Any]]:
    """As mesmas entradas do registro da demonstração (`glina.example`)."""
    code = entry("c-ok", "INSTITUTION_REFERENCE_CODE", "GLN202611", start=REGISTRY_START)
    code["bound_channels"] = ["e-site", "e-mail", "e-old"]
    return [
        entry("e-site", "URL_ORIGIN", "https://glina.example", start=REGISTRY_START),
        entry("e-dom", "DOMAIN", "glina.example", start=REGISTRY_START),
        entry("e-mail", "EMAIL", "atendimento@glina.example", start=REGISTRY_START),
        entry("e-old", "EMAIL", "antigo@glina.example", status="REVOKED", start=REGISTRY_START),
        entry("e-tel", "PHONE_TEST", "+5511999990000", start=REGISTRY_START),
        code,
    ]


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[Factory]:
    signer = DocumentSigner()
    registry_path = write_json(tmp_path / "registry.json", signer.sign(signer.payload(
        start=REGISTRY_START, entries=demo_entries(), code_prefixes=["GLN"])))
    trust = anchors(signer)
    trust["keys"].append({"key_id": SEAL_KEY_ID, "public_key": b64url_encode(SEAL_PUBLIC),
                          "status": "ACTIVE"})
    anchors_path = write_json(tmp_path / "anchors.json", trust)
    url = f"sqlite:///{tmp_path / 'entities.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")

    def factory(**overrides: Any) -> TestClient:
        overrides.setdefault("rate_limit_verification_per_minute", 1000)
        settings = Settings(app_env="test", database_url=url, trust_anchors_path=anchors_path,
                            registry_document_path=registry_path, **overrides)
        return TestClient(create_app(settings, FixedClock(INSIDE)),
                          raise_server_exceptions=False)

    yield factory


def post(client: TestClient, kind: str, value: str, **extra: Any) -> dict[str, Any]:
    response = client.post(ENTITIES, json={"kind": kind, "value": value, **extra})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def seal(entry_id: str = "e-site", *, key: Ed25519PrivateKey = SEAL_KEY,
         kid: str = SEAL_KEY_ID, expires: str = "2026-12-05T00:00:00Z",
         tamper: bool = False) -> str:
    payload = canonicalize({"v": 1, "registry_id": "verity-demo", "key_id": kid,
                            "entry_id": entry_id, "issued_at": "2026-12-04T00:00:00Z",
                            "expires_at": expires})
    signature = key.sign(SEAL_CONTEXT + payload)
    if tamper:
        signature = bytes([signature[0] ^ 1]) + signature[1:]
    return f"VSEAL1.{b64url_encode(payload)}.{b64url_encode(signature)}"


# ---------------------------------------------------------------- padrão: só registro local

ALL_KINDS = [
    ("LINK", "https://www.google.com.br/"), ("DOMAIN", "glina.example"),
    ("EMAIL", "atendimento@glina.example"), ("PHONE", "+55 11 99999-0000"),
    ("REFERENCE_CODE", "GLN-2026-11"), ("MESSAGE", "Acesse https://glina.example agora"),
    ("WALLET_OR_TRANSACTION", "0x" + "ab" * 20), ("QR_CODE", "https://glina.example/qr"),
    ("SEAL", seal()), ("SESSION_CODE", "AB12CD34"),
]


@pytest.mark.parametrize(("kind", "value"), ALL_KINDS)
def test_every_kind_works_with_evidence_off_and_no_network(make_client: Factory, net: Net,
                                                           kind: str, value: str) -> None:
    body = post(make_client(), kind, value)
    assert body["rejected"] is None and body["entities"], body
    assert body["evidence_enabled"] is False
    assert all(e["identification"] is None for e in body["entities"])
    assert "não equivale a canal oficial" in body["identification_notice"]
    assert net.urls == []


def test_registry_verdicts_by_kind(make_client: Factory, net: Net) -> None:
    client = make_client()

    def state(kind: str, value: str) -> tuple[str, list[str]] | None:
        registry = post(client, kind, value)["entities"][0]["registry"]
        return None if registry is None else (registry["state"], registry["reason_codes"])

    assert state("LINK", "https://glina.example/") == ("RECOGNIZED", ["EXACT_MATCH"])
    assert state("LINK", "https://www.google.com.br/") == ("NOT_RECOGNIZED", ["NO_MATCH"])
    assert state("PHONE", "+5511999990000") == ("RECOGNIZED", ["EXACT_MATCH"])
    assert state("REFERENCE_CODE", "GLN202611") == ("RECOGNIZED", ["EXACT_MATCH"])
    assert state("SESSION_CODE", "AB12CD34") == ("UNABLE_TO_CONFIRM",
                                                 ["INPUT_TYPE_NOT_SUPPORTED"])
    # D-2B-7 revisada: sem checksum EIP-55, a carteira é recusada; com checksum e sem rede,
    # o veredito pede a rede.
    assert state("WALLET_OR_TRANSACTION", "0x" + "ab" * 20) == (
        "UNABLE_TO_CONFIRM", ["ADDRESS_CHECKSUM_INVALID"])
    assert state("WALLET_OR_TRANSACTION", "0x70997970C51812dc3A010C7d01b50e0d17dc79C8") == (
        "UNABLE_TO_CONFIRM", ["CHAIN_ID_REQUIRED"])
    assert state("WALLET_OR_TRANSACTION", "0x" + "cd" * 32) is None  # sem tipo no registro


def test_the_router_verdict_equals_the_existing_route(make_client: Factory, net: Net) -> None:
    client = make_client(identification_evidence_enabled=True)
    for kind, input_type, value in (("LINK", "URL_ORIGIN", "https://www.google.com.br/"),
                                    ("DOMAIN", "DOMAIN", "glina.example")):
        legacy = client.post("/api/v1/verifications",
                             json={"input_type": input_type, "value": value}).json()
        routed = post(client, kind, value)["entities"][0]["registry"]
        assert (routed["state"], routed["reason_codes"]) == (legacy["state"],
                                                             legacy["reason_codes"])


# ---------------------------------------------------------------- selo (assinatura local)


def test_seal_states_come_from_the_signed_registry(make_client: Factory, net: Net) -> None:
    client = make_client()

    def state(value: str) -> tuple[str, list[str]]:
        registry = post(client, "SEAL", value)["entities"][0]["registry"]
        return registry["state"], registry["reason_codes"]

    assert state(seal()) == ("RECOGNIZED", ["EXACT_MATCH"])
    assert state(seal("e-old")) == ("NOT_RECOGNIZED", ["CHANNEL_REVOKED"])
    assert state(seal("nao-existe")) == ("NOT_RECOGNIZED", ["NO_MATCH"])
    assert state(seal(tamper=True)) == ("UNABLE_TO_CONFIRM", ["SIGNATURE_INVALID"])
    assert state(seal(expires="2026-12-04T06:00:00Z")) == ("NOT_RECOGNIZED", ["ENTRY_EXPIRED"])
    other = Ed25519PrivateKey.generate()
    other_id = key_id(other.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
    assert state(seal(key=other, kid=other_id)) == ("UNABLE_TO_CONFIRM", ["KEY_UNKNOWN"])


# ---------------------------------------------------------------- evidências ligadas


def test_google_gets_identified_holder_but_stays_not_recognized(make_client: Factory,
                                                                net: Net) -> None:
    body = post(make_client(identification_evidence_enabled=True), "LINK",
                "https://www.google.com.br/")
    [entity] = body["entities"]
    assert entity["registry"]["state"] == "NOT_RECOGNIZED"  # nenhuma fonte externa reconhece
    ident = entity["identification"]
    assert ident["domain_identification"] == "HOLDER_IDENTIFIED"
    assert ident["holder"] == {"kind": "LEGAL_ENTITY", "name": "Google Brasil Internet Ltda",
                               "cnpj": "06990590000123"}
    # Base CVM/BCB vazia neste teste: indisponível, nunca "não consta".
    assert ident["institution"] == "CORROBORATION_UNAVAILABLE"
    sources = {e["source"]: e for e in ident["evidence"]}
    assert {"RDAP", "DNS", "OFFICIAL_BASE"} <= set(sources)
    assert sources["RDAP"]["source_name"] == "rdap.registro.br"
    assert sources["RDAP"]["queried_at"] == "2026-12-04T12:00:00Z"
    assert "outcome" in sources["DNS"] and "duration_ms" in sources["DNS"]


def test_only_registrable_domains_leave_the_verity(make_client: Factory, net: Net) -> None:
    client = make_client(identification_evidence_enabled=True)
    pix = ("00020101021126580014br.gov.bcb.pix0136123e4567-e89b-12d3-a456-4266141740005204000053"
           "039865802BR5913Fulano de Tal6008BRASILIA62070503***6304")
    from verity.trust.domain.pix import crc16_ccitt
    pix += format(crc16_ccitt(pix.encode()), "04X")
    message = ("Oi Fulano, CPF 123.456.789-09, ligue +5511988887777, código GLN202611, "
               "sessão XK9QZ7, escreva para joao.silva@google.com.br e pague " + pix)
    body = post(client, "MESSAGE", message)
    assert any(e["type"] == "PIX_EMV_PAYLOAD" for e in body["entities"])
    post(client, "PHONE", "+5511988887777")
    post(client, "SESSION_CODE", "XK9QZ7")
    post(client, "REFERENCE_CODE", "GLN202611")
    post(client, "QR_CODE", pix)
    sent = " ".join(net.urls)
    for secret in ("Fulano", "123.456.789", "12345678909", "988887777", "GLN202611", "XK9QZ7",
                   "joao.silva", "000201", "123e4567"):
        assert secret not in sent, secret
    rdap_queries = [u for u in net.urls if "/domain/" in u]
    assert rdap_queries == ["https://rdap.registro.br/domain/google.com.br"]


def test_unavailable_sources_make_identification_partial(make_client: Factory,
                                                         net: Net) -> None:
    net.fail = True
    body = post(make_client(identification_evidence_enabled=True), "DOMAIN", "google.com.br")
    [entity] = body["entities"]
    assert entity["registry"]["state"] == "NOT_RECOGNIZED"
    ident = entity["identification"]
    assert ident["domain_identification"] == "IDENTIFICATION_UNAVAILABLE"
    assert ident["completeness"] == "PARTIAL" and ident["holder"] is None


def test_a_slow_source_is_cut_by_the_deadline(make_client: Factory, net: Net) -> None:
    client = make_client(identification_evidence_enabled=True)
    current = client.app.state.trust.entities  # type: ignore[attr-defined]
    fast = VerifyEntities(*(getattr(current, f"_{n}") for n in (
        "verify", "state", "anchors", "verifier", "parser", "clock")),
        rdap=current._rdap, dns=current._dns,
        evidence_enabled=True, deadline_s=0.2)
    client.app.state.trust = __import__("dataclasses").replace(  # type: ignore[attr-defined]
        client.app.state.trust, entities=fast)  # type: ignore[attr-defined]
    net.delay = threading.Event()
    try:
        body = post(client, "DOMAIN", "google.com.br")
    finally:
        net.delay.set()
        fast.close()
    ident = body["entities"][0]["identification"]
    assert ident["completeness"] == "PARTIAL"
    assert body["entities"][0]["registry"]["state"] == "NOT_RECOGNIZED"


def test_the_verdict_is_identical_with_evidence_on(make_client: Factory, net: Net) -> None:
    # A rota principal ganha só o bloco aditivo `identification`; o veredito não muda.
    request = {"input_type": "URL_ORIGIN", "value": "https://www.google.com.br/"}
    off = make_client().post("/api/v1/verifications", json=request).json()
    on = make_client(identification_evidence_enabled=True).post("/api/v1/verifications",
                                                                json=request).json()
    assert "identification" not in off and "identification" in on
    assert {k: v for k, v in on.items() if k != "identification"} == off


def test_lina_projection_keeps_codes_and_drops_consulted_values(make_client: Factory,
                                                                net: Net) -> None:
    body = post(make_client(identification_evidence_enabled=True), "LINK",
                "https://www.google.com.br/")
    facts = project("ENTITY_VERIFICATION", body)["facts"]
    [entity] = facts["entities"]
    assert entity["registry"]["state"] == "NOT_RECOGNIZED"
    assert entity["identification"]["holder"] == {"kind": "LEGAL_ENTITY"}
    text = json.dumps(facts)
    for forbidden in ("google.com.br", "06990590000123", "Google Brasil"):
        assert forbidden not in text


def test_invalid_requests_are_rejected_without_echo(make_client: Factory, net: Net) -> None:
    client = make_client()
    for payload in ({"kind": "IMAGE", "value": "x"}, {"kind": "LINK"},
                    {"kind": "LINK", "value": "x", "extra": "<script>"}):
        response = client.post(ENTITIES, json=payload)
        assert response.status_code == 422 and "<script>" not in response.text
    rejected = post(client, "LINK", "http://glina.example")
    assert (rejected["rejected"], rejected["entities"]) == ("UNSUPPORTED_SCHEME", [])


# ---------------------------------------------------------------- rota principal do frontend

VERIFICATIONS = "/api/v1/verifications"


def verify(client: TestClient, input_type: str, value: str, **extra: Any) -> dict[str, Any]:
    response = client.post(VERIFICATIONS, json={"input_type": input_type, "value": value,
                                                **extra})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_main_route_returns_dynamic_evidence_for_a_site(make_client: Factory, net: Net) -> None:
    body = verify(make_client(identification_evidence_enabled=True), "URL_ORIGIN",
                  "https://www.google.com.br/")
    assert (body["state"], body["reason_codes"]) == ("NOT_RECOGNIZED", ["NO_MATCH"])
    ident = body["identification"]
    assert ident["domain"] == {"host": "www.google.com.br", "registrable": "google.com.br",
                               "subdomain": True, "suffix": "com.br",
                               "restricted_category": None, "private_suffix": False}
    assert ident["domain_identification"] == "HOLDER_IDENTIFIED"
    assert ident["holder"]["cnpj"] == "06990590000123"
    assert ident["findings"] == ["IDENTIFIED"]
    assert "não equivale a canal oficial" in ident["notice"]
    sources = {e["source"]: e for e in ident["evidence"]}
    assert set(sources) >= {"RDAP", "DNS", "OFFICIAL_BASE"}
    assert all(e["queried_at"] and e["outcome"] for e in ident["evidence"])
    # Base CVM/BCB (ODbL) desligada por padrão (B-3): aparece como fonte desligada.
    assert sources["OFFICIAL_BASE"]["outcome"] == "DISABLED"
    # DNSSEC é só a indicação AD do resolvedor; nunca "validado" pela VERITY.
    dns = sources["DNS"]["dns"]
    assert dns["dnssec_resolver_ad"] is False and dns["dnssec_scope"] == "RESOLVER_INDICATION_ONLY"
    assert "dnssec_validated" not in json.dumps(body)


def test_main_route_registered_channel_keeps_its_verdict(make_client: Factory,
                                                         net: Net) -> None:
    body = verify(make_client(identification_evidence_enabled=True), "DOMAIN", "glina.example")
    assert body["state"] == "RECOGNIZED"
    assert "REGISTERED" in body["identification"]["findings"]


def test_email_is_analysed_by_its_domain_only(make_client: Factory, net: Net) -> None:
    body = verify(make_client(identification_evidence_enabled=True), "EMAIL",
                  "joao.silva@google.com.br")
    assert body["identification"]["domain"]["registrable"] == "google.com.br"
    assert not [u for u in net.urls if "joao" in u]


def test_phone_and_reference_code_stay_local(make_client: Factory, net: Net) -> None:
    client = make_client(identification_evidence_enabled=True)
    phone = verify(client, "PHONE_TEST", "+5511999990000")
    code = verify(client, "INSTITUTION_REFERENCE_CODE", "GLN202611")
    assert phone["state"] == code["state"] == "RECOGNIZED"
    assert "identification" not in phone and "identification" not in code
    assert net.urls == []


def test_wallet_gets_evm_evidence_without_a_registry_verdict(make_client: Factory,
                                                             net: Net) -> None:
    body = verify(make_client(identification_evidence_enabled=True), "WALLET",
                  "0x" + "ab" * 20, chain_id=1)
    # Endereço sem checksum EIP-55: o veredito recusa; as evidências públicas continuam.
    assert (body["state"], body["reason_codes"]) == ("UNABLE_TO_CONFIRM",
                                                    ["ADDRESS_CHECKSUM_INVALID"])
    ident = body["identification"]
    assert ident["evm"] == {"value": "0x" + "ab" * 20}
    # Sem RPC configurado nesta aplicação de teste: a fonte aparece desligada, sem inferência.
    assert [e["outcome"] for e in ident["evidence"]] == ["DISABLED"]
    assert "INCONCLUSIVE" in ident["findings"] and net.urls == []


def test_message_items_get_evidence_without_sending_the_text(make_client: Factory,
                                                             net: Net) -> None:
    client = make_client(identification_evidence_enabled=True)
    text = "Fulano, seu acesso vence hoje: https://www.google.com.br/login ou ligue +5511999990000"
    body = client.post(f"{VERIFICATIONS}/message", json={"text": text}).json()
    by_type = {item["input_type"]: item for item in body["items"]}
    assert by_type["URL_ORIGIN"]["identification"]["domain_identification"] == \
        "HOLDER_IDENTIFIED"
    assert "identification" not in by_type["PHONE_TEST"]
    sent = " ".join(net.urls)
    assert "Fulano" not in sent and "vence" not in sent and "5511999990000" not in sent


def test_unavailable_sources_keep_the_main_verdict(make_client: Factory, net: Net) -> None:
    net.fail = True
    body = verify(make_client(identification_evidence_enabled=True), "DOMAIN", "google.com.br")
    assert body["state"] == "NOT_RECOGNIZED"
    assert body["identification"]["completeness"] == "PARTIAL"
    assert body["identification"]["findings"] == ["INCONCLUSIVE"]


@pytest.mark.parametrize("payload", [
    {"input_type": "WALLET", "value": "0x" + "ab" * 20, "chain_id": 0},
    {"input_type": "WALLET", "value": "0x" + "ab" * 20, "chain_id": "1"},
])
def test_invalid_chain_ids_are_rejected(make_client: Factory, net: Net,
                                        payload: dict[str, Any]) -> None:
    assert make_client().post(VERIFICATIONS, json=payload).status_code == 422


@pytest.mark.parametrize(("deadline", "timeout"), [(9.5, 2.5), (7.5, 3.5), (0.5, 2.5)])
def test_deadline_settings_are_bounded(deadline: float, timeout: float) -> None:
    with pytest.raises(ValueError):
        Settings(app_env="test", identification_deadline_seconds=deadline,
                 identification_source_timeout_seconds=timeout)


def test_official_base_is_consulted_only_when_explicitly_enabled(make_client: Factory,
                                                                 net: Net) -> None:
    on = verify(make_client(identification_evidence_enabled=True,
                            regulatory_corroboration_enabled=True), "DOMAIN", "google.com.br")
    [official] = [e for e in on["identification"]["evidence"] if e["source"] == "OFFICIAL_BASE"]
    assert official["outcome"] != "DISABLED"  # base local vazia neste teste
    assert not [u for u in net.urls if "cvm" in u or "bcb" in u]  # consulta só local


WALLET_TEXT = "Envie para 0x" + "ab" * 20 + " ainda hoje e acesse https://www.google.com.br/"


def test_message_wallet_without_network_is_not_queried(make_client: Factory, net: Net) -> None:
    client = make_client(identification_evidence_enabled=True)
    body = client.post(f"{VERIFICATIONS}/message", json={"text": WALLET_TEXT}).json()
    by_type = {item["input_type"]: item for item in body["items"]}
    wallet = by_type["WALLET"]
    assert wallet["evidence_limitation"] == "WALLET_NETWORK_NOT_SELECTED"
    assert "identification" not in wallet
    assert "evidence_limitation" not in by_type["URL_ORIGIN"]  # campo omitido quando nulo
    assert not [u for u in net.urls if "ab" * 20 in u]


def test_message_wallet_with_network_uses_the_wallet_adapter(make_client: Factory,
                                                             net: Net) -> None:
    client = make_client(identification_evidence_enabled=True)
    response = client.post(f"{VERIFICATIONS}/message",
                           json={"text": WALLET_TEXT, "chain_id": 1})
    assert response.status_code == 200, response.text
    wallet = {item["input_type"]: item for item in response.json()["items"]}["WALLET"]
    assert "evidence_limitation" not in wallet
    ident = wallet["identification"]
    assert ident["evm"] == {"value": "0x" + "ab" * 20}
    # Sem RPC configurado nesta aplicação de teste: a fonte EVM aparece desligada.
    assert [e["outcome"] for e in ident["evidence"]] == ["DISABLED"]
    assert not [u for u in net.urls if "ab" * 20 in u]


@pytest.mark.parametrize("chain_id", [0, "1", 2**33])
def test_message_chain_id_is_validated(make_client: Factory, net: Net, chain_id: Any) -> None:
    response = make_client().post(f"{VERIFICATIONS}/message",
                                  json={"text": WALLET_TEXT, "chain_id": chain_id})
    assert response.status_code == 422


def test_route_projection_for_lina_drops_domain_and_wallet(make_client: Factory,
                                                           net: Net) -> None:
    client = make_client(identification_evidence_enabled=True)
    body = client.post(f"{VERIFICATIONS}/message", json={"text": WALLET_TEXT}).json()
    facts = project("MESSAGE_VERIFICATION", body)["facts"]
    text = json.dumps(facts)
    assert "google.com.br" not in text and "ab" * 20 not in text and "Envie" not in text
    by_type = {item["input_type"]: item for item in facts["items"]}
    assert by_type["URL_ORIGIN"]["identification"]["domain_identification"] == \
        "HOLDER_IDENTIFIED"
    assert by_type["WALLET"]["evidence_limitation"] == "WALLET_NETWORK_NOT_SELECTED"


def test_lina_never_receives_consulted_values_or_personal_data(make_client: Factory,
                                                               net: Net) -> None:
    client = make_client(identification_evidence_enabled=True)
    text = ("Oi Maria Souza, CPF 123.456.789-09. Pague para 0x" + "ab" * 20 +
            " ou fale com joao.silva@google.com.br ou +5511999990000, site "
            "https://www.google.com.br/login")
    message = client.post(f"{VERIFICATIONS}/message", json={"text": text, "chain_id": 1}).json()
    single = verify(client, "EMAIL", "joao.silva@google.com.br")
    for kind, body in (("MESSAGE_VERIFICATION", message), ("VERIFICATION", single)):
        projected = json.dumps(project(kind, body)["facts"])
        for forbidden in ("google.com.br", "www.", "joao", "ab" * 20, "5511999990000",
                          "Maria", "123.456.789", "Pague", "06990590000123", "Google Brasil",
                          "rdap.registro.br", "cloudflare"):
            assert forbidden not in projected, (kind, forbidden)


def test_private_psl_suffix_is_never_sent_to_rdap(make_client: Factory, net: Net) -> None:
    # D-06: em github.io o titular do registro de domínio é a plataforma, não o endereço.
    body = verify(make_client(identification_evidence_enabled=True), "DOMAIN",
                  "bancoexemplo.github.io")
    ident = body["identification"]
    assert ident["domain"]["registrable"] == "bancoexemplo.github.io"
    assert ident["domain"]["private_suffix"] is True
    [rdap] = [e for e in ident["evidence"] if e["source"] == "RDAP"]
    assert rdap["outcome"] == "NOT_APPLICABLE"
    assert ident["domain_identification"] == "NOT_REQUESTED"
    assert not [u for u in net.urls if "rdap" in u or "iana" in u]
