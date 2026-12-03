"""Processos de autorização do Banco Central (ADR-0022): serviço OData `Processos_Autorizacao`.

Licença ODbL, confirmada nos metadados do portal (`odc-odbl`). O campo `CNPJInteressado` traz só a
RAIZ do CNPJ (8 dígitos, formato `99.999.999`), nunca o CNPJ completo: estes registros só geram
correspondência parcial. O campo `CPFInteressado` vem mascarado e é descartado. Atenção ao
significado: o conjunto
lista PROCESSOS DE AUTORIZAÇÃO EM ABERTO (pedidos ainda não decididos), não entidades autorizadas.
Constar dele não significa que a entidade possa funcionar; por isso o tipo é
`PROCESSO_AUTORIZACAO_EM_ABERTO` e nenhuma mensagem o trata como autorização.

Fluxo: `ProcessosAutorizacaoFuncionamentoEmAberto(dataBase='AAAA-MM')` devolve os processos do
mês (mês corrente ou, se ainda indisponível, o anterior); `SituacaoProcessosAutorizacao(numeroPE)`
devolve a situação de cada processo. Linhas com CPF (pessoa física) e linhas sem CNPJ saem na
fronteira do download e só entram como contagem: nome e CPF nunca chegam ao parser, ao hash, ao
banco nem aos logs.
"""

import json
import time
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from verity.shared.kernel.clock import ClockPort
from verity.trust.application.regulatory_model import (
    FetchedDataset,
    ParsedDataset,
    RegulatoryError,
)
from verity.trust.domain.cnpj import CnpjError, InvalidCnpjError, normalize_cnpj_root
from verity.trust.domain.regulatory import (
    Dataset,
    IngestionError,
    InstitutionType,
    RegulatoryRecord,
    RejectionReason,
)
from verity.trust.infrastructure.regulatory.egress import EgressClient, EgressError

BASE_URL = "https://olinda.bcb.gov.br/olinda/servico/Processos_Autorizacao/versao/v1/odata/"
MAX_SITUATION_ATTEMPTS = 3
PAUSE_SECONDS = 0.2
_REQUIRED_ROW_KEYS = frozenset(
    {
        "NumeroPE",
        "NomeInteressado",
        "CNPJInteressado",
        "CPFInteressado",
        "DataProtocolo",
        "SegmentoPretendido",
        "DataBase",
    }
)


def _month(moment: datetime, back: int = 0) -> str:
    year, month = moment.year, moment.month - back
    while month < 1:
        year, month = year - 1, month + 12
    return f"{year:04d}-{month:02d}"


def _json(body: bytes) -> dict[str, Any]:
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise RegulatoryError(IngestionError.INVALID_RESPONSE) from error
    if not isinstance(data, dict) or not isinstance(data.get("value"), list):
        raise RegulatoryError(IngestionError.SCHEMA_CHANGED)
    return data


class BcbFetcher:
    def __init__(
        self, client: EgressClient, clock: ClockPort, sleep: Callable[[float], None] = time.sleep
    ) -> None:
        self._client = client
        self._clock = clock
        self._sleep = sleep

    def _get(self, path: str) -> dict[str, Any]:
        try:
            return _json(self._client.get(BASE_URL + path, {"Accept": "application/json"}).body)
        except EgressError as error:
            raise RegulatoryError(IngestionError.SOURCE_UNAVAILABLE) from error

    def fetch(self, dataset: Dataset) -> FetchedDataset:
        if dataset is not Dataset.BCB_PROCESSOS_AUTORIZACAO:
            raise RegulatoryError(IngestionError.INVALID_FORMAT)
        now = self._clock.now()
        rows: list[Any] | None = None
        month = ""
        for back in (0, 1):  # o mês corrente pode ainda não ter dados (a fonte responde erro)
            month = _month(now, back)
            try:
                rows = self._get(
                    f"ProcessosAutorizacaoFuncionamentoEmAberto(dataBase=@dataBase)"
                    f"?@dataBase='{month}'&$format=json"
                )["value"]
                break
            except RegulatoryError as error:
                if back == 1 or error.code is not IngestionError.SOURCE_UNAVAILABLE:
                    raise
        if rows is None:
            raise RegulatoryError(IngestionError.SOURCE_UNAVAILABLE)
        kept: list[dict[str, Any]] = []
        natural_persons = without_identifier = 0
        for row in rows:
            if not isinstance(row, dict) or not set(row) >= _REQUIRED_ROW_KEYS:
                raise RegulatoryError(IngestionError.SCHEMA_CHANGED)
            if str(row.get("CPFInteressado") or "").strip():
                natural_persons += 1  # pessoa física: nome e CPF são descartados aqui
                continue
            if not str(row.get("CNPJInteressado") or "").strip():
                without_identifier += 1
                continue
            wanted = sorted(_REQUIRED_ROW_KEYS - {"CPFInteressado"})
            kept.append({key: row.get(key) for key in wanted})
        for row in kept:
            row["Situacao"] = self._situation(row["NumeroPE"])
            self._sleep(PAUSE_SECONDS)
        document = {
            "month": month,
            "total_rows": len(rows),
            "natural_persons": natural_persons,
            "without_identifier": without_identifier,
            "rows": kept,
        }
        body = json.dumps(document, ensure_ascii=False, sort_keys=True).encode("utf-8")
        return FetchedDataset(body, None, None)

    def _situation(self, number: object) -> str | None:
        if not isinstance(number, int):
            raise RegulatoryError(IngestionError.SCHEMA_CHANGED)
        path = f"SituacaoProcessosAutorizacao(numeroPE=@numeroPE)?@numeroPE={number}&$format=json"
        for attempt in range(MAX_SITUATION_ATTEMPTS):
            try:
                values = self._get(path)["value"]
                break
            except RegulatoryError as error:
                if error.code is not IngestionError.SOURCE_UNAVAILABLE or (
                    attempt == MAX_SITUATION_ATTEMPTS - 1
                ):
                    raise
                self._sleep(1.0 * (attempt + 1))
        if not values:
            return None
        first = values[0]
        if not isinstance(first, dict) or "Situacao" not in first:
            raise RegulatoryError(IngestionError.SCHEMA_CHANGED)
        situation = str(first["Situacao"] or "").strip()
        return situation or None


