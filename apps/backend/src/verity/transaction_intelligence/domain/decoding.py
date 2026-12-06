"""Decodificação estática (design §4, passos 6 a 10). Nada é adivinhado (I-TX-03)."""

from verity.transaction_intelligence.domain.catalog import BY_SELECTOR, ContractProfile
from verity.transaction_intelligence.domain.model import (
    DecodedCall,
    DecodingStatus,
    Param,
    TransactionInput,
)

_WORD = 32


def _word(data: bytes, index: int) -> bytes:
    start = 4 + index * _WORD
    return data[start:start + _WORD]


def decode(tx: TransactionInput, profile: ContractProfile | None = None) -> DecodedCall:
    data = tx.data
    if not data:  # passo 6
        status = DecodingStatus.NATIVE_VALUE if tx.value > 0 else DecodingStatus.NO_OPERATION
        return DecodedCall(status=status)
    if len(data) < 4:
        return DecodedCall(status=DecodingStatus.DECODING_FAILED)
    selector = data[:4]
    spec = BY_SELECTOR.get(selector)
    if spec is None:  # passo 7: nenhum parâmetro é inventado
        return DecodedCall(status=DecodingStatus.UNKNOWN_FUNCTION, selector=selector)

    def call(status: DecodingStatus, params: tuple[Param, ...] = (),
             confirmed: bool = False) -> DecodedCall:
        return DecodedCall(status=status, function_id=spec.function_id, signature=spec.signature,
                           selector=selector, semantic_type=spec.semantic_type, params=params,
                           semantics_confirmed=confirmed, profile_required=spec.requires_profile)

    if len(data) < spec.calldata_length:  # passo 8
        return call(DecodingStatus.DECODING_FAILED)
    if len(data) > spec.calldata_length:
        return call(DecodingStatus.CALLDATA_TRAILING_BYTES)
    params = []
    for index, (name, abi_type) in enumerate(zip(spec.param_names, spec.param_types, strict=True)):
        word = _word(data, index)
        if abi_type == "address":  # passo 9: 12 bytes zero à esquerda
            if any(word[:12]):
                return call(DecodingStatus.NON_CANONICAL_ENCODING)
            params.append(Param(name, abi_type, word[12:]))
        elif abi_type == "bool":
            number = int.from_bytes(word, "big")
            if number not in (0, 1):
                return call(DecodingStatus.NON_CANONICAL_ENCODING)
            params.append(Param(name, abi_type, number == 1))
        else:
            params.append(Param(name, abi_type, int.from_bytes(word, "big")))
    # Passo 10: só o perfil aplicado (rede e endereço exatos, revisão vigente, código não
    # divergente) confirma a semântica.
    confirmed = (not spec.requires_profile
                 or (profile is not None and spec.function_id in profile.supported_functions))
    return call(DecodingStatus.DECODED, tuple(params), confirmed)
