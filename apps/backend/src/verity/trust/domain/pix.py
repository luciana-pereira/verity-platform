"""Parser local de payload Pix EMV (BR Code) com CRC16 (ADR-0028).

Somente leitura e sem rede: desmonta os campos TLV do padrão EMV QRCPS usado pelo BR Code do
Banco Central e confere o CRC16-CCITT (polinômio 0x1021, valor inicial 0xFFFF) do campo 63.
Nada do payload sai da VERITY. A chave Pix nunca é devolvida: só o tipo dela; e o CNPJ, quando
a chave é CNPJ, para consulta à base local (ADR-0022). Nome do recebedor e cidade não são
devolvidos (podem ser de pessoa física).

Validar o formato não diz quem recebe nem se a cobrança é legítima.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from verity.trust.domain.cnpj import InvalidCnpjError, normalize_cnpj

MAX_PAYLOAD: Final = 512
PIX_GUI: Final = "br.gov.bcb.pix"
_EMAIL: Final = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_PHONE: Final = re.compile(r"\+[1-9][0-9]{7,14}")
_EVP: Final = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_AMOUNT: Final = re.compile(r"(0|[1-9][0-9]{0,9})(\.[0-9]{1,2})?")


class PixKeyType(StrEnum):
    CPF = "CPF"
    CNPJ = "CNPJ"
    EMAIL = "EMAIL"
    PHONE = "PHONE"
    RANDOM = "RANDOM"  # EVP
    UNKNOWN = "UNKNOWN"
    NONE = "NONE"  # cobrança dinâmica só com URL


class PixError(StrEnum):
    TOO_LONG = "PIX_TOO_LONG"
    MALFORMED_TLV = "PIX_MALFORMED_TLV"
    NOT_PIX = "PIX_NOT_BR_CODE"
    CRC_MISSING = "PIX_CRC_MISSING"


class PixParseError(ValueError):
    def __init__(self, reason: PixError) -> None:
        super().__init__(reason.value)
        self.reason = reason


@dataclass(frozen=True)
class PixEmvPayload:
    crc_valid: bool
    dynamic: bool  # campo 01 = 12 (uso único) ou URL de cobrança
    key_type: PixKeyType
    key_cnpj: str | None  # só os 14 dígitos, quando a chave é CNPJ válido
    location_host: str | None  # host da URL de cobrança dinâmica (campo 26.25), se houver
    amount_cents: int | None  # valor em centavos (inteiro), se informado
    currency_brl: bool
    country_br: bool
    merchant_name_present: bool
    txid_present: bool


def crc16_ccitt(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def _tlv(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    i = 0
    while i < len(text):
        if i + 4 > len(text) or not text[i:i + 4].isdigit():
            raise PixParseError(PixError.MALFORMED_TLV)
        tag, size = text[i:i + 2], int(text[i + 2:i + 4])
        value = text[i + 4:i + 4 + size]
        if len(value) != size or tag in fields:
            raise PixParseError(PixError.MALFORMED_TLV)
        fields[tag] = value
        i += 4 + size
    return fields


def looks_like_pix(text: str) -> bool:
    return text.startswith("000201") and PIX_GUI in text.lower() and "6304" in text


def _key_type(key: str) -> tuple[PixKeyType, str | None]:
    digits = key.strip()
    if digits.isdigit() and len(digits) == 11:
        return PixKeyType.CPF, None
    if digits.isdigit() and len(digits) == 14:
        try:
            return PixKeyType.CNPJ, normalize_cnpj(digits).full
        except InvalidCnpjError:
            return PixKeyType.UNKNOWN, None
    if _PHONE.fullmatch(digits):
        return PixKeyType.PHONE, None
    if _EMAIL.fullmatch(digits):
        return PixKeyType.EMAIL, None
    if _EVP.fullmatch(digits.lower()):
        return PixKeyType.RANDOM, None
    return PixKeyType.UNKNOWN, None


def _location_host(url: str) -> str | None:
    host = url.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower()
    return host if host and re.fullmatch(r"[a-z0-9.-]{1,253}", host) and "." in host else None


def parse_pix(text: str) -> PixEmvPayload:
    payload = text.strip()
    if len(payload) > MAX_PAYLOAD:
        raise PixParseError(PixError.TOO_LONG)
    if not payload.isascii() or not payload.isprintable():
        raise PixParseError(PixError.MALFORMED_TLV)
    fields = _tlv(payload)
    if fields.get("00") != "01" or "26" not in fields:
        raise PixParseError(PixError.NOT_PIX)
    crc_field = fields.get("63")
    if crc_field is None or not payload.endswith("6304" + crc_field) or len(crc_field) != 4:
        raise PixParseError(PixError.CRC_MISSING)
    expected = crc16_ccitt(payload[:-4].encode("ascii"))
    account = _tlv(fields["26"])
    if account.get("00", "").lower() != PIX_GUI:
        raise PixParseError(PixError.NOT_PIX)
    key = account.get("01")
    url = account.get("25")
    key_type, cnpj = (PixKeyType.NONE, None) if key is None else _key_type(key)
    amount = fields.get("54")
    cents = None
    if amount is not None and _AMOUNT.fullmatch(amount):
        whole, _, frac = amount.partition(".")
        cents = int(whole) * 100 + int((frac + "00")[:2])
    extra = _tlv(fields["62"]) if "62" in fields else {}
    return PixEmvPayload(
        crc_valid=format(expected, "04X") == crc_field.upper(),
        dynamic=fields.get("01") == "12" or url is not None,
        key_type=key_type, key_cnpj=cnpj,
        location_host=None if url is None else _location_host(url),
        amount_cents=cents, currency_brl=fields.get("53") == "986",
        country_br=fields.get("58") == "BR", merchant_name_present=bool(fields.get("59")),
        txid_present=bool(extra.get("05")) and extra.get("05") != "***")
