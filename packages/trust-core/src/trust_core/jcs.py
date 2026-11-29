"""JSON Canonicalization Scheme (RFC 8785), somente com a biblioteca padrão.

Regras implementadas:
- strings: escape de JSON.stringify do ECMAScript (RFC 8785 §3.2.2.2); surrogate isolado é erro;
- números: Number.prototype.toString do ECMAScript (§3.2.2.3); NaN e Infinity são erro;
- objetos: propriedades ordenadas por unidades UTF-16 (§3.2.3), recursivamente;
- saída em UTF-8, sem espaços (§3.2.1, §3.2.4).

Restrição deliberada (I-JSON, RFC 7493 §2.2, e RFC 8785 Apêndice D): inteiros fora de
±(2^53 - 1) são recusados em vez de arredondados para double. Números grandes devem ser
representados como string.
"""

import json
import math
from collections.abc import Mapping
from typing import Final

MAX_SAFE_INTEGER: Final = 2**53 - 1

_ESCAPES: Final = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\t": "\\t", "\n": "\\n",
                   "\f": "\\f", "\r": "\\r"}


class CanonicalizationError(ValueError):
    """Valor fora do modelo de dados aceito pelo JCS."""


def canonicalize(value: object) -> bytes:
    """Devolve os bytes JCS de um valor Python composto de tipos JSON."""
    parts: list[str] = []
    _serialize(value, parts, "$")
    return "".join(parts).encode("utf-8")


def canonicalize_json(text: str | bytes) -> bytes:
    """Interpreta um texto JSON de forma estrita e devolve seus bytes JCS.

    Recusa propriedades duplicadas e as constantes NaN, Infinity e -Infinity.
    """
    return canonicalize(loads_strict(text))


def loads_strict(text: str | bytes) -> object:
    """`json.loads` que recusa propriedades duplicadas e NaN, Infinity e -Infinity."""
    try:
        return json.loads(text, object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except json.JSONDecodeError as error:
        raise CanonicalizationError(f"invalid JSON: {error.msg}") from error
    except UnicodeDecodeError as error:
        raise CanonicalizationError("invalid UTF-8") from error


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, item in pairs:
        if key in result:
            raise CanonicalizationError(f"duplicate property {key!r}")
        result[key] = item
    return result


def _reject_constant(name: str) -> object:
    raise CanonicalizationError(f"{name} is not valid JSON")


def _serialize(value: object, out: list[str], path: str) -> None:
    if value is None:
        out.append("null")
    elif value is True:
        out.append("true")
    elif value is False:
        out.append("false")
    elif isinstance(value, str):
        out.append(_string(value, path))
    elif isinstance(value, int):
        if abs(value) > MAX_SAFE_INTEGER:
            raise CanonicalizationError(f"{path}: integer outside ±(2^53-1); use a string")
        out.append(str(value))
    elif isinstance(value, float):
        out.append(_number(value, path))
    elif isinstance(value, list | tuple):
        out.append("[")
        for index, item in enumerate(value):
            if index:
                out.append(",")
            _serialize(item, out, f"{path}[{index}]")
        out.append("]")
    elif isinstance(value, Mapping):
        for key in value:
            if not isinstance(key, str):
                raise CanonicalizationError(f"{path}: property names must be strings")
            _check_unicode(key, path)
        out.append("{")
        for index, key in enumerate(sorted(value, key=_utf16_key)):
            if index:
                out.append(",")
            out.append(_string(key, path))
            out.append(":")
            _serialize(value[key], out, f"{path}.{key}")
        out.append("}")
    else:
        raise CanonicalizationError(f"{path}: unsupported type {type(value).__name__}")


def _utf16_key(key: str) -> bytes:
    # Comparar bytes UTF-16BE equivale a comparar unidades UTF-16 como inteiros sem sinal.
    return key.encode("utf-16-be")


def _check_unicode(text: str, path: str) -> None:
    if any(0xD800 <= ord(char) <= 0xDFFF for char in text):
        raise CanonicalizationError(f"{path}: lone surrogate is not allowed")


def _string(text: str, path: str) -> str:
    _check_unicode(text, path)
    escaped = []
    for char in text:
        if char in _ESCAPES:
            escaped.append(_ESCAPES[char])
        elif ord(char) < 0x20:
            escaped.append(f"\\u{ord(char):04x}")
        else:
            escaped.append(char)
    return '"' + "".join(escaped) + '"'


def _number(value: float, path: str) -> str:
    """Number.prototype.toString (ECMA-262 §7.1.12.1) a partir do repr mais curto do Python."""
    if not math.isfinite(value):
        raise CanonicalizationError(f"{path}: NaN and Infinity are not allowed")
    if value == 0:
        return "0"
    if value < 0:
        return "-" + _number(-value, path)
    # repr produz os dígitos mais curtos que reproduzem o double, como exige o ECMAScript.
    mantissa, _, exponent = repr(value).partition("e")
    integer, _, fraction = mantissa.partition(".")
    raw = integer + fraction
    stripped = raw.lstrip("0")
    digits = stripped.rstrip("0")
    # n: posição do ponto decimal em relação ao primeiro dígito significativo.
    n = len(integer) + (int(exponent) if exponent else 0) - (len(raw) - len(stripped))
    k = len(digits)
    if k <= n <= 21:
        return digits + "0" * (n - k)
    if 0 < n <= 21:
        return digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return "0." + "0" * (-n) + digits
    sign = "+" if n - 1 >= 0 else "-"
    head = digits if k == 1 else digits[0] + "." + digits[1:]
    return f"{head}e{sign}{abs(n - 1)}"