def _br_date(value: object) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    return datetime.strptime(text, "%d/%m/%Y").date()  # ValueError = INVALID_DATE


def parse_bcb(content: bytes) -> ParsedDataset:
    try:
        document = json.loads(content.decode("utf-8"))
        rows = document["rows"]
        total = int(document["total_rows"])
        natural = int(document["natural_persons"])
        without = int(document["without_identifier"])
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as error:
        raise RegulatoryError(IngestionError.INVALID_FORMAT) from error
    if not isinstance(rows, list):
        raise RegulatoryError(IngestionError.SCHEMA_CHANGED)

    records: dict[str, RegulatoryRecord] = {}
    rejections: dict[str, int] = {}
    if natural:
        rejections[RejectionReason.NATURAL_PERSON.value] = natural
    if without:
        rejections[RejectionReason.NO_IDENTIFIER_IN_SOURCE.value] = without

    def reject(reason: RejectionReason) -> None:
        rejections[reason.value] = rejections.get(reason.value, 0) + 1

    reference: date | None = None
    for row in rows:
        try:
            root = normalize_cnpj_root(str(row.get("CNPJInteressado") or ""))
        except InvalidCnpjError as error:
            reject(
                RejectionReason.MISSING_CNPJ
                if error.reason is CnpjError.EMPTY
                else RejectionReason.INVALID_CNPJ
            )
            continue
        name = " ".join(str(row.get("NomeInteressado") or "").split())
        if not name:
            reject(RejectionReason.MISSING_NAME)
            continue
        try:
            filed = _br_date(row.get("DataProtocolo"))
            reference = _br_date(row.get("DataBase")) or reference
        except ValueError:
            reject(RejectionReason.INVALID_DATE)
            continue
        status = " ".join(str(row.get("Situacao") or "").split()) or None
        segment = " ".join(str(row.get("SegmentoPretendido") or "").split()) or None
        record = RegulatoryRecord(
            cnpj_root=root,
            cnpj_full=None,
            legal_name=name,
            trade_name=None,
            institution_type=InstitutionType.PROCESSO_AUTORIZACAO_EM_ABERTO,
            regulatory_category=segment,
            regulatory_status_raw=status,
            secondary_status_raw=None,
            dataset=Dataset.BCB_PROCESSOS_AUTORIZACAO,
            source_record_key=f"PE{row.get('NumeroPE')}",
            valid_from=filed,
            valid_until=None,
        )
        if record.key in records:
            raise RegulatoryError(IngestionError.DUPLICATE_KEYS)
        records[record.key] = record
    return ParsedDataset(tuple(records.values()), total, rejections, reference)


class BcbParser:
    def parse(self, dataset: Dataset, content: bytes) -> ParsedDataset:
        if dataset is not Dataset.BCB_PROCESSOS_AUTORIZACAO:
            raise RegulatoryError(IngestionError.INVALID_FORMAT)
        return parse_bcb(content)
