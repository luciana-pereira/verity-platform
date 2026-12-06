"""Adaptadores gratuitos do roteador (ADR-0029, ADR-0030, ADR-0033), com respostas gravadas.

Nenhum teste abre rede: o GET restrito é substituído por um falso que registra os hosts
permitidos e as URLs pedidas. O RDAP de `google.com.br` e o bootstrap da IANA são respostas
reais gravadas em 2026-12-04 e reduzidas (`tests/fixtures/identification`). As respostas de
pessoa física e de DNS são sintéticas, no formato documentado, e rotuladas assim.
"""

import json
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.support import BACKEND_DIR
from verity.transaction_intelligence.application.chain_types import (
    ChainReadError,
    ContractState,
    EndpointRole,
    ReadFailure,
)
from verity.trust.domain.correlation import EvidenceOutcome, HolderKind, SourceKind
from verity.trust.infrastructure.identification.doh import DohAdapter
from verity.trust.infrastructure.identification.evm_evidence import EvmEvidenceAdapter
from verity.trust.infrastructure.identification.rdap import (
    RdapAdapter,
    holder_from,
    parse_bootstrap,
)
from verity.trust.infrastructure.identification.threat_feed import LocalThreatFeed
from verity.trust.infrastructure.regulatory.egress import (
    EgressClient,
    EgressCode,
    EgressError,
    HttpResponse,
)

FIXTURES = BACKEND_DIR / "tests" / "fixtures" / "identification"
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
BOOTSTRAP = (FIXTURES / "iana_rdap_bootstrap.json").read_bytes()
GOOGLE = (FIXTURES / "rdap_registro_br_google_com_br.json").read_bytes()
# Sintético, formato RFC 9083: titular pessoa física (nunca use dados reais de pessoa).
PERSON = json.dumps({"objectClassName": "domain", "ldhName": "fulano.com.br",
                     "status": ["active"], "entities": [{
                         "roles": ["registrant"],
                         "publicIds": [{"type": "cpf", "identifier": "123.456.789-09"}],
                         "vcardArray": ["vcard", [["fn", {}, "text", "Fulano de Tal"]]]}]}).encode()


class FakeNet:
    """GET restrito falso: resposta por URL; registra hosts permitidos e URLs."""

    def __init__(self, responses: Mapping[str, HttpResponse | EgressError]) -> None:
        self.responses = responses
        self.allowed: list[frozenset[str]] = []
        self.urls: list[str] = []

    def factory(self, allowed: frozenset[str], timeout_s: float,
                max_bytes: int) -> Callable[[str, dict[str, str]], HttpResponse]:
        self.allowed.append(allowed)

        def get(url: str, headers: dict[str, str]) -> HttpResponse:
            self.urls.append(url)
            answer = self.responses.get(url, EgressError(EgressCode.UNAVAILABLE))
            if isinstance(answer, EgressError):
                raise answer
            return answer
        return get


def ok(body: bytes) -> HttpResponse:
    return HttpResponse(200, {}, body)


def rdap(responses: dict[str, HttpResponse | EgressError]) -> tuple[RdapAdapter, FakeNet]:
    net = FakeNet({"https://data.iana.org/rdap/dns.json": ok(BOOTSTRAP), **responses})
    return RdapAdapter(lambda: NOW, client_factory=net.factory), net


# ---------------------------------------------------------------- RDAP


def test_rdap_identifies_a_legal_entity_holder_from_the_recorded_response() -> None:
    adapter, net = rdap({"https://rdap.registro.br/domain/google.com.br": ok(GOOGLE)})
    item = adapter.lookup("google.com.br", 2.0)
    assert (item.source, item.source_name, item.outcome) == (
        SourceKind.RDAP, "rdap.registro.br", EvidenceOutcome.OK)
    assert item.rdap is not None
    assert item.rdap.holder.kind is HolderKind.LEGAL_ENTITY
    assert (item.rdap.holder.name, item.rdap.holder.cnpj) == (
        "Google Brasil Internet Ltda", "06990590000123")
    assert item.rdap.registered_at == datetime(1999, 5, 19, 0, 6, 55, tzinfo=UTC)
    assert item.rdap.nameserver_count == 4 and item.rdap.dnssec_signed is False
    # Allowlist por chamada: só a IANA para o bootstrap, só o servidor do TLD para a consulta.
    assert net.allowed == [frozenset({"data.iana.org"}), frozenset({"rdap.registro.br"})]
    assert net.urls[-1] == "https://rdap.registro.br/domain/google.com.br"


def test_rdap_discards_natural_person_data_before_anything_else() -> None:
    adapter, _ = rdap({"https://rdap.registro.br/domain/fulano.com.br": ok(PERSON)})
    item = adapter.lookup("fulano.com.br", 2.0)
    assert item.rdap is not None
    assert item.rdap.holder.kind is HolderKind.NATURAL_PERSON_WITHHELD
    assert item.rdap.holder.name is None and item.rdap.holder.cnpj is None
    assert "Fulano" not in repr(item) and "123.456.789" not in repr(item)


