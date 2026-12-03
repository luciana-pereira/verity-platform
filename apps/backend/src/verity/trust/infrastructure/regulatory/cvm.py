"""Conjuntos da CVM aprovados (ADR-0022): Participantes Intermediários e Companhias Abertas.

Formato observado em 2026-12-02: CSV com separador `;`, quebra de linha CRLF, codificação
ISO-8859-1 (não UTF-8), sem BOM, CNPJ formatado e datas AAAA-MM-DD. Licença ODbL, confirmada nos
metadados do portal (`odc-odbl`). O ZIP de Intermediários traz também `cad_intermed_resp.csv`
(responsáveis, dados pessoais): esse arquivo NUNCA é lido. Só as colunas listadas abaixo são
usadas; contatos, endereços, auditor e responsáveis são ignorados.
"""

import csv
import io
import zipfile
from collections.abc import Callable
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime

from verity.trust.application.regulatory_model import (
    FetchedDataset,
    ParsedDataset,
    RegulatoryError,
)
from verity.trust.domain.cnpj import CnpjError, InvalidCnpjError, normalize_cnpj
from verity.trust.domain.regulatory import (
    Dataset,
    IngestionError,
    InstitutionType,
    RegulatoryRecord,
    RejectionReason,
)
from verity.trust.infrastructure.regulatory.egress import EgressClient, EgressError

CVM_URLS = {
    Dataset.CVM_INTERMED: "https://dados.cvm.gov.br/dados/INTERMED/CAD/DADOS/cad_intermed.zip",
    Dataset.CVM_CIA_ABERTA: "https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv",
}
INTERMED_MEMBER = "cad_intermed.csv"
MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
ZIP_MAGIC = b"PK\x03\x04"

REQUIRED_COLUMNS = {
    Dataset.CVM_INTERMED: frozenset(
        {
            "TP_PARTIC",
            "CNPJ",
            "DENOM_SOCIAL",
            "DENOM_COMERC",
            "DT_REG",
            "DT_CANCEL",
            "SIT",
            "CD_CVM",
        }
    ),
    Dataset.CVM_CIA_ABERTA: frozenset(
        {
            "CNPJ_CIA",
            "DENOM_SOCIAL",
            "DENOM_COMERC",
            "DT_REG",
            "DT_CANCEL",
            "SIT",
            "CD_CVM",
            "TP_MERC",
            "CATEG_REG",
            "SIT_EMISSOR",
        }
    ),
}


class CvmFetcher:
    def __init__(self, client: EgressClient) -> None:
        self._client = client

    def fetch(self, dataset: Dataset) -> FetchedDataset:
        url = CVM_URLS.get(dataset)
        if url is None:
            raise RegulatoryError(IngestionError.INVALID_FORMAT)
        try:
            response = self._client.get(url)
        except EgressError as error:
            raise RegulatoryError(IngestionError.SOURCE_UNAVAILABLE) from error
        if not response.body:
            raise RegulatoryError(IngestionError.INVALID_RESPONSE)
        declared = response.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) != len(response.body):
            raise RegulatoryError(IngestionError.INVALID_RESPONSE)  # resposta truncada
        if dataset is Dataset.CVM_INTERMED and not response.body.startswith(ZIP_MAGIC):
            raise RegulatoryError(IngestionError.CORRUPT_ARCHIVE)
        modified = _parse_http_date(response.headers.get("last-modified"))
        return FetchedDataset(response.body, modified, modified.date() if modified else None)


def _parse_http_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        moment = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return moment.astimezone(UTC) if moment.tzinfo else moment.replace(tzinfo=UTC)


def decode_cvm_text(raw: bytes) -> str:
    """ISO-8859-1 é a codificação esperada. UTF-8 válido com acentos, BOM ou bytes de controle
    C1 indicam que a fonte mudou de codificação: a carga é recusada em vez de gravar texto
    corrompido."""
    if raw.startswith(b"\xef\xbb\xbf"):
        raise RegulatoryError(IngestionError.UNEXPECTED_ENCODING)
    if any(0x80 <= byte <= 0x9F for byte in raw):
        raise RegulatoryError(IngestionError.UNEXPECTED_ENCODING)
    if any(byte >= 0x80 for byte in raw):
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            raise RegulatoryError(IngestionError.UNEXPECTED_ENCODING)
    return raw.decode("latin-1")


