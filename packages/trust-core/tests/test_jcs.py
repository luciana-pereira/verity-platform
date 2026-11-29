import json
import struct
from pathlib import Path

import pytest

from trust_core import MAX_SAFE_INTEGER, CanonicalizationError, canonicalize, canonicalize_json

VECTORS = Path(__file__).resolve().parents[1] / "test-vectors" / "jcs"
CYBERPHONE = VECTORS / "rfc8785-cyberphone"
CYBERPHONE_NAMES = sorted(path.stem for path in (CYBERPHONE / "input").glob("*.json"))
NUMBERS = json.loads((VECTORS / "rfc8785-appendix-b-numbers.json").read_text(encoding="utf-8"))


def _double(ieee754: str) -> float:
    value: float = struct.unpack(">d", bytes.fromhex(ieee754))[0]
    return value


def test_all_reference_vectors_are_present() -> None:
    assert CYBERPHONE_NAMES == ["arrays", "french", "structures", "unicode", "values", "weird"]


@pytest.mark.parametrize("name", CYBERPHONE_NAMES)
def test_reference_vectors_match_byte_for_byte(name: str) -> None:
    source = (CYBERPHONE / "input" / f"{name}.json").read_bytes()
    expected = (CYBERPHONE / "output" / f"{name}.json").read_bytes()
    assert canonicalize_json(source) == expected


@pytest.mark.parametrize("case", NUMBERS["valid"], ids=lambda case: case["ieee754"])
def test_appendix_b_number_serialization(case: dict[str, str]) -> None:
    assert canonicalize(_double(case["ieee754"])) == case["json"].encode()


@pytest.mark.parametrize("case", NUMBERS["invalid"], ids=lambda case: case["comment"])
def test_appendix_b_nan_and_infinity_are_errors(case: dict[str, str]) -> None:
    with pytest.raises(CanonicalizationError):
        canonicalize(_double(case["ieee754"]))


def test_canonicalization_is_idempotent() -> None:
    for name in CYBERPHONE_NAMES:
        once = (CYBERPHONE / "output" / f"{name}.json").read_bytes()
        assert canonicalize_json(once) == once


def test_properties_sort_by_utf16_code_units() -> None:
    # U+1F602 (surrogates D83D DE02) ordena antes de U+FB33 em UTF-16, ao contrário de code points.
    expected = '{"\U0001f602":2,"\ufb33":1}'.encode()
    assert canonicalize({"\ufb33": 1, "\U0001f602": 2}) == expected


@pytest.mark.parametrize(
    "value",
    [{"x": "\ud800"}, {"\udead": 1}, {1: "x"}, {"x": b"bytes"}, {"x": {1, 2}},
     MAX_SAFE_INTEGER + 1, -(MAX_SAFE_INTEGER + 1)],
)
def test_values_outside_the_data_model_are_rejected(value: object) -> None:
    with pytest.raises(CanonicalizationError):
        canonicalize(value)


@pytest.mark.parametrize(
    "text",
    ['{"a":1,"a":2}', '{"a":NaN}', "[Infinity]", "[-Infinity]", "[1e400]", '["\\ud800"]', "{"],
)
def test_strict_json_input_is_enforced(text: str) -> None:
    with pytest.raises(CanonicalizationError):
        canonicalize_json(text)


def test_safe_integer_boundary_is_accepted() -> None:
    expected = b"[9007199254740991,-9007199254740991]"
    assert canonicalize([MAX_SAFE_INTEGER, -MAX_SAFE_INTEGER]) == expected
