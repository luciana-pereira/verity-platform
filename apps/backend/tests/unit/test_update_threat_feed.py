"""scripts/update-threat-feed.py: validação, troca atômica e manifesto do feed local (ADR-0033).
Nenhum download real: a obtenção HTTP é substituída por uma função falsa."""
import importlib.util
import json
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests.support import BACKEND_DIR
from verity.trust.infrastructure.identification.threat_feed import LocalThreatFeed

SCRIPT = BACKEND_DIR.parents[1] / "scripts" / "update-threat-feed.py"
FEED = b"# feed sintetico\nhttp://login.golpe-exemplo.com.br/x\nhttps://203.0.113.7/a.sh\nmal.example\n"
# Valor sintético de chave, montado em tempo de execução.
KEY = "chave-" + "sintetica-" + "0" * 8


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("update_threat_feed", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["update_threat_feed"] = module
    spec.loader.exec_module(module)
    return module


feed = load()


class FakeFetch:
    def __init__(self, body: bytes) -> None:
        self.body = body
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, headers: dict[str, str]) -> bytes:
        self.calls.append((url, headers))
        return self.body


def test_download_validates_installs_and_writes_manifest(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dest = tmp_path / "threat-feed.txt"
    fetch = FakeFetch(FEED)
    code = feed.main(["--url", "https://feed.example/texto?token=x", "--dest", str(dest)],
                     fetch=fetch, env={feed.AUTH_ENV: KEY})
    assert code == 0 and dest.read_bytes() == FEED
    [(_, headers)] = fetch.calls
    assert headers["Auth-Key"] == KEY  # só no cabeçalho
    manifest = json.loads(feed.manifest_path(dest).read_text())
    assert manifest["entries"] == 3 and manifest["source"] == "https://feed.example/texto"
    out = capsys.readouterr()
    everything = out.out + out.err + feed.manifest_path(dest).read_text()
    assert KEY not in everything and "token=x" not in everything
    # O arquivo instalado é lido pela VERITY sem mudança.
    from datetime import UTC, datetime
    reader = LocalThreatFeed(dest, lambda: datetime.now(UTC), max_age_s=3600)
    assert reader.check("golpe-exemplo.com.br").feed_listed is True


def test_without_key_no_auth_header_is_sent(tmp_path: Path) -> None:
    fetch = FakeFetch(FEED)
    assert feed.main(["--url", "https://feed.example/t", "--dest", str(tmp_path / "f.txt")],
                     fetch=fetch, env={}) == 0
    assert "Auth-Key" not in fetch.calls[0][1]


@pytest.mark.parametrize(("body", "extra", "reason"), [
    (b"", [], "FEED_TOO_FEW_ENTRIES"),
    (b"<html><body>erro</body></html>\n<p>x</p>\n", [], "FEED_TOO_FEW_ENTRIES"),
    (b"a.example\n" + b"nao e linha valida\n" * 5, [], "FEED_FORMAT_INVALID"),
    (b"\xff\xfe\x00", [], "FEED_NOT_UTF8"),
    (FEED, ["--expect-sha256", "0" * 64], "FEED_HASH_MISMATCH"),
    (FEED, ["--min-entries", "10"], "FEED_TOO_FEW_ENTRIES"),
])
def test_rejected_feed_never_replaces_the_current_one(tmp_path: Path, body: bytes,
                                                      extra: list[str], reason: str,
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    dest = tmp_path / "threat-feed.txt"
    dest.write_bytes(b"anterior.example\n")
    code = feed.main(["--url", "https://feed.example/t", "--dest", str(dest), *extra],
                     fetch=FakeFetch(body), env={feed.AUTH_ENV: KEY})
    assert code == 1 and dest.read_bytes() == b"anterior.example\n"
    err = capsys.readouterr().err
    assert reason in err and KEY not in err
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".")]  # sem temporário


def test_oversized_feed_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(feed, "MAX_FEED_BYTES", 10)
    with pytest.raises(feed.FeedError, match="FEED_TOO_LARGE"):
        feed.validate(FEED)


def test_only_https_urls_are_fetched() -> None:
    with pytest.raises(feed.FeedError, match="FEED_URL_NOT_HTTPS"):
        feed._http_fetch("http://feed.example/t", {})


def test_check_reports_integrity_and_freshness(tmp_path: Path) -> None:
    dest = tmp_path / "threat-feed.txt"
    source = tmp_path / "baixado.txt"
    source.write_bytes(FEED)
    assert feed.main(["--from-file", str(source), "--dest", str(dest)]) == 0
    mtime = dest.stat().st_mtime
    assert feed.check(dest, 48, wall_clock=lambda: mtime + 60).entries == 3
    with pytest.raises(feed.FeedError, match="FEED_STALE"):
        feed.check(dest, 48, wall_clock=lambda: mtime + 49 * 3600)
    dest.write_bytes(FEED + b"extra.example\n")
    os.utime(dest, (mtime, mtime))
    with pytest.raises(feed.FeedError, match="FEED_HASH_MISMATCH"):
        feed.check(dest, 48, wall_clock=lambda: mtime + 60)


def test_key_is_never_accepted_as_an_argument() -> None:
    with pytest.raises(SystemExit):
        feed.main(["--url", "https://feed.example/t", "--dest", "x", "--auth-key", KEY])


def test_key_inside_the_url_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fetch = FakeFetch(FEED)
    code = feed.main(["--url", f"https://feed.example/{KEY}/texto", "--dest",
                      str(tmp_path / "f.txt")], fetch=fetch, env={feed.AUTH_ENV: KEY})
    assert code == 1 and fetch.calls == []
    err = capsys.readouterr().err
    assert "FEED_KEY_IN_URL" in err and KEY not in err


def test_the_web_service_never_reads_the_feed_key() -> None:
    from verity.shared.config import Settings
    assert not [f for f in Settings.model_fields if "auth" in f or "feed_key" in f]
    src = BACKEND_DIR / "src"
    hits = [p for p in src.rglob("*.py")
            if feed.AUTH_ENV in p.read_text("utf-8") or "Auth-Key" in p.read_text("utf-8")]
    assert hits == []