def test_holder_without_document_is_undisclosed_and_nameless() -> None:
    holder = holder_from([{"roles": ["registrant"],
                           "vcardArray": ["vcard", [["fn", {}, "text", "Maria Silva"]]]}])
    assert (holder.kind, holder.name) == (HolderKind.UNDISCLOSED, None)
    invalid = holder_from([{"roles": ["registrant"],
                            "publicIds": [{"type": "cnpj", "identifier": "11.111.111/1111-11"}]}])
    assert invalid.kind is HolderKind.UNDISCLOSED


@pytest.mark.parametrize(("answer", "outcome"), [
    (EgressError(EgressCode.HTTP_ERROR, 404), EvidenceOutcome.NOT_FOUND),
    (EgressError(EgressCode.HTTP_ERROR, 429), EvidenceOutcome.RATE_LIMITED),
    (EgressError(EgressCode.ADDRESS_NOT_PUBLIC), EvidenceOutcome.UNAVAILABLE),
    (ok(b"not json"), EvidenceOutcome.INVALID),
])
def test_rdap_failures_are_classified(answer: HttpResponse | EgressError,
                                      outcome: EvidenceOutcome) -> None:
    adapter, _ = rdap({"https://rdap.registro.br/domain/x.com.br": answer})
    assert adapter.lookup("x.com.br", 2.0).outcome is outcome


def test_tld_without_rdap_server_and_bootstrap_failure() -> None:
    adapter, _ = rdap({})
    assert adapter.lookup("exemplo.zz", 2.0).outcome is EvidenceOutcome.NOT_FOUND
    broken = RdapAdapter(lambda: NOW, client_factory=FakeNet({}).factory)
    assert broken.lookup("google.com.br", 2.0).outcome is EvidenceOutcome.UNAVAILABLE


def test_bootstrap_entries_that_could_be_ssrf_targets_are_ignored() -> None:
    data = json.dumps({"services": [
        [["aa"], ["http://rdap.aa/"]], [["bb"], ["https://10.0.0.1/"]],
        [["cc"], ["https://rdap.cc:8443/"]], [["dd"], ["https://user:pw@rdap.dd/"]],
        [["ee"], ["https://rdap.ee/?x=1"]], [["ff"], ["https://rdap.ff/v1"]],
    ]}).encode()
    assert parse_bootstrap(data) == {"ff": "https://rdap.ff/v1/"}


def test_the_real_egress_client_refuses_private_addresses_for_rdap() -> None:
    def factory(allowed: frozenset[str], timeout_s: float,
                max_bytes: int) -> Callable[[str, dict[str, str]], HttpResponse]:
        def no_connection(host: str, address: str, timeout: float) -> Any:
            raise AssertionError("nenhuma conexão para endereço privado")
        client = EgressClient(allowed_hosts=allowed, resolver=lambda h, p: ["10.1.2.3"],
                              connection_factory=no_connection)
        return client.get
    adapter = RdapAdapter(lambda: NOW, client_factory=factory)
    assert adapter.lookup("google.com.br", 2.0).outcome is EvidenceOutcome.UNAVAILABLE


# ---------------------------------------------------------------- DNS sobre HTTPS


def dns(answers: dict[str, list[dict[str, Any]]], status: int = 0) -> dict[str, HttpResponse]:
    base = "https://cloudflare-dns.com/dns-query?name="
    responses = {}
    for name, rtype in (("x.com.br", "NS"), ("x.com.br", "A"), ("x.com.br", "MX"),
                        ("x.com.br", "TXT"), ("_dmarc.x.com.br", "TXT")):
        body = {"Status": status, "AD": True,
                "Answer": answers.get(f"{name}/{rtype}", [])}  # formato JSON documentado
        responses[f"{base}{name}&type={rtype}"] = ok(json.dumps(body).encode())
    return responses


def test_doh_returns_only_facts_and_asks_only_the_fixed_resolver() -> None:
    net = FakeNet(dns({"x.com.br/NS": [{"type": 2, "data": "ns1.x.com.br."}],
                       "x.com.br/A": [{"type": 1, "data": "203.0.113.7"}],
                       "x.com.br/MX": [{"type": 15, "data": "10 mx.x.com.br."}],
                       "x.com.br/TXT": [{"type": 16, "data": "\"v=spf1 -all\""}],
                       "_dmarc.x.com.br/TXT": [{"type": 16, "data": "\"v=DMARC1; p=reject\""}]}))
    item = DohAdapter(lambda: NOW, client_factory=net.factory).inspect("x.com.br", 2.0)
    assert item.outcome is EvidenceOutcome.OK and item.dns is not None
    assert (item.dns.resolves, item.dns.has_mx, item.dns.has_spf, item.dns.has_dmarc) == (
        True, True, True, True)
    assert "203.0.113.7" not in repr(item)  # endereços não são guardados
    assert set(net.allowed) == {frozenset({"cloudflare-dns.com"})}


