"""Adaptador RDAP com bootstrap da IANA (ADR-0029; ADR-0020).

- Rede só pelo cliente de saída restrito do Trust (`regulatory/egress.py`): HTTPS 443, host em
  allowlist, IP público validado e fixado a cada conexão (anti DNS rebinding), redirecionamento
  só para host também permitido, limite de tamanho.
- Allowlist: `data.iana.org` para o bootstrap e, para a consulta, só o host do servidor que o
  bootstrap validado indicou para aquele TLD. O domínio consultado é parâmetro, nunca destino.
- Sai da VERITY só o domínio registrável (D-D7).
- Pessoa física: quando o titular não tem CNPJ válido (CPF, nome de pessoa ou nada), nome e
  documento são descartados aqui, antes de qualquer cache, log ou resposta.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Final
from urllib.parse import urlsplit

from verity.trust.domain.cnpj import InvalidCnpjError, normalize_cnpj
from verity.trust.domain.correlation import (
    EvidenceItem,
    EvidenceOutcome,
    Holder,
    HolderKind,
    RdapFacts,
    SourceKind,
)
from verity.trust.infrastructure.regulatory.egress import (
    EgressClient,
    EgressCode,
    EgressError,
    HttpResponse,
)

BOOTSTRAP_URL: Final = "https://data.iana.org/rdap/dns.json"
BOOTSTRAP_HOST: Final = "data.iana.org"
BOOTSTRAP_TTL_S: Final = 86_400.0
MAX_BOOTSTRAP_BYTES: Final = 512 * 1024
MAX_RDAP_BYTES: Final = 256 * 1024
_HOSTNAME: Final = re.compile(r"(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_DOMAIN: Final = re.compile(r"[a-z0-9.-]{1,253}")
_SAFE_NAME: Final = re.compile(r"[^\x00-\x1f\x7f<>]{1,120}")


# GET restrito: (url, cabeçalhos) -> resposta. Em produção, `EgressClient.get`.
Getter = Callable[[str, dict[str, str]], HttpResponse]
# (hosts permitidos, timeout em s, limite de bytes) -> GET restrito àqueles hosts.
ClientFactory = Callable[[frozenset[str], float, int], Getter]


def egress_factory(allowed: frozenset[str], timeout_s: float, max_bytes: int) -> Getter:
    # O cliente usa `timeout` por operação e um prazo total de 2x; por isso a metade.
    return EgressClient(allowed_hosts=allowed, timeout=timeout_s / 2, max_bytes=max_bytes).get


def parse_bootstrap(data: bytes) -> dict[str, str]:
    """TLD -> URL base HTTPS. Entradas fora do formato são ignoradas, nunca usadas."""
    payload = json.loads(data)
    servers: dict[str, str] = {}
    for service in payload.get("services", []):
        if not (isinstance(service, list) and len(service) == 2):
            continue
        tlds, urls = service
        url = next((u for u in urls if isinstance(u, str) and u.startswith("https://")), None)
        if url is None:
            continue
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if (parts.port not in (None, 443) or parts.username or parts.password or parts.query
                or parts.fragment or not _HOSTNAME.fullmatch(host)):
            continue  # IP literal, porta ou credencial: nunca vira destino
        base = url if url.endswith("/") else url + "/"
        for tld in tlds:
            if isinstance(tld, str) and re.fullmatch(r"[a-z0-9-]{1,63}", tld.lower()):
                servers[tld.lower()] = base
    return servers


def _date(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _vcard_name(entity: dict[str, Any]) -> str | None:
    card = entity.get("vcardArray")
    if not (isinstance(card, list) and len(card) == 2 and isinstance(card[1], list)):
        return None
    for item in card[1]:
        if isinstance(item, list) and len(item) >= 4 and item[0] == "fn" \
                and isinstance(item[3], str) and _SAFE_NAME.fullmatch(item[3].strip()):
            return item[3].strip()
    return None


def holder_from(entities: list[Any]) -> Holder:
    """Titular PJ com CNPJ válido; qualquer outro caso descarta nome e documento."""
    for entity in entities:
        if not isinstance(entity, dict) or "registrant" not in (entity.get("roles") or []):
            continue
        for public_id in entity.get("publicIds") or []:
            if not isinstance(public_id, dict):
                continue
            kind = str(public_id.get("type", "")).lower()
            if kind == "cnpj":
                try:
                    cnpj = normalize_cnpj(str(public_id.get("identifier", ""))).full
                except InvalidCnpjError:
                    return Holder(HolderKind.UNDISCLOSED)
                return Holder(HolderKind.LEGAL_ENTITY, _vcard_name(entity), cnpj)
            if kind == "cpf":
                return Holder(HolderKind.NATURAL_PERSON_WITHHELD)
        # Sem documento: pode ser pessoa física; o nome nunca é usado.
        return Holder(HolderKind.UNDISCLOSED)
    return Holder(HolderKind.UNDISCLOSED)


def parse_domain(data: bytes) -> RdapFacts:
    payload = json.loads(data)
    if not isinstance(payload, dict) or payload.get("objectClassName") not in (None, "domain"):
        raise ValueError("not a domain object")
    events = {str(e.get("eventAction")): _date(e.get("eventDate"))
              for e in payload.get("events") or [] if isinstance(e, dict)}
    entities = [e for e in payload.get("entities") or [] if isinstance(e, dict)]
    registrar = next((_vcard_name(e) for e in entities if "registrar" in (e.get("roles") or [])),
                     None)
    status = payload.get("status")
    secure = payload.get("secureDNS")
    return RdapFacts(
        status_active=None if not isinstance(status, list) else "active" in status,
        holder=holder_from(entities),
        registered_at=events.get("registration"), expires_at=events.get("expiration"),
        registrar=registrar,
        nameserver_count=len([n for n in payload.get("nameservers") or []
                              if isinstance(n, dict)]),
        dnssec_signed=secure.get("delegationSigned") if isinstance(secure, dict)
        and isinstance(secure.get("delegationSigned"), bool) else None)


class RdapAdapter:
    """Implementa `DomainRegistrationPort`."""

    def __init__(self, clock: Callable[[], datetime], *,
                 client_factory: ClientFactory = egress_factory,
                 monotonic: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._factory = client_factory
        self._monotonic = monotonic
        self._servers: dict[str, str] | None = None
        self._loaded_at = 0.0
        self._lock = threading.Lock()

    def _bootstrap(self, timeout_s: float) -> dict[str, str]:
        with self._lock:
            if self._servers is not None and \
                    self._monotonic() - self._loaded_at < BOOTSTRAP_TTL_S:
                return self._servers
        get = self._factory(frozenset({BOOTSTRAP_HOST}), timeout_s, MAX_BOOTSTRAP_BYTES)
        servers = parse_bootstrap(get(BOOTSTRAP_URL, {"Accept": "application/json"}).body)
        with self._lock:
            self._servers, self._loaded_at = servers, self._monotonic()
        return servers

    def lookup(self, registrable: str, timeout_s: float) -> EvidenceItem:
        started = self._monotonic()
        now = self._clock()

        def item(outcome: EvidenceOutcome, name: str, facts: RdapFacts | None = None
                 ) -> EvidenceItem:
            return EvidenceItem(SourceKind.RDAP, name, now,
                                int((self._monotonic() - started) * 1000), outcome, rdap=facts)

        if not _DOMAIN.fullmatch(registrable) or "." not in registrable:
            return item(EvidenceOutcome.INVALID, BOOTSTRAP_HOST)
        try:
            servers = self._bootstrap(timeout_s)
        except (EgressError, ValueError):
            return item(EvidenceOutcome.UNAVAILABLE, BOOTSTRAP_HOST)
        base = servers.get(registrable.rsplit(".", 1)[1])
        if base is None:
            return item(EvidenceOutcome.NOT_FOUND, BOOTSTRAP_HOST)  # TLD sem RDAP
        host = (urlsplit(base).hostname or "").lower()
        get = self._factory(frozenset({host}), timeout_s, MAX_RDAP_BYTES)
        try:
            response = get(base + "domain/" + registrable, {"Accept": "application/rdap+json"})
            return item(EvidenceOutcome.OK, host, parse_domain(response.body))
        except EgressError as error:
            if error.code is EgressCode.HTTP_ERROR and error.status == 404:
                return item(EvidenceOutcome.NOT_FOUND, host)
            if error.code is EgressCode.HTTP_ERROR and error.status == 429:
                return item(EvidenceOutcome.RATE_LIMITED, host)
            return item(EvidenceOutcome.UNAVAILABLE, host)
        except (ValueError, TypeError, AttributeError):
            return item(EvidenceOutcome.INVALID, host)