def extract_intermed_csv(content: bytes) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            try:
                info = archive.getinfo(INTERMED_MEMBER)
            except KeyError as error:
                raise RegulatoryError(IngestionError.SCHEMA_CHANGED) from error
            if info.file_size > MAX_UNCOMPRESSED_BYTES:
                raise RegulatoryError(IngestionError.INVALID_FORMAT)
            return archive.read(info)
    except zipfile.BadZipFile as error:
        raise RegulatoryError(IngestionError.CORRUPT_ARCHIVE) from error


def _clean(value: str | None) -> str | None:
    text = " ".join((value or "").split())
    return text or None


def _date(value: str | None) -> date | None:
    text = (value or "").strip()
    if not text:
        return None
    return date.fromisoformat(text)  # ValueError = INVALID_DATE


def _rows(text: str, required: frozenset[str]) -> csv.DictReader[str]:
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=";")
    if reader.fieldnames is None or not required <= set(reader.fieldnames):
        raise RegulatoryError(IngestionError.SCHEMA_CHANGED)
    return reader


def parse_cvm(dataset: Dataset, content: bytes) -> ParsedDataset:
    if dataset is Dataset.CVM_INTERMED:
        raw = extract_intermed_csv(content)
        cnpj_column, kind = "CNPJ", InstitutionType.PARTICIPANTE_INTERMEDIARIO
    elif dataset is Dataset.CVM_CIA_ABERTA:
        raw, cnpj_column, kind = content, "CNPJ_CIA", InstitutionType.COMPANHIA_ABERTA
    else:
        raise RegulatoryError(IngestionError.INVALID_FORMAT)
    reader = _rows(decode_cvm_text(raw), REQUIRED_COLUMNS[dataset])

    records: dict[str, RegulatoryRecord] = {}
    rejections: dict[str, int] = {}
    read = 0

    def reject(reason: RejectionReason) -> None:
        rejections[reason.value] = rejections.get(reason.value, 0) + 1

    for row in reader:
        read += 1
        raw_cnpj = (row.get(cnpj_column) or "").strip()
        try:
            cnpj = normalize_cnpj(raw_cnpj)
        except InvalidCnpjError as error:
            reject(
                RejectionReason.MISSING_CNPJ
                if error.reason is CnpjError.EMPTY
                else RejectionReason.INVALID_CNPJ
            )
            continue
        name = _clean(row.get("DENOM_SOCIAL"))
        if name is None:
            reject(RejectionReason.MISSING_NAME)
            continue
        try:
            valid_from, valid_until = _date(row.get("DT_REG")), _date(row.get("DT_CANCEL"))
        except ValueError:
            reject(RejectionReason.INVALID_DATE)
            continue
        code = (row.get("CD_CVM") or "").strip()
        if dataset is Dataset.CVM_INTERMED:
            category = _clean(row.get("TP_PARTIC"))
            secondary = None
            record_key = f"{cnpj.full}|{category or ''}|{code}"
        else:
            category = _clean(row.get("CATEG_REG"))
            secondary = _clean(row.get("SIT_EMISSOR"))
            record_key = f"{cnpj.full}|{code}|{_clean(row.get('TP_MERC')) or ''}"
        record = RegulatoryRecord(
            cnpj_root=cnpj.root,
            cnpj_full=cnpj.full,
            legal_name=name,
            trade_name=_clean(row.get("DENOM_COMERC")),
            institution_type=kind,
            regulatory_category=category,
            regulatory_status_raw=_clean(row.get("SIT")),
            secondary_status_raw=secondary,
            dataset=dataset,
            source_record_key=record_key[:120],
            valid_from=valid_from,
            valid_until=valid_until,
        )
        if record.key in records:
            raise RegulatoryError(IngestionError.DUPLICATE_KEYS)
        records[record.key] = record
    return ParsedDataset(tuple(records.values()), read, rejections)


class CvmParser:
    """`RegulatoryParser` dos conjuntos da CVM."""

    def parse(self, dataset: Dataset, content: bytes) -> ParsedDataset:
        return parse_cvm(dataset, content)


Parse = Callable[[Dataset, bytes], ParsedDataset]
