"""IdentifierNormalizer (ADR-0010; docs/domain/trust-identity.md §6).

Correspondência posterior é por igualdade exata do valor normalizado (I-TR-11).
Hosts IP são recusados (D-F2-4). Sinais Unicode ficam em `signals.py`.
"""

import re
import unicodedata
from typing import Final

from verity.trust.domain.model import SUPPORTED_INPUT_TYPES, ChannelType, NormalizedIdentifier
from verity.trust.domain.ports import Keccak256Port, UrlParseError, UrlParserPort
from verity.trust.domain.reason_codes import ReasonCode

MAX_INPUT_LENGTH: Final = 2048  # P-TR-04
MAX_CHAIN_ID: Final = 2**32  # mesmo limite do contrato HTTP (`chain_id`)
_WALLET: Final = re.compile(r"0x[0-9a-fA-F]{40}")
MAX_EMAIL_LOCAL: Final = 64
_HOST_FORBIDDEN: Final = re.compile(r"[\s/?#@:\[\]\\\x00-\x1f\x7f]")
_LOCAL_FORBIDDEN: Final = re.compile(r"[\s\"<>()\[\]\\,;:@\x00-\x1f\x7f]")
_CONTROL: Final = re.compile(r"[\x00-\x1f\x7f]")
_PHONE_SEPARATORS: Final = re.compile(r"[ ().-]")
_E164: Final = re.compile(r"\+[1-9][0-9]{1,14}")
CODE_MIN_LENGTH: Final = 6  # P-TR-07 (D-2B-2)
CODE_MAX_LENGTH: Final = 32
_CODE: Final = re.compile(rf"[A-Z0-9]{{{CODE_MIN_LENGTH},{CODE_MAX_LENGTH}}}")
# Espaços (inclusive o NBSP, que o NFKC converte em espaço) e hífens usados como separador.
_CODE_SEPARATORS: Final = re.compile(r"[\s\-\u2010-\u2015\u2212]")


class NormalizationError(ValueError):
    def __init__(self, reason: ReasonCode) -> None:
        super().__init__(reason.value)
        self.reason = reason


def _fail(reason: ReasonCode) -> NormalizationError:
    return NormalizationError(reason)


def _host(hostname: str) -> str:
    """Remove um único ponto final e recusa rótulos vazios."""
    host = hostname[:-1] if hostname.endswith(".") else hostname
    if not host or any(label == "" for label in host.split(".")):
        raise _fail(ReasonCode.INPUT_INVALID)
    return host


def _normalize_domain(raw: str, parser: UrlParserPort) -> str:
    if _HOST_FORBIDDEN.search(raw):
        raise _fail(ReasonCode.INPUT_INVALID)
    try:
        parsed = parser.parse(f"https://{raw}/")
    except UrlParseError as error:
        raise _fail(ReasonCode.NORMALIZATION_FAILED) from error
    if parsed.is_ip:
        raise _fail(ReasonCode.INPUT_INVALID)
    return _host(parsed.hostname)


def _normalize_url_origin(raw: str, parser: UrlParserPort) -> str:
    # O WHATWG remove tab e quebra de linha no meio da URL; aqui isso é entrada inválida,
    # para que um caractere oculto não produza correspondência.
    if _CONTROL.search(raw):
        raise _fail(ReasonCode.INPUT_INVALID)
    try:
        parsed = parser.parse(raw)
    except UrlParseError as error:
        raise _fail(ReasonCode.INPUT_INVALID) from error
    if parsed.scheme != "https":
        raise _fail(ReasonCode.UNSUPPORTED_SCHEME)
    if parsed.username or parsed.password:
        raise _fail(ReasonCode.USERINFO_PRESENT)
    if parsed.is_ip:
        raise _fail(ReasonCode.INPUT_INVALID)
    host = _host(parsed.hostname)
    # O parser WHATWG já omite a porta padrão 443; porta explícita diferente é identidade.
    return f"https://{host}:{parsed.port}" if parsed.port else f"https://{host}"


def _normalize_email(raw: str, parser: UrlParserPort) -> str:
    local, separator, domain = raw.rpartition("@")
    if (not separator or not local or len(local) > MAX_EMAIL_LOCAL
            or _LOCAL_FORBIDDEN.search(local)):
        raise _fail(ReasonCode.INPUT_INVALID)
    # Parte local preservada; domínio normalizado como host (ADR-0010).
    return f"{local}@{_normalize_domain(domain, parser)}"