def test_doh_nxdomain_and_failures() -> None:
    net = FakeNet(dns({}, status=3))
    item = DohAdapter(lambda: NOW, client_factory=net.factory).inspect("x.com.br", 2.0)
    assert item.dns is not None and item.dns.resolves is False and len(net.urls) == 1
    down = DohAdapter(lambda: NOW, client_factory=FakeNet({}).factory).inspect("x.com.br", 2.0)
    assert down.outcome is EvidenceOutcome.UNAVAILABLE


# ---------------------------------------------------------------- feed local


def test_local_feed_matches_registrable_domains_and_reloads(tmp_path: Path) -> None:
    path = tmp_path / "feed.txt"
    path.write_text("# feed comunitário\nhttps://login.golpe-exemplo.com.br/x\nmal.example\n")
    feed = LocalThreatFeed(path, lambda: NOW)
    assert feed.check("golpe-exemplo.com.br").feed_listed is True
    assert feed.check("google.com.br").feed_listed is False
    path.write_text("google.com.br\n")
    import os
    os.utime(path, (1, 2))
    assert feed.check("google.com.br").feed_listed is True
    missing = LocalThreatFeed(tmp_path / "nao-existe.txt", lambda: NOW).check("google.com.br")
    assert (missing.outcome, missing.feed_listed) == (EvidenceOutcome.UNAVAILABLE, None)


def test_stale_feed_is_unavailable_never_not_listed(tmp_path: Path) -> None:
    path = tmp_path / "feed.txt"
    path.write_text("golpe-exemplo.com.br\n")
    mtime = path.stat().st_mtime
    fresh = LocalThreatFeed(path, lambda: NOW, max_age_s=3600, wall_clock=lambda: mtime + 60)
    assert fresh.check("golpe-exemplo.com.br").feed_listed is True
    stale = LocalThreatFeed(path, lambda: NOW, max_age_s=3600,
                            wall_clock=lambda: mtime + 3601)
    for domain in ("golpe-exemplo.com.br", "google.com.br"):
        item = stale.check(domain)
        assert (item.outcome, item.feed_listed) == (EvidenceOutcome.UNAVAILABLE, None)


# ---------------------------------------------------------------- EVM


class FakeReader:
    def __init__(self, code: bytes = b"\x60\x80", fail: ReadFailure | None = None) -> None:
        self.code, self.fail = code, fail

    def availability(self, chain_id: int) -> Any:
        raise AssertionError

    def configuration(self, chain_id: int) -> Any:
        raise AssertionError

    def read_transaction(self, chain_id: int, tx_hash: bytes) -> Any:
        if self.fail:
            raise ChainReadError(self.fail)
        return None

    def read_contract_state(self, chain_id: int, address: bytes, slots: tuple[bytes, ...],
                            budget_ms: int) -> ContractState:
        if self.fail:
            raise ChainReadError(self.fail)
        return ContractState(address, self.code, (), EndpointRole.PRIMARY)


def test_evm_evidence_uses_the_existing_read_port() -> None:
    adapter = EvmEvidenceAdapter(FakeReader(), None, lambda: NOW)
    [item] = adapter.address(1, "0x" + "ab" * 20, 2.0)
    assert item.outcome is EvidenceOutcome.OK and item.evm is not None and item.evm.has_code
    [missing] = adapter.transaction(1, "0x" + "cd" * 32, 2.0)
    assert missing.outcome is EvidenceOutcome.NOT_FOUND
    [off] = EvmEvidenceAdapter(FakeReader(fail=ReadFailure.NOT_CONFIGURED), None,
                               lambda: NOW).address(1, "0x" + "ab" * 20, 2.0)
    assert off.outcome is EvidenceOutcome.DISABLED


@pytest.mark.parametrize(("tx_overrides", "receipt", "expected"), [
    ({}, "default", "SUCCESS"),
    ({}, {"status": "0x0"}, "REVERTED"),
    ({"blockNumber": None, "blockHash": None}, None, "PENDING"),
    ({}, None, "RECEIPT_UNAVAILABLE"),
    ({}, {"status": None, "root": "0x" + "11" * 32}, "STATUS_NOT_REPORTED"),
])
def test_evm_evidence_status_never_presumes_what_the_network_did_not_report(
        tx_overrides: dict[str, Any], receipt: Any, expected: str) -> None:
    from tests.unit.transaction_intelligence.fake_rpc import (
        TX_HASH,
        FakeNode,
        Router,
        default_receipt,
        default_tx,
    )
    from verity.transaction_intelligence.infrastructure.evm_rpc import build_chain_reader

    node = FakeNode(tx=default_tx(**tx_overrides))
    if receipt is None:
        node.receipt = None  # type: ignore[assignment]
    elif receipt != "default":
        node.receipt = default_receipt(**receipt)
    reader = build_chain_reader({"ETHEREUM": ("https://rpc.example", None)},
                                frozenset({"rpc.example"}), Router({"rpc.example": node}),
                                lambda: 0)
    [item] = EvmEvidenceAdapter(reader, None, lambda: NOW).transaction(1, TX_HASH, 2.0)
    assert item.outcome is EvidenceOutcome.OK and item.evm is not None
    assert item.evm.tx_status == expected
