import hashlib
import re
import unicodedata

import pytest

from verity.trust.infrastructure.unicode_security import (
    DATA_DIR,
    EXPECTED_SHA256,
    UnicodeSecurity,
)
from verity.trust.infrastructure.url_parser import AdaUrlParser

UNICODE = UnicodeSecurity()


def test_pinned_data_hashes_and_versions() -> None:
    for name, digest in EXPECTED_SHA256.items():
        data = (DATA_DIR / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest, name
        assert b"15.0.0" in data[:400], name
    assert (DATA_DIR / "UNICODE-LICENSE.txt").read_text(encoding="utf-8").startswith(
        "UNICODE LICENSE V3")


def _confusable_pairs() -> list[tuple[str, str]]:
    pairs = []
    text = (DATA_DIR / "confusables.txt").read_text(encoding="utf-8-sig")
    for line in text.splitlines():
        match = re.match(r"([0-9A-F]+) ;\t([0-9A-F ]+) ;\tMA", line)
        if match:
            pairs.append((chr(int(match[1], 16)),
                          "".join(chr(int(cp, 16)) for cp in match[2].split())))
    return pairs


PAIRS = _confusable_pairs()


def test_every_mapping_is_applied_as_defined_by_uts39() -> None:
    # UTS #39 §4: skeleton(X) = NFD(protótipos de NFD(X)). Para um code point sem
    # decomposição canônica, o skeleton é o NFD do protótipo publicado.
    assert len(PAIRS) > 6000
    simple = [(src, proto) for src, proto in PAIRS if unicodedata.normalize("NFD", src) == src]
    assert len(simple) > 5000
    mismatches = [(src, proto) for src, proto in simple
                  if UNICODE.skeleton(src) != unicodedata.normalize("NFD", proto)]
    assert mismatches == []


@pytest.mark.parametrize(
    ("spoof", "target"),
    [
        ("pаypal", "paypal"),  # a cirílico
        ("glіna", "glina"),  # i ucraniano
        ("аррlе", "apple"),  # a, p, p, e cirílicos
        ("ɡlina", "glina"),  # g latino de script
        ("rnicrosoft", "microsoft"),  # m -> rn
    ],
)
def test_known_homographs_share_skeleton(spoof: str, target: str) -> None:
    assert spoof != target
    assert UNICODE.skeleton(spoof) == UNICODE.skeleton(target)


@pytest.mark.parametrize(("a", "b"), [("glina", "glinas"), ("glina", "gIena"), ("abc", "abd")])
def test_distinct_strings_keep_distinct_skeletons(a: str, b: str) -> None:
    assert UNICODE.skeleton(a) != UNICODE.skeleton(b)


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("glina", True),
        ("glina-2026", True),  # dígitos e hífen são Common
        ("bücher", True),
        ("пример", True),  # cirílico puro
        ("日本語", True),
        ("abcかな漢字", True),  # Latin + Han + Hiragana
        ("abcカナ", True),  # Latin + Katakana
        ("한국어abc", True),  # Latin + Hangul
        ("ㄅ漢abc", True),  # Latin + Han + Bopomofo
        ("glіna", False),  # Latin + Cyrillic
        ("αβγabc", False),  # Latin + Greek
        ("한국かな", False),  # Hangul + Hiragana
        ("", True),
    ],
)
def test_highly_restrictive(label: str, expected: bool) -> None:
    assert UNICODE.is_highly_restrictive(label) is expected


def test_url_parser_to_unicode() -> None:
    parser = AdaUrlParser()
    assert parser.to_unicode("xn--bcher-kva.example") == "bücher.example"
    assert parser.to_unicode("xn--80ak6aa92e.com") == "аррӏе.com"
