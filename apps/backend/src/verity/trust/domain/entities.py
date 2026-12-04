"""Roteador Unificado de Entidades: extração e classificação puras (ADR-0028).

Desmonta as 10 entradas aceitas em entidades atômicas tipadas, sem rede, DNS nem I/O. Cada
entidade diz qual tipo do registro assinado a verifica (quando existe) e se pode ir a um
adaptador de rede autorizado. Só `RegistrableDomain`, `EvmAddress` e `EvmTxHash` podem
(D-D7, ADR-0020). Telefone, código de referência, código de sessão, selo e Pix são locais.

O valor bruto só fica na entidade para a verificação local no registro; a apresentação decide
o que exibir e a projeção da Lina nunca o leva.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from verity.trust.domain.extraction import extract
from verity.trust.domain.model import ChannelType
from verity.trust.domain.normalization import NormalizationError, normalize
from verity.trust.domain.pix import PixEmvPayload, PixParseError, looks_like_pix, parse_pix
from verity.trust.domain.ports import UrlParserPort
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.domain.registrable import RegistrableParts, registrable_domain
from verity.trust.domain.seal import SEAL_PREFIX, SealCredential, SealParseError, parse_seal

MAX_ENTITIES: Final = 20
MAX_INPUT: Final = 10_000
_ADDRESS: Final = re.compile(r"(?<![0-9A-Za-z])0x[0-9a-fA-F]{40}(?![0-9A-Za-z])")
_TX_HASH: Final = re.compile(r"(?<![0-9A-Za-z])0x[0-9a-fA-F]{64}(?![0-9A-Za-z])")
_PIX_IN_TEXT: Final = re.compile(r"000201[0-9A-Za-z .@:/+\-_*$%]{20,500}6304[0-9A-Fa-f]{4}")
# EIP-681: ethereum:<endereço>[@chainId][/função][?params]
_EIP681: Final = re.compile(r"ethereum:(?:pay-)?(0x[0-9a-fA-F]{40})(?:@([0-9]{1,10}))?")
_SESSION: Final = re.compile(r"[A-Z0-9]{6,32}")


class InputKind(StrEnum):
    """Os 10 tipos de verificação aceitos pelo roteador."""
    LINK = "LINK"
    DOMAIN = "DOMAIN"
    EMAIL = "EMAIL"
    PHONE = "PHONE"
    REFERENCE_CODE = "REFERENCE_CODE"
    MESSAGE = "MESSAGE"
    WALLET_OR_TRANSACTION = "WALLET_OR_TRANSACTION"
    QR_CODE = "QR_CODE"  # conteúdo já decodificado do QR; a imagem nunca chega aqui
    SEAL = "SEAL"
    SESSION_CODE = "SESSION_CODE"


class EntityType(StrEnum):
    REGISTRABLE_DOMAIN = "REGISTRABLE_DOMAIN"
    PHONE_E164 = "PHONE_E164"
    REFERENCE_CODE = "REFERENCE_CODE"
    SESSION_CODE = "SESSION_CODE"
    SEAL_CREDENTIAL = "SEAL_CREDENTIAL"
    PIX_EMV_PAYLOAD = "PIX_EMV_PAYLOAD"
    EVM_ADDRESS = "EVM_ADDRESS"
    EVM_TX_HASH = "EVM_TX_HASH"


# D-D7: só estes tipos podem acionar adaptadores de rede autorizados.
NETWORK_ELIGIBLE: Final = frozenset({EntityType.REGISTRABLE_DOMAIN, EntityType.EVM_ADDRESS,
                                     EntityType.EVM_TX_HASH})


class Origin(StrEnum):
    """Como o domínio apareceu: define o tipo do registro que o verifica."""
    URL = "URL"
    DOMAIN = "DOMAIN"
    EMAIL = "EMAIL"  # só o domínio vai à rede; a parte local nunca
    PIX_LOCATION = "PIX_LOCATION"  # host da URL de cobrança dinâmica


@dataclass(frozen=True)
class Entity:
    type: EntityType
    # Tipo e valor para a verificação local no registro; None quando não há tipo no registro.
    registry_type: ChannelType | None = None
    registry_value: str | None = None
    domain: RegistrableParts | None = None
    origin: Origin | None = None
    evm_value: str | None = None  # endereço ou hash, minúsculo
    chain_id_hint: int | None = None  # vindo de EIP-681
    pix: PixEmvPayload | None = None
    seal: SealCredential | None = None

    @property
    def network_eligible(self) -> bool:
        return self.type in NETWORK_ELIGIBLE


@dataclass(frozen=True)
class Extraction:
    kind: InputKind
    entities: tuple[Entity, ...]
    rejected: ReasonCode | None = None  # entrada inteira recusada, sem entidades
    notices: tuple[str, ...] = field(default=())


def _domain_entity(channel: ChannelType, normalized: str, origin: Origin) -> Entity | None:
    host = normalized
    if channel is ChannelType.URL_ORIGIN:
        host = normalized.removeprefix("https://").split(":", 1)[0]
    elif channel is ChannelType.EMAIL:
        host = normalized.rpartition("@")[2]
    parts = registrable_domain(host)
    if parts is None:
        return None
    return Entity(EntityType.REGISTRABLE_DOMAIN, channel, normalized, parts, origin)


def _normalized(channel: ChannelType, raw: str, parser: UrlParserPort) -> str:
    return normalize(channel, raw, parser).value


def _single(kind: InputKind, raw: str, parser: UrlParserPort) -> Extraction:
    channel, origin = {
        InputKind.LINK: (ChannelType.URL_ORIGIN, Origin.URL),
        InputKind.DOMAIN: (ChannelType.DOMAIN, Origin.DOMAIN),
        InputKind.EMAIL: (ChannelType.EMAIL, Origin.EMAIL),
    }[kind]
    try:
        value = _normalized(channel, raw, parser)
    except NormalizationError as error:
        return Extraction(kind, (), error.reason)
    entity = _domain_entity(channel, value, origin)
    return Extraction(kind, () if entity is None else (entity,),
                      None if entity is not None else ReasonCode.INPUT_INVALID)


def _evm(text: str, chain_hint: int | None = None) -> list[Entity]:
    found: list[Entity] = []
    for match in _TX_HASH.finditer(text):
        found.append(Entity(EntityType.EVM_TX_HASH, evm_value=match.group().lower(),
                            chain_id_hint=chain_hint))
    for match in _ADDRESS.finditer(text):
        found.append(Entity(EntityType.EVM_ADDRESS, ChannelType.WALLET, match.group(),
                            evm_value=match.group().lower(), chain_id_hint=chain_hint))
    return found


def _pix_entities(payload: str) -> list[Entity]:
    try:
        pix = parse_pix(payload)
    except PixParseError:
        return []
    entities = [Entity(EntityType.PIX_EMV_PAYLOAD, pix=pix)]
    if pix.location_host is not None:
        parts = registrable_domain(pix.location_host)
        if parts is not None:
            entities.append(Entity(EntityType.REGISTRABLE_DOMAIN, None, None, parts,
                                   Origin.PIX_LOCATION))
    return entities


def _message(text: str, parser: UrlParserPort, prefixes: tuple[str, ...]) -> list[Entity]:
    entities: list[Entity] = []
    # O payload Pix é tratado inteiro e localmente; a chave (e-mail, telefone) que está dentro
    # dele nunca vira outra entidade, nem um domínio que poderia ir à rede.
    pix_matches = list(_PIX_IN_TEXT.finditer(text))
    for match in pix_matches:
        text = text[:match.start()] + " " * (match.end() - match.start()) + text[match.end():]
    for item in extract(text, prefixes):
        try:
            value = _normalized(item.input_type, item.raw, parser)
        except NormalizationError:
            continue
        if item.input_type in (ChannelType.URL_ORIGIN, ChannelType.DOMAIN, ChannelType.EMAIL):
            origin = {ChannelType.URL_ORIGIN: Origin.URL, ChannelType.DOMAIN: Origin.DOMAIN,
                      ChannelType.EMAIL: Origin.EMAIL}[item.input_type]
            entity = _domain_entity(item.input_type, value, origin)
            if entity is not None:
                entities.append(entity)
        elif item.input_type is ChannelType.PHONE_TEST:
            entities.append(Entity(EntityType.PHONE_E164, ChannelType.PHONE_TEST, value))
        elif item.input_type is ChannelType.INSTITUTION_REFERENCE_CODE:
            entities.append(Entity(EntityType.REFERENCE_CODE,
                                   ChannelType.INSTITUTION_REFERENCE_CODE, value))
    seen_wallets = {e.registry_value for e in entities}
    entities += [e for e in _evm(text) if e.registry_value not in seen_wallets]
    for match in pix_matches:
        entities += _pix_entities(match.group())
    return entities


def _qr(content: str, parser: UrlParserPort, prefixes: tuple[str, ...]) -> list[Entity]:
    text = content.strip()
    if looks_like_pix(text):
        return _pix_entities(text)
    if text.lower().startswith("ethereum:"):
        match = _EIP681.match(text)
        if match is None:
            return []
        chain = int(match.group(2)) if match.group(2) else None
        return _evm(match.group(1), chain)
    if text.startswith(SEAL_PREFIX):
        return _seal(text)
    return _message(text, parser, prefixes)


def _seal(text: str) -> list[Entity]:
    try:
        return [Entity(EntityType.SEAL_CREDENTIAL, seal=parse_seal(text))]
    except SealParseError:
        return []


def session_code(raw: str) -> str | None:
    compact = re.sub(r"[\s\-]", "", unicodedata.normalize("NFKC", raw))
    if not compact.isascii():
        return None
    code = compact.upper()
    return code if _SESSION.fullmatch(code) else None


def _dedupe(entities: list[Entity]) -> tuple[Entity, ...]:
    seen: set[tuple[object, ...]] = set()
    unique = []
    for entity in entities:
        key = (entity.type, entity.registry_value, entity.evm_value,
               None if entity.domain is None else entity.domain.host,
               None if entity.pix is None else id(entity.pix))
        if key not in seen:
            seen.add(key)
            unique.append(entity)
    return tuple(unique)


def extract_entities(kind: InputKind, raw: str, parser: UrlParserPort,
                     code_prefixes: tuple[str, ...] = ()) -> Extraction:
    """Desmonta a entrada. Nunca abre rede; formato inválido vira `rejected`."""
    if len(raw) > MAX_INPUT or not raw.strip():
        return Extraction(kind, (), ReasonCode.INPUT_INVALID)
    if kind in (InputKind.LINK, InputKind.DOMAIN, InputKind.EMAIL):
        return _single(kind, raw, parser)
    entities: list[Entity]
    if kind is InputKind.PHONE:
        try:
            entities = [Entity(EntityType.PHONE_E164, ChannelType.PHONE_TEST,
                               _normalized(ChannelType.PHONE_TEST, raw, parser))]
        except NormalizationError as error:
            return Extraction(kind, (), error.reason)
    elif kind is InputKind.REFERENCE_CODE:
        try:
            entities = [Entity(EntityType.REFERENCE_CODE, ChannelType.INSTITUTION_REFERENCE_CODE,
                               _normalized(ChannelType.INSTITUTION_REFERENCE_CODE, raw, parser))]
        except NormalizationError as error:
            return Extraction(kind, (), error.reason)
    elif kind is InputKind.SESSION_CODE:
        code = session_code(raw)
        if code is None:
            return Extraction(kind, (), ReasonCode.INPUT_INVALID)
        entities = [Entity(EntityType.SESSION_CODE, None, code)]
    elif kind is InputKind.SEAL:
        entities = _seal(raw)
    elif kind is InputKind.WALLET_OR_TRANSACTION:
        text = raw.strip()
        entities = _evm(text) if _TX_HASH.fullmatch(text) or _ADDRESS.fullmatch(text) else []
    elif kind is InputKind.QR_CODE:
        entities = _qr(raw, parser, code_prefixes)
    else:
        entities = _message(raw, parser, code_prefixes)
    unique = _dedupe(entities)
    if not unique:
        reason = (ReasonCode.NO_IDENTIFIER_FOUND if kind in (InputKind.MESSAGE, InputKind.QR_CODE)
                  else ReasonCode.INPUT_INVALID)
        return Extraction(kind, (), reason)
    notices = ("IDENTIFIERS_TRUNCATED",) if len(unique) > MAX_ENTITIES else ()
    return Extraction(kind, unique[:MAX_ENTITIES], None, notices)