def _normalize_phone(raw: str) -> str:
    compact = _PHONE_SEPARATORS.sub("", raw)
    if not _E164.fullmatch(compact):
        raise _fail(ReasonCode.INPUT_INVALID)
    return compact


def normalize_reference_code(raw: str) -> str:
    """Código de referência (design §3.2, P-TR-07).

    NFKC, remoção de espaços e hífens separadores, maiúsculas, conjunto final [A-Z0-9].
    Depois do NFKC o texto precisa ser ASCII: mapeamentos de caixa fora do ASCII (U+00DF
    para "SS", U+0131 e U+017F para "I" e "S") não são aceitos, para que grafias diferentes
    não virem o mesmo código.
    """
    compact = _CODE_SEPARATORS.sub("", unicodedata.normalize("NFKC", raw))
    if not compact.isascii():
        raise _fail(ReasonCode.INPUT_INVALID)
    code = compact.upper()
    if not _CODE.fullmatch(code):
        raise _fail(ReasonCode.INPUT_INVALID)
    return code


def eip55(address_hex40: str, keccak: Keccak256Port) -> str:
    """Endereço com o checksum EIP-55, a partir dos 40 dígitos hexadecimais minúsculos."""
    digest = keccak(address_hex40.encode("ascii")).hex()
    return "0x" + "".join(c.upper() if c.isalpha() and int(digest[i], 16) >= 8 else c
                          for i, c in enumerate(address_hex40))


def _normalize_wallet(raw: str, chain_id: int | None,
                      keccak: Keccak256Port | None) -> NormalizedIdentifier:
    """D-2B-7 (revisada): EIP-55 obrigatório e rede obrigatória. Endereço só em minúsculas ou
    só em maiúsculas não tem checksum e é recusado: um erro de digitação passaria sem aviso.
    O valor normalizado é o endereço em minúsculas, igual ao gravado no registro."""
    if keccak is None:  # composição sem Keccak-256: o tipo continua indisponível
        raise _fail(ReasonCode.INPUT_TYPE_NOT_SUPPORTED)
    if not _WALLET.fullmatch(raw):
        raise _fail(ReasonCode.INPUT_INVALID)
    body = raw[2:]
    if eip55(body.lower(), keccak) != raw:
        raise _fail(ReasonCode.ADDRESS_CHECKSUM_INVALID)
    if chain_id is None:
        raise _fail(ReasonCode.CHAIN_ID_REQUIRED)
    if isinstance(chain_id, bool) or not isinstance(chain_id, int) \
            or not 1 <= chain_id <= MAX_CHAIN_ID:
        raise _fail(ReasonCode.INPUT_INVALID)
    return NormalizedIdentifier(ChannelType.WALLET, "0x" + body.lower(), chain_id)


def normalize(channel_type: ChannelType, raw: str, parser: UrlParserPort, *,
              chain_id: int | None = None,
              keccak: Keccak256Port | None = None) -> NormalizedIdentifier:
    """Normaliza a entrada ou lança `NormalizationError` com o motivo. `chain_id` e `keccak`
    só são usados para WALLET."""
    if channel_type is ChannelType.WALLET:
        if len(raw) > MAX_INPUT_LENGTH:
            raise _fail(ReasonCode.INPUT_INVALID)
        return _normalize_wallet(raw.strip(), chain_id, keccak)
    if channel_type not in SUPPORTED_INPUT_TYPES:
        raise _fail(ReasonCode.INPUT_INVALID)
    if len(raw) > MAX_INPUT_LENGTH:
        raise _fail(ReasonCode.INPUT_INVALID)
    text = raw.strip()
    if not text:
        raise _fail(ReasonCode.INPUT_INVALID)
    if channel_type is ChannelType.URL_ORIGIN:
        value = _normalize_url_origin(text, parser)
    elif channel_type is ChannelType.DOMAIN:
        value = _normalize_domain(text, parser)
    elif channel_type is ChannelType.EMAIL:
        value = _normalize_email(text, parser)
    elif channel_type is ChannelType.INSTITUTION_REFERENCE_CODE:
        value = normalize_reference_code(text)
    else:
        value = _normalize_phone(text)
    return NormalizedIdentifier(channel_type, value)
