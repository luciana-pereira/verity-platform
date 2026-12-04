"""Decodificação auxiliar por ABI externa (ADR-0021) e leitura de slots EIP-1967.

Puro e determinístico: sem rede e sem biblioteca externa; o Keccak-256 chega por porta.

A ABI externa é **complementar**: só dá nomes e tipos de parâmetros para exibição. O catálogo
fechado do ADR-0016 continua sendo a única base das regras de risco, da semântica e dos
`reason_codes`. Nada aqui altera risco, classifica contrato ou confia em spender.

Uma ABI só é usada se:
- for bem formada (tamanhos, nomes, tipos);
- tiver um único item `function` para o seletor da calldata (colisão de seletor descarta);
- todos os parâmetros forem tipos estáticos suportados;
- a calldata tiver exatamente o comprimento esperado e cada palavra estiver na codificação
  canônica do tipo (endereço com 12 bytes zero, `bool` 0 ou 1, `uintN` sem bits acima de N,
  `intN` com extensão de sinal correta, `bytesN` com preenchimento zero à direita).
Uma biblioteca conseguir ler os bytes não basta: qualquer desvio descarta a decodificação.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from verity.transaction_intelligence.domain.model import DecodedCall, DecodingStatus

Keccak = Callable[[bytes], bytes]

MAX_ABI_ITEMS: Final = 2000
MAX_INPUTS: Final = 32
_NAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{0,63}")
_PARAM_NAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{0,63}|")
_ITEM_TYPES: Final = frozenset({"function", "constructor", "event", "error", "fallback",
                                "receive"})
_MUTABILITY: Final = frozenset({"pure", "view", "nonpayable", "payable"})
_UINT = re.compile(r"uint(8|16|24|32|40|48|56|64|72|80|88|96|104|112|120|128|136|144|152|160|"
                   r"168|176|184|192|200|208|216|224|232|240|248|256)?")
_INT = re.compile(r"int(8|16|24|32|40|48|56|64|72|80|88|96|104|112|120|128|136|144|152|160|"
                  r"168|176|184|192|200|208|216|224|232|240|248|256)?")
_BYTES_N = re.compile(r"bytes([1-9]|[12][0-9]|3[0-2])")
# Formato do tipo na ABI (para recusar lixo); tipos dinâmicos e tuplas são válidos na ABI, mas
# esta decodificação não os interpreta: a função fica "tipos não suportados".
_ABI_TYPE = re.compile(r"[a-z][a-z0-9]{0,15}(\[[0-9]{0,4}\]){0,4}")

# EIP-1967: slots = keccak256("eip1967.proxy.<nome>") - 1.
EIP1967_IMPLEMENTATION_SLOT: Final = bytes.fromhex(
    "360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc")
EIP1967_BEACON_SLOT: Final = bytes.fromhex(
    "a3f0ad74e5423aebfd80d3ef4346578335a9a72aeaee59ff6cb3582b35133d50")
EIP1967_ADMIN_SLOT: Final = bytes.fromhex(
    "b53127684a568b3173ae13b9f8a6016e243e63b6e8ee1178d6a717850b5d6103")
EIP1967_SLOTS: Final = (EIP1967_IMPLEMENTATION_SLOT, EIP1967_BEACON_SLOT, EIP1967_ADMIN_SLOT)


class InvalidAbiError(ValueError):
    """ABI fora do formato aceito. Mensagem fixa, sem repetir o conteúdo."""


class AuxStatus(StrEnum):
    DECODED = "DECODED"
    SELECTOR_NOT_IN_ABI = "SELECTOR_NOT_IN_ABI"
    AMBIGUOUS_SELECTOR = "AMBIGUOUS_SELECTOR"
    UNSUPPORTED_PARAMETER_TYPES = "UNSUPPORTED_PARAMETER_TYPES"
    CALLDATA_LENGTH_MISMATCH = "CALLDATA_LENGTH_MISMATCH"
    NON_CANONICAL_ENCODING = "NON_CANONICAL_ENCODING"
    NO_CALLDATA = "NO_CALLDATA"


@dataclass(frozen=True)
class AbiInput:
    name: str
    abi_type: str


@dataclass(frozen=True)
class AbiFunction:
    name: str
    inputs: tuple[AbiInput, ...]
    selector: bytes

    @property
    def signature(self) -> str:
        return f"{self.name}({','.join(i.abi_type for i in self.inputs)})"


@dataclass(frozen=True)
class AuxParam:
    name: str
    abi_type: str
    value: int | bool | bytes


@dataclass(frozen=True)
class AuxDecoding:
    status: AuxStatus
    function: AbiFunction | None = None
    params: tuple[AuxParam, ...] = ()


def _canonical_type(raw: str) -> str:
    """`uint`/`int` são apelidos de `uint256`/`int256` na assinatura canônica."""
    if raw == "uint":
        return "uint256"
    if raw == "int":
        return "int256"
    return raw


def is_supported_static(abi_type: str) -> bool:
    return (abi_type in {"address", "bool"} or bool(_UINT.fullmatch(abi_type))
            or bool(_INT.fullmatch(abi_type)) or bool(_BYTES_N.fullmatch(abi_type)))


def parse_abi(raw: object, keccak: Keccak) -> tuple[AbiFunction, ...]:
    """Valida a ABI inteira e devolve só os itens `function`. Qualquer item malformado recusa
    a ABI: uma ABI parcialmente inválida não é evidência confiável."""
    if not isinstance(raw, list) or len(raw) > MAX_ABI_ITEMS:
        raise InvalidAbiError("abi must be a bounded list")
    functions = []
    for item in raw:
        if not isinstance(item, dict) or item.get("type", "function") not in _ITEM_TYPES:
            raise InvalidAbiError("invalid abi item")
        if item.get("type", "function") != "function":
            continue
        name, inputs = item.get("name"), item.get("inputs", [])
        mutability = item.get("stateMutability")
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise InvalidAbiError("invalid function name")
        if mutability is not None and mutability not in _MUTABILITY:
            raise InvalidAbiError("invalid state mutability")
        if not isinstance(inputs, list) or len(inputs) > MAX_INPUTS:
            raise InvalidAbiError("invalid inputs")
        parsed = []
        for entry in inputs:
            if not isinstance(entry, dict):
                raise InvalidAbiError("invalid input")
            abi_type, param = entry.get("type"), entry.get("name", "")
            if not isinstance(abi_type, str) or not _ABI_TYPE.fullmatch(abi_type) \
                    or not isinstance(param, str) or not _PARAM_NAME.fullmatch(param):
                raise InvalidAbiError("invalid input type or name")
            if abi_type.startswith("tuple") and "components" not in entry:
                raise InvalidAbiError("tuple without components")
            parsed.append(AbiInput(param, _canonical_type(abi_type)))
        inputs_t = tuple(parsed)
        # Tuplas entram na assinatura como (tipos); como não são suportadas, o seletor dessas
        # funções só serve para detectar o seletor e recusá-lo como não suportado.
        signature = f"{name}({','.join(i.abi_type for i in inputs_t)})"
        functions.append(AbiFunction(name, inputs_t, keccak(signature.encode("ascii"))[:4]))
    return tuple(functions)


def _decode_word(abi_type: str, word: bytes) -> int | bool | bytes | None:
    """Valor canônico da palavra de 32 bytes, ou None se a codificação não for canônica."""
    number = int.from_bytes(word, "big")
    if abi_type == "address":
        return word[12:] if not any(word[:12]) else None
    if abi_type == "bool":
        return (number == 1) if number in (0, 1) else None
    if match := _UINT.fullmatch(abi_type):
        bits = int(match.group(1) or 256)
        return number if number < (1 << bits) else None
    if match := _INT.fullmatch(abi_type):
        bits = int(match.group(1) or 256)
        signed = number - (1 << 256) if number >> 255 else number
        low, high = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
        return signed if low <= signed <= high else None
    if match := _BYTES_N.fullmatch(abi_type):
        size = int(match.group(1))
        return word[:size] if not any(word[size:]) else None
    return None


def decode_with_abi(data: bytes, functions: Sequence[AbiFunction]) -> AuxDecoding:
    if len(data) < 4:
        return AuxDecoding(AuxStatus.NO_CALLDATA)
    matches = [f for f in functions if f.selector == data[:4]]
    if not matches:
        return AuxDecoding(AuxStatus.SELECTOR_NOT_IN_ABI)
    if len({m.signature for m in matches}) > 1:
        return AuxDecoding(AuxStatus.AMBIGUOUS_SELECTOR)
    function = matches[0]
    if not all(is_supported_static(i.abi_type) for i in function.inputs):
        return AuxDecoding(AuxStatus.UNSUPPORTED_PARAMETER_TYPES, function)
    if len(data) != 4 + 32 * len(function.inputs):
        return AuxDecoding(AuxStatus.CALLDATA_LENGTH_MISMATCH, function)
    params = []
    for index, entry in enumerate(function.inputs):
        word = data[4 + 32 * index: 4 + 32 * (index + 1)]
        value = _decode_word(entry.abi_type, word)
        if value is None:
            return AuxDecoding(AuxStatus.NON_CANONICAL_ENCODING, function)
        params.append(AuxParam(entry.name, entry.abi_type, value))
    return AuxDecoding(AuxStatus.DECODED, function, tuple(params))


def diverges_from_catalog(aux: AuxDecoding, call: DecodedCall) -> bool:
    """True se o catálogo fechado decodificou a mesma chamada de outro jeito. Nesse caso
    prevalece o catálogo (ADR-0016) e a decodificação auxiliar é descartada."""
    if aux.status is not AuxStatus.DECODED or aux.function is None:
        return False
    if call.status is not DecodingStatus.DECODED or call.signature is None:
        return False
    if aux.function.signature != call.signature:
        return True
    return [(p.abi_type, p.value) for p in aux.params] != \
        [(p.abi_type, p.value) for p in call.params]


def slot_address(word: bytes | None) -> bytes | None:
    """Endereço guardado num slot EIP-1967. None para slot vazio, endereço zero ou valor que não
    tem forma de endereço (12 bytes altos diferentes de zero)."""
    if word is None or len(word) != 32 or any(word[:12]):
        return None
    address = word[12:]
    return address if any(address) else None


def slot_is_malformed(word: bytes | None) -> bool:
    return word is not None and len(word) == 32 and any(word[:12])
