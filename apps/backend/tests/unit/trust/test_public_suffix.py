"""Domínio registrável pela cópia estática da Public Suffix List (D-06). Sem rede."""
from pathlib import Path

import pytest

from verity.trust.domain import registrable
from verity.trust.domain.registrable import (
    PSL_COMMIT,
    PSL_PATH,
    PSL_SOURCE_URL,
    PSL_VERSION,
    RULES,
    PslIntegrityError,
    parse_rules,
    registrable_domain,
)


@pytest.mark.parametrize(("host", "expected", "suffix", "private"), [
    ("www.google.com.br", "google.com.br", "com.br", False),
    ("a.b.c.google.com.br", "google.com.br", "com.br", False),  # subdomínios profundos
    ("www.bbc.co.uk", "bbc.co.uk", "co.uk", False),
    ("example.com", "example.com", "com", False),
    ("alice.github.io", "alice.github.io", "github.io", True),  # privado
    ("www.alice.github.io", "alice.github.io", "github.io", True),
    ("meu.blogspot.com", "meu.blogspot.com", "blogspot.com", True),
    ("a.b.ck", "a.b.ck", "b.ck", False),  # curinga *.ck
    ("www.ck", "www.ck", "ck", False),  # exceção !www.ck
    ("x.www.ck", "www.ck", "ck", False),
    ("city.kobe.jp", "city.kobe.jp", "kobe.jp", False),  # exceção !city.kobe.jp
    ("loja.x.kobe.jp", "loja.x.kobe.jp", "x.kobe.jp", False),  # curinga *.kobe.jp
    ("joao.silva.nom.br", "joao.silva.nom.br", "silva.nom.br", False),  # curinga *.nom.br
    ("site.tld-desconhecido", "site.tld-desconhecido", "tld-desconhecido", False),  # regra "*"
])
def test_registrable_domain_follows_the_psl(host: str, expected: str, suffix: str,
                                            private: bool) -> None:
    parts = registrable_domain(host)
    assert parts is not None
    assert (parts.registrable, parts.suffix, parts.private_suffix) == (expected, suffix, private)


@pytest.mark.parametrize("host", ["com.br", "co.uk", "github.io", "b.ck", "x.kobe.jp",
                                  "localhost", "", "a..com"])
def test_public_suffixes_and_invalid_hosts_are_not_registrable(host: str) -> None:
    assert registrable_domain(host) is None


def test_idn_rules_are_matched_in_a_label_form() -> None:
    label = "xn--" + "公司".encode("punycode").decode()
    parts = registrable_domain(f"loja.{label}.cn")
    assert parts is not None and parts.suffix == f"{label}.cn"


@pytest.mark.parametrize(("host", "category"), [
    ("servicos.receita.fazenda.gov.br", "GOVERNMENT"), ("portal.sp.gov.br", "GOVERNMENT"),
    ("app.itau.b.br", "BANK"), ("google.com.br", None),
])
def test_restricted_br_categories(host: str, category: str | None) -> None:
    parts = registrable_domain(host)
    assert parts is not None and parts.restricted_category == category


def test_the_copy_is_the_pinned_official_version_with_its_license_notice() -> None:
    head = "\n".join(PSL_PATH.read_text("utf-8").splitlines()[:12])
    assert head.startswith("// This Source Code Form is subject to the terms of the Mozilla")
    assert "https://mozilla.org/MPL/2.0/" in head and PSL_SOURCE_URL in head
    assert (RULES.version, RULES.commit) == (PSL_VERSION, PSL_COMMIT)
    assert len(RULES.rules) > 5000
    assert RULES.rules["github.io"] is True and RULES.rules["com.br"] is False


def test_a_modified_copy_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    changed = tmp_path / "psl.dat"
    changed.write_bytes(PSL_PATH.read_bytes() + b"\nexemplo-injetado.com\n")
    monkeypatch.setattr(registrable, "PSL_PATH", changed)
    with pytest.raises(PslIntegrityError):
        registrable._load()


def test_parser_handles_sections_wildcards_and_exceptions() -> None:
    rules = parse_rules("// VERSION: v\n// COMMIT: c\n// ===BEGIN ICANN DOMAINS===\nbr\n"
                        "com.br\n*.ck\n!www.ck\n// ===END ICANN DOMAINS===\n"
                        "// ===BEGIN PRIVATE DOMAINS===\nexemplo.com.br\n")
    assert rules.rules == {"br": False, "com.br": False, "*.ck": False, "!www.ck": False,
                           "exemplo.com.br": True}
    parts = registrable_domain("a.exemplo.com.br", rules)
    assert parts is not None and (parts.registrable, parts.private_suffix) == (
        "a.exemplo.com.br", True)


def test_no_runtime_download_is_possible_from_the_domain_module() -> None:
    source = Path(registrable.__file__).read_text("utf-8")
    assert "urllib" not in source and "http" not in source.replace(PSL_SOURCE_URL, "")
