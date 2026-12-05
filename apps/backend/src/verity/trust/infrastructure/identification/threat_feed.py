"""Feed comunitário de ameaça, local (ADR-0033).

A operação baixa o feed (por exemplo, a lista comunitária do OpenPhish ou do URLhaus) para um
arquivo fora do repositório e informa o caminho em `THREAT_FEED_PATH`. A VERITY só lê o
arquivo: nenhuma consulta sai por pedido. Uma URL ou domínio por linha; `#` comenta.
Sem arquivo, a fonte fica indisponível; nunca vira "não listado".
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

from verity.trust.domain.correlation import EvidenceItem, EvidenceOutcome, SourceKind
from verity.trust.domain.registrable import registrable_domain

MAX_FEED_BYTES: Final = 32 * 1024 * 1024


def _host(line: str) -> str | None:
    text = line.strip().lower()
    if not text or text.startswith("#"):
        return None
    if "://" in text:
        text = urlsplit(text).hostname or ""
    return text.split("/", 1)[0].split(":", 1)[0].rstrip(".") or None


class LocalThreatFeed:
    """Implementa `ThreatFeedPort`. Recarrega quando o arquivo muda."""

    def __init__(self, path: Path, clock: Callable[[], datetime],
                 monotonic: Callable[[], float] = time.monotonic,
                 max_age_s: int | None = None,
                 wall_clock: Callable[[], float] = time.time) -> None:
        self._path = path
        self._max_age_s = max_age_s
        self._wall_clock = wall_clock
        self._clock = clock
        self._monotonic = monotonic
        self._mtime: float | None = None
        self._domains: frozenset[str] = frozenset()
        self._lock = threading.Lock()

    def _load(self) -> frozenset[str] | None:
        try:
            stat = self._path.stat()
        except OSError:
            return None
        if self._max_age_s is not None and self._wall_clock() - stat.st_mtime > self._max_age_s:
            return None  # feed vencido: indisponível, nunca "não listado"
        with self._lock:
            if self._mtime == stat.st_mtime:
                return self._domains
            if stat.st_size > MAX_FEED_BYTES:
                return None
            domains = set()
            for line in self._path.read_text("utf-8", errors="replace").splitlines():
                host = _host(line)
                parts = None if host is None else registrable_domain(host)
                if parts is not None:
                    domains.add(parts.registrable)
            self._domains, self._mtime = frozenset(domains), stat.st_mtime
            return self._domains

    def check(self, registrable: str) -> EvidenceItem:
        started = self._monotonic()
        domains = self._load()
        outcome = EvidenceOutcome.UNAVAILABLE if domains is None else EvidenceOutcome.OK
        return EvidenceItem(SourceKind.THREAT_FEED, self._path.name, self._clock(),
                            int((self._monotonic() - started) * 1000), outcome,
                            feed_listed=None if domains is None else registrable in domains)
