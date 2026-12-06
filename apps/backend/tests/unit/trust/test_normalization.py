import json
from pathlib import Path
from typing import Any

import pytest

from verity.trust.domain.model import ChannelType
from verity.trust.domain.normalization import NormalizationError, normalize
from verity.trust.domain.ports import UrlParseError
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.infrastructure.url_parser import AdaUrlParser

PARSER = AdaUrlParser()
WPT = Path(__file__).resolve().parents[2] / "vectors" / "wpt"
U, D, E, P = ChannelType.URL_ORIGIN, ChannelType.DOMAIN, ChannelType.EMAIL, ChannelType.PHONE_TEST


def _ok(channel: ChannelType, raw: str) -> str:
    return normalize(channel, raw, PARSER).value


def _reason(channel: ChannelType, raw: str) -> ReasonCode:
    with pytest.raises(NormalizationError) as info:
        normalize(channel, raw, PARSER)
    return info.value.reason


@pytest.mark.parametrize(
    ("channel", "raw", "expected"),
    [
        (U, "https://glina.example", "https://glina.example"),
        (U, "  HTTPS://Glina.EXAMPLE:443/login?x=1#top ", "https://glina.example"),
        (U, "https://glina.example./", "https://glina.example"),
        (U, "https://portal.glina.example:8443/", "https://portal.glina.example:8443"),
        (U, "https://bücher.example/", "https://xn--bcher-kva.example"),
        (U, "https://faß.de/", "https://xn--fa-hia.de"),  # UTS #46 não transicional
        (D, "Bücher.Example.", "xn--bcher-kva.example"),
        (D, "xn--bcher-kva.example", "xn--bcher-kva.example"),
        (D, "GLINA.example", "glina.example"),
        (E, "Atendimento@GLINA.example", "Atendimento@glina.example"),
        (E, "contato@bücher.example", "contato@xn--bcher-kva.example"),
        (P, "+55 (11) 99999-0000", "+5511999990000"),
    ],
)
def test_normalization(channel: ChannelType, raw: str, expected: str) -> None:
    assert _ok(channel, raw) == expected


@pytest.mark.parametrize(
    ("channel", "raw", "reason"),
    [
        (U, "http://glina.example", ReasonCode.UNSUPPORTED_SCHEME),
        (U, "ftp://glina.example", ReasonCode.UNSUPPORTED_SCHEME),
        (U, "https://user@glina.example", ReasonCode.USERINFO_PRESENT),
        (U, "https://user:pw@glina.example", ReasonCode.USERINFO_PRESENT),
        (U, "https://127.0.0.1/", ReasonCode.INPUT_INVALID),
        (U, "https://0x7f.1/", ReasonCode.INPUT_INVALID),
        (U, "https://[::1]/", ReasonCode.INPUT_INVALID),
        (U, "https://gli\nna.example", ReasonCode.INPUT_INVALID),
        (U, "https://gli\tna.example", ReasonCode.INPUT_INVALID),
        (U, "glina.example", ReasonCode.INPUT_INVALID),
        (U, "https://glina.example..", ReasonCode.INPUT_INVALID),
        (U, "https://exa mple.com", ReasonCode.INPUT_INVALID),
        (U, "https://" + "a" * 2041 + ".example", ReasonCode.INPUT_INVALID),
        (D, "glina.example:443", ReasonCode.INPUT_INVALID),
        (D, "user@glina.example", ReasonCode.INPUT_INVALID),
        (D, "glina.example/path", ReasonCode.INPUT_INVALID),
        (D, "192.168.0.1", ReasonCode.INPUT_INVALID),
        (D, "a\u200db.example", ReasonCode.NORMALIZATION_FAILED),  # ZWJ fora de contexto
        (D, "\U000e0001.example", ReasonCode.NORMALIZATION_FAILED),
        (D, "", ReasonCode.INPUT_INVALID),
        (E, "sem-arroba.example", ReasonCode.INPUT_INVALID),
        (E, "@glina.example", ReasonCode.INPUT_INVALID),
        (E, "a b@glina.example", ReasonCode.INPUT_INVALID),
        (E, "x@127.0.0.1", ReasonCode.INPUT_INVALID),
        (P, "11999990000", ReasonCode.INPUT_INVALID),
        (P, "+0123", ReasonCode.INPUT_INVALID),
        (P, "+5511999990000123456", ReasonCode.INPUT_INVALID),
        # Sem Keccak-256 injetado, WALLET continua indisponível (D-2B-7 revisada; casos com
        # Keccak em test_wallet.py).
        (ChannelType.WALLET, "0x" + "ab" * 20, ReasonCode.INPUT_TYPE_NOT_SUPPORTED),
    ],
)
def test_rejections(channel: ChannelType, raw: str, reason: ReasonCode) -> None:
    assert _reason(channel, raw) is reason


def test_input_length_limit_is_exact() -> None:
    host = "a" * 50 + ".example"
    padded = "https://" + host + "/" + "p" * (2048 - len("https://" + host + "/"))
    assert len(padded) == 2048
    assert _ok(U, padded) == "https://" + host
    assert _reason(U, padded + "p") is ReasonCode.INPUT_INVALID


@pytest.mark.parametrize(
    "raw",
    ["https://glina.example.evil.example", "https://evil-glina.example",
     "https://sub.glina.example", "https://glina.example:444", "https://glína.example"],
)
def test_lookalikes_and_subdomains_do_not_normalize_to_registered_origin(raw: str) -> None:
    assert _ok(U, raw) != "https://glina.example"


def _load(name: str) -> list[dict[str, Any]]:
    data = json.loads((WPT / name).read_text(encoding="utf-8"))
    return [item for item in data if isinstance(item, dict)]


IDNA = [case for case in _load("IdnaTestV2.json") + _load("toascii.json") if case["input"]]


def test_wpt_idna_vectors_loaded() -> None:
    assert len(IDNA) > 2700


def test_adapter_matches_wpt_domain_to_ascii() -> None:
    mismatches = []
    for case in IDNA:
        try:
            got: str | None = PARSER.parse(f"https://{case['input']}/").hostname
        except UrlParseError:
            got = None
        if got != case["output"]:
            mismatches.append((case["input"], case["output"], got))
    assert mismatches == []


URLS = [case for case in _load("urltestdata.json")
        if not case.get("base") and case["input"].strip().lower().startswith(("https:", "http:"))]


def test_adapter_matches_wpt_url_parsing() -> None:
    assert len(URLS) > 250
    mismatches = []
    for case in URLS:
        try:
            parsed = PARSER.parse(case["input"])
            got: tuple[str, ...] | None = (parsed.scheme + ":", parsed.username, parsed.password,
                                           parsed.hostname, parsed.port)
        except UrlParseError:
            got = None
        expected = None if case.get("failure") else (
            case["protocol"], case["username"], case["password"], case["hostname"], case["port"])
        if got != expected:
            mismatches.append((case["input"], expected, got))
    assert mismatches == []
