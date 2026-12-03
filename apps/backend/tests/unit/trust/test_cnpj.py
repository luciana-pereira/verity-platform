import pytest

from tests.regulatory_support import formatted, make_cnpj
from verity.trust.domain.cnpj import (
    CnpjError,
    InvalidCnpjError,
    normalize_cnpj,
    normalize_cnpj_root,
    try_normalize_cnpj,
)

VALID = make_cnpj("112223330001")


def test_formatted_and_plain_inputs_normalize_to_the_same_14_characters() -> None:
    assert VALID == "11222333000181"
    for raw in (VALID, formatted(VALID), f"  {formatted(VALID)} ", "11 222 333 0001 81"):
        assert normalize_cnpj(raw).full == VALID


def test_root_and_establishment_are_separate_parts() -> None:
    cnpj = normalize_cnpj(VALID)
    assert (cnpj.root, cnpj.establishment) == ("11222333", "0001")
    branch = normalize_cnpj(make_cnpj("112223330002"))
    assert branch.root == cnpj.root
    assert branch.full != cnpj.full  # matriz e filial não são a mesma identidade


def test_alphanumeric_cnpj_uses_the_documented_check_digits() -> None:
    # Exemplo publicado pela Receita Federal/Serpro para o CNPJ alfanumérico.
    assert make_cnpj("12ABC34501DE") == "12ABC34501DE35"
    assert normalize_cnpj("12.ABC.345/01DE-35").full == "12ABC34501DE35"
    assert normalize_cnpj("12abc34501de35").full == "12ABC34501DE35"


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ("", CnpjError.EMPTY),
        ("   ", CnpjError.EMPTY),
        ("1122233300018", CnpjError.FORMAT),
        ("112223330001811", CnpjError.FORMAT),
        ("1122233300018A", CnpjError.FORMAT),  # letra nos dígitos verificadores
        ("11.222.333/0001-8!", CnpjError.FORMAT),
        ("00000000000000", CnpjError.REPEATED),
        ("11111111111111", CnpjError.REPEATED),
        ("11222333000182", CnpjError.CHECK_DIGITS),
        ("11222333000191", CnpjError.CHECK_DIGITS),
    ],
)
def test_invalid_inputs_have_a_stable_reason(raw: str, reason: CnpjError) -> None:
    with pytest.raises(InvalidCnpjError) as error:
        normalize_cnpj(raw)
    assert error.value.reason is reason


def test_try_normalize_never_raises() -> None:
    assert try_normalize_cnpj(None) is None
    assert try_normalize_cnpj("lixo") is None
    assert try_normalize_cnpj(VALID) is not None


@pytest.mark.parametrize(
    ("raw", "root"),
    [("11.222.333", "11222333"), ("11222333", "11222333"), (" 12.abc.345 ", "12ABC345")],
)
def test_root_only_values_are_normalized_without_check_digits(raw: str, root: str) -> None:
    assert normalize_cnpj_root(raw) == root


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ("", CnpjError.EMPTY),
        ("1122233", CnpjError.FORMAT),
        ("112223330001", CnpjError.FORMAT),
        ("00.000.000", CnpjError.REPEATED),
        ("11.222.33!", CnpjError.FORMAT),
    ],
)
def test_invalid_roots_have_a_stable_reason(raw: str, reason: CnpjError) -> None:
    with pytest.raises(InvalidCnpjError) as error:
        normalize_cnpj_root(raw)
    assert error.value.reason is reason
