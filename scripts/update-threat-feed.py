#!/usr/bin/env python3
"""Atualização operacional do feed local de ameaça (ADR-0033). Fora do fluxo HTTP da VERITY.

Uso pela operação, nunca durante um pedido de usuário:

    # baixar de uma URL de feed (por exemplo, a exportação de texto do URLhaus)
    THREAT_FEED_AUTH_KEY=... python3 scripts/update-threat-feed.py \
        --url https://exemplo-do-feed/texto --dest /var/lib/verity/threat-feed.txt

    # instalar um arquivo já baixado por outro meio (sem rede)
    python3 scripts/update-threat-feed.py --from-file feed.txt \
        --dest /var/lib/verity/threat-feed.txt

    # só conferir o arquivo instalado (tamanho, formato, manifesto e idade)
    python3 scripts/update-threat-feed.py --check --dest /var/lib/verity/threat-feed.txt

A chave de acesso, quando o provedor exige, vem só da variável `THREAT_FEED_AUTH_KEY` e vai no
cabeçalho `Auth-Key`. Ela nunca é aceita por argumento (nem dentro da URL), nunca é escrita em
log, manifesto ou mensagem de erro. A API do serviço web não lê essa variável.

Termos: a API comunitária da abuse.ch (URLhaus) é gratuita sob política de uso justo; uso
comercial ou com fins lucrativos pode exigir assinatura específica, e os termos da abuse.ch
vedam uso comercial do conteúdo sem licença. Este script não presume autorização: confirme os
termos aplicáveis antes de usar.

Validações antes da troca: tamanho máximo, uma URL, domínio ou IP por linha,
proporção mínima de linhas válidas, número mínimo de entradas e SHA-256 esperado (opcional). A
troca é atômica (`os.replace`) e grava `<dest>.manifest.json` com hash, tamanho, contagem e
horário. Arquivo reprovado nunca substitui o anterior.

Só biblioteca padrão; sem dependência nova.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import re
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

MAX_FEED_BYTES = 32 * 1024 * 1024  # mesmo teto de LocalThreatFeed
DEFAULT_MIN_ENTRIES = 1
MIN_VALID_RATIO = 0.95
DEFAULT_MAX_AGE_HOURS = 48
TIMEOUT_S = 30
AUTH_ENV = "THREAT_FEED_AUTH_KEY"
_HOST = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}$")

Fetch = Callable[[str, dict[str, str]], bytes]


class FeedError(Exception):
    """Falha de validação ou obtenção; a mensagem nunca contém a chave nem o conteúdo."""


@dataclass(frozen=True)
class FeedStats:
    entries: int
    invalid: int
    sha256: str
    size: int


def _host(line: str) -> str | None:
    text = line.strip().lower()
    if "://" in text:
        parts = urlsplit(text)
        if parts.scheme not in ("http", "https"):
            return None
        text = parts.hostname or ""
    return text.split("/", 1)[0].split(":", 1)[0].rstrip(".") or None


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def validate(data: bytes, min_entries: int = DEFAULT_MIN_ENTRIES,
             expected_sha256: str | None = None) -> FeedStats:
    if len(data) > MAX_FEED_BYTES:
        raise FeedError(f"FEED_TOO_LARGE: {len(data)} bytes > {MAX_FEED_BYTES}")
    digest = hashlib.sha256(data).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256.lower():
        raise FeedError("FEED_HASH_MISMATCH")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise FeedError("FEED_NOT_UTF8") from error
    entries = invalid = 0
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        host = _host(stripped)
        if host is not None and (_HOST.fullmatch(host) or _is_ip(host)):
            entries += 1  # IP é linha válida do feed; a VERITY só usa os domínios
        else:
            invalid += 1
    if entries < min_entries:
        raise FeedError(f"FEED_TOO_FEW_ENTRIES: {entries} < {min_entries}")
    if entries / (entries + invalid) < MIN_VALID_RATIO:
        raise FeedError(f"FEED_FORMAT_INVALID: {invalid} linhas fora do formato")
    return FeedStats(entries, invalid, digest, len(data))


def _http_fetch(url: str, headers: dict[str, str]) -> bytes:
    if urlsplit(url).scheme != "https":
        raise FeedError("FEED_URL_NOT_HTTPS")
    request = urllib.request.Request(url, headers=headers)  # noqa: S310 (HTTPS conferido acima)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:  # noqa: S310
            data: bytes = response.read(MAX_FEED_BYTES + 1)
    except OSError as error:
        # Só o tipo do erro: a mensagem poderia ecoar cabeçalhos ou a URL com parâmetros.
        raise FeedError(f"FEED_FETCH_FAILED: {type(error).__name__}") from None
    return data


def manifest_path(dest: Path) -> Path:
    return dest.with_name(dest.name + ".manifest.json")


def install(data: bytes, dest: Path, source: str, stats: FeedStats,
            now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
    """Grava em arquivo temporário no mesmo diretório e troca de forma atômica."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    manifest = {"source": source, "sha256": stats.sha256, "size": stats.size,
                "entries": stats.entries, "invalid_lines": stats.invalid,
                "installed_at": now().isoformat().replace("+00:00", "Z")}
    for target, payload in ((dest, data),
                            (manifest_path(dest), json.dumps(manifest, indent=2).encode())):
        fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=f".{target.name}.")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, target)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


