import time

import pytest

from verity.trust.domain.extraction import ExtractedIdentifier, extract
from verity.trust.domain.model import ChannelType

U, E, P = ChannelType.URL_ORIGIN, ChannelType.EMAIL, ChannelType.PHONE_TEST
W, C = ChannelType.WALLET, ChannelType.INSTITUTION_REFERENCE_CODE
PREFIXES = ("GLN",)


def _found(text: str) -> list[tuple[ChannelType, str, bool]]:
    return [(i.input_type, i.raw, i.scheme_assumed) for i in extract(text, PREFIXES)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Acesse https://glina.example/login.", [(U, "https://glina.example/login", False)]),
        ("Veja (https://glina.example/a_(b)) agora", [(U, "https://glina.example/a_(b)", False)]),
        ("Link: <https://glina.example>!", [(U, "https://glina.example", False)]),
        ("[clique](https://glina.example/x)", [(U, "https://glina.example/x", False)]),
        ("HTTP://GLINA.example, ok", [(U, "HTTP://GLINA.example", False)]),
        ("ou www.glina.example/ajuda?", [(U, "www.glina.example/ajuda", True)]),
        ("Escreva para contato@glina.example.", [(E, "contato@glina.example", False)]),
        ("mailto:contato@glina.example", [(E, "contato@glina.example", False)]),
        ("Ligue +55 (11) 99999-0000 hoje", [(P, "+55 (11) 99999-0000", False)]),
        ("Pix 0x" + "aB" * 20 + ".", [(W, "0x" + "aB" * 20, False)]),
        ("Código GLN-2026-11 e gln202612.", [(C, "GLN-2026-11", False), (C, "gln202612", False)]),
        ("Mensagem GLNORIOUS sem dígito", []),  # prefixo sem dígito não é código
        ("Código ABC-2026-11", []),  # prefixo não declarado
        ("hxxp://glina[.]example e glina[.]example", []),  # ofuscação não é desfeita
        ("sem nada aqui. +5% de 10", []),
        ("", []),
    ],
)
def test_extraction_vectors(text: str, expected: list[tuple[ChannelType, str, bool]]) -> None:
    assert _found(text) == expected


def test_order_positions_and_raw_slices() -> None:
    text = "1) contato@glina.example 2) https://glina.example 3) +5511999990000 GLN202611"
    items = extract(text, PREFIXES)
    assert [i.input_type for i in items] == [E, U, P, C]
    assert all(text[i.start:i.end] == i.raw for i in items)


def test_email_inside_url_is_not_extracted_twice() -> None:
    assert _found("https://glina.example/?to=a@b.example") == [
        (U, "https://glina.example/?to=a@b.example", False)]


def test_duplicates_are_kept_for_the_application_to_merge() -> None:
    assert len(extract("https://glina.example https://GLINA.example/x", PREFIXES)) == 2


def test_codes_are_not_extracted_without_registry_prefixes() -> None:
    assert extract("GLN202611") == []


ADVERSARIAL = [
    "a" * 10_000,
    "@" * 10_000,
    "a@" * 5_000,
    "+1" * 5_000,
    "+" + "1 " * 4_999 + "1",
    "https://" + "a" * 9_992,
    "(" * 10_000,
    "www." * 2_500,
    "0x" + "a" * 9_998,
    ("https://a.example " * 600)[:10_000],
    ("GLN1 " * 2_000)[:10_000],
]


@pytest.mark.parametrize("text", ADVERSARIAL, ids=lambda t: f"{t[:6]!r}x{len(t)}")
def test_adversarial_input_is_linear(text: str) -> None:
    # NF2B-02: meta de projeto de 200 ms para 10 000 caracteres; o teste usa folga de 1 s
    # para não depender da máquina. O tempo medido é reportado no relatório.
    assert len(text) <= 10_000
    started = time.perf_counter()
    items: list[ExtractedIdentifier] = extract(text, PREFIXES)
    assert time.perf_counter() - started < 1.0
    assert isinstance(items, list)
