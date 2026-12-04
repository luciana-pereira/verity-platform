"""Decodificação de eventos de receipt (ERC-20 e ERC-721). Nada é adivinhado: só três eventos
com tópicos conhecidos; o resto é contado como não reconhecido."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

# keccak256 das assinaturas (conferidos em teste).
TOPIC_TRANSFER: Final = bytes.fromhex(
    "ddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef")
TOPIC_APPROVAL: Final = bytes.fromhex(
    "8c5be1e5ebec7d5bd14f71427d1e84f3dd0314c0f7b2291e5b200ac8c7c3b925")
TOPIC_APPROVAL_FOR_ALL: Final = bytes.fromhex(
    "17307eab39ab6107e8899845ad3d59bd9653f200f220920489ca2b5937696c31")


class EventKind(StrEnum):
    TRANSFER = "TRANSFER"  # ERC-20 (valor) ou ERC-721 (token_id)
    APPROVAL = "APPROVAL"
    APPROVAL_FOR_ALL = "APPROVAL_FOR_ALL"


@dataclass(frozen=True)
class RawLog:
    address: bytes  # 20 bytes
    topics: tuple[bytes, ...]  # 32 bytes cada
    data: bytes


@dataclass(frozen=True)
class DecodedEvent:
    kind: EventKind
    contract: bytes
    first: bytes  # from ou owner
    second: bytes  # to, spender ou operator
    amount: int | None = None  # ERC-20
    token_id: int | None = None  # ERC-721
    approved: bool | None = None  # ApprovalForAll


def _address(word: bytes) -> bytes | None:
    if len(word) != 32 or any(word[:12]):
        return None
    return word[12:]


def decode_events(logs: tuple[RawLog, ...]) -> tuple[tuple[DecodedEvent, ...], int]:
    """Eventos reconhecidos e quantos logs ficaram sem decodificação."""
    events: list[DecodedEvent] = []
    unknown = 0
    for log in logs:
        event = _decode(log)
        if event is None:
            unknown += 1
        else:
            events.append(event)
    return tuple(events), unknown


def _decode(log: RawLog) -> DecodedEvent | None:
    if not log.topics:
        return None
    signature, rest = log.topics[0], log.topics[1:]
    if len(rest) < 2:
        return None
    first, second = _address(rest[0]), _address(rest[1])
    if first is None or second is None:
        return None
    if signature in (TOPIC_TRANSFER, TOPIC_APPROVAL):
        kind = EventKind.TRANSFER if signature == TOPIC_TRANSFER else EventKind.APPROVAL
        if len(rest) == 2 and len(log.data) == 32:  # ERC-20: valor no data
            return DecodedEvent(kind, log.address, first, second,
                                amount=int.from_bytes(log.data, "big"))
        if len(rest) == 3 and not log.data:  # ERC-721: token_id indexado
            return DecodedEvent(kind, log.address, first, second,
                                token_id=int.from_bytes(rest[2], "big"))
        return None
    if signature == TOPIC_APPROVAL_FOR_ALL and len(rest) == 2 and len(log.data) == 32:
        flag = int.from_bytes(log.data, "big")
        if flag not in (0, 1):
            return None
        return DecodedEvent(EventKind.APPROVAL_FOR_ALL, log.address, first, second,
                            approved=flag == 1)
    return None
