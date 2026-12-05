"""DNS sobre HTTPS em resolvedor fixo (ADR-0030; ADR-0020).

A VERITY não resolve nem conecta ao domínio consultado: pergunta a um resolvedor público fixo
(`cloudflare-dns.com`, formato JSON) pelo cliente de saída restrito. Sai só o domínio
registrável. Do resultado ficam só fatos (existência, NS, MX, SPF, DMARC e a validação DNSSEC
informada pelo resolvedor); endereços IP não são guardados.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any, Final
from urllib.parse import quote

from verity.trust.domain.correlation import DnsFacts, EvidenceItem, EvidenceOutcome, SourceKind
from verity.trust.infrastructure.identification.rdap import ClientFactory, egress_factory
from verity.trust.infrastructure.regulatory.egress import EgressCode, EgressError

RESOLVER_HOST: Final = "cloudflare-dns.com"
RESOLVER_PATH: Final = "/dns-query"
MAX_DNS_BYTES: Final = 64 * 1024
_DOMAIN: Final = re.compile(r"[a-z0-9.-]{1,253}")
_TYPES: Final = {"A": 1, "NS": 2, "MX": 15, "TXT": 16, "AAAA": 28}


def _answers(payload: Any, rtype: str) -> list[str]:
    return [str(a.get("data", "")) for a in payload.get("Answer") or []
            if isinstance(a, dict) and a.get("type") == _TYPES[rtype]]


class DohAdapter:
    """Implementa `DnsEvidencePort`."""

    def __init__(self, clock: Callable[[], datetime], *,
                 client_factory: ClientFactory = egress_factory,
                 monotonic: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._factory = client_factory
        self._monotonic = monotonic

    def _query(self, name: str, rtype: str, timeout_s: float) -> Any:
        get = self._factory(frozenset({RESOLVER_HOST}), timeout_s, MAX_DNS_BYTES)
        response = get(f"https://{RESOLVER_HOST}{RESOLVER_PATH}?name={quote(name)}"
                              f"&type={rtype}", {"Accept": "application/dns-json"})
        payload = json.loads(response.body)
        if not isinstance(payload, dict) or not isinstance(payload.get("Status"), int):
            raise ValueError("dns json")
        return payload

    def inspect(self, registrable: str, timeout_s: float) -> EvidenceItem:
        started = self._monotonic()
        now = self._clock()

        def item(outcome: EvidenceOutcome, facts: DnsFacts | None = None) -> EvidenceItem:
            return EvidenceItem(SourceKind.DNS, RESOLVER_HOST, now,
                                int((self._monotonic() - started) * 1000), outcome, dns=facts)

        if not _DOMAIN.fullmatch(registrable) or "." not in registrable:
            return item(EvidenceOutcome.INVALID)
        per_query = max(0.2, timeout_s / 3)
        try:
            ns = self._query(registrable, "NS", per_query)
            if ns["Status"] == 3:  # NXDOMAIN
                return item(EvidenceOutcome.OK, DnsFacts(False, 0, False, False, False,
                                                         bool(ns.get("AD"))))
            address = self._query(registrable, "A", per_query)
            mx = self._query(registrable, "MX", per_query)
            txt = self._query(registrable, "TXT", per_query)
            dmarc = self._query("_dmarc." + registrable, "TXT", per_query)
        except EgressError as error:
            if error.code is EgressCode.HTTP_ERROR and error.status == 429:
                return item(EvidenceOutcome.RATE_LIMITED)
            return item(EvidenceOutcome.UNAVAILABLE)
        except (ValueError, TypeError, AttributeError, KeyError):
            return item(EvidenceOutcome.INVALID)
        has_address = bool(_answers(address, "A"))
        return item(EvidenceOutcome.OK, DnsFacts(
            resolves=has_address or bool(_answers(ns, "NS")),
            nameserver_count=len(_answers(ns, "NS")),
            has_mx=bool(_answers(mx, "MX")),
            has_spf=any("v=spf1" in t.lower() for t in _answers(txt, "TXT")),
            has_dmarc=any("v=dmarc1" in t.lower() for t in _answers(dmarc, "TXT")),
            dnssec_resolver_ad=bool(address.get("AD")) if "AD" in address else None))