def check(dest: Path, max_age_hours: int,
          wall_clock: Callable[[], float] = time.time) -> FeedStats:
    """Confere o arquivo instalado contra o manifesto e a idade máxima."""
    try:
        data = dest.read_bytes()
        manifest = json.loads(manifest_path(dest).read_text("utf-8"))
    except (OSError, ValueError) as error:
        raise FeedError(f"FEED_MISSING_OR_NO_MANIFEST: {type(error).__name__}") from None
    stats = validate(data, expected_sha256=str(manifest.get("sha256", "")))
    age_h = (wall_clock() - dest.stat().st_mtime) / 3600
    if age_h > max_age_hours:
        raise FeedError(f"FEED_STALE: {age_h:.1f} h > {max_age_hours} h")
    return stats


def source_label(url: str) -> str:
    """Origem para o manifesto: só esquema, host e caminho, sem consulta nem credenciais."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.hostname or ''}{parts.path}"


def main(argv: list[str] | None = None, fetch: Fetch = _http_fetch,
         env: dict[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    origin = parser.add_mutually_exclusive_group(required=True)
    origin.add_argument("--url", help="URL HTTPS do feed em texto (uma URL ou domínio por linha)")
    origin.add_argument("--from-file", type=Path, help="arquivo já baixado, instalado sem rede")
    origin.add_argument("--check", action="store_true", help="só confere o arquivo instalado")
    parser.add_argument("--dest", type=Path, required=True, help="caminho de THREAT_FEED_PATH")
    parser.add_argument("--expect-sha256", help="hash esperado do conteúdo, se o provedor publicar")
    parser.add_argument("--min-entries", type=int, default=DEFAULT_MIN_ENTRIES)
    parser.add_argument("--max-age-hours", type=int, default=DEFAULT_MAX_AGE_HOURS)
    args = parser.parse_args(argv)
    environ = os.environ if env is None else env
    try:
        if args.check:
            stats = check(args.dest, args.max_age_hours)
            print(f"FEED_OK entries={stats.entries} sha256={stats.sha256}")
            return 0
        if args.url:
            key = environ.get(AUTH_ENV)
            headers = {"User-Agent": "verity-threat-feed-updater"}
            if key:
                if key in args.url:
                    # A chave só vai no cabeçalho; na URL ela acabaria em argv e no manifesto.
                    raise FeedError("FEED_KEY_IN_URL")
                headers["Auth-Key"] = key
            data, source = fetch(args.url, headers), source_label(args.url)
        else:
            data, source = args.from_file.read_bytes(), f"file:{args.from_file.name}"
        stats = validate(data, args.min_entries, args.expect_sha256)
        install(data, args.dest, source, stats)
    except (FeedError, OSError) as error:
        print(f"FEED_REJECTED {error}", file=sys.stderr)
        return 1
    print(f"FEED_INSTALLED entries={stats.entries} invalid={stats.invalid} sha256={stats.sha256}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
