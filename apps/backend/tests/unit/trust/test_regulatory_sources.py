import io
import json
import zipfile
from dataclasses import fields

import pytest

from tests.regulatory_support import (
    CIA_COLUMNS,
    INTERMED_COLUMNS,
    SENTINEL_CPF,
    SENTINEL_EMAIL,
    SENTINEL_PERSON,
    bcb_document,
    bcb_row,
    cia_csv,
    cia_row,
    csv_bytes,
    formatted,
    formatted_root,
    intermed_row,
    intermed_zip,
    make_cnpj,
)
from tests.support import FixedClock
from verity.trust.application.regulatory_model import RegulatoryError
from verity.trust.domain.regulatory import (
    Dataset,
    IngestionError,
    InstitutionType,
    RegulatoryRecord,
)
from verity.trust.infrastructure.regulatory import cvm
from verity.trust.infrastructure.regulatory.bcb import BcbFetcher, parse_bcb
from verity.trust.infrastructure.regulatory.cvm import CvmFetcher, parse_cvm
from verity.trust.infrastructure.regulatory.egress import (
    EgressCode,
    EgressError,
    HttpResponse,
)

A = make_cnpj("112223330001")
B = make_cnpj("112223330002")  # mesma raiz, outro estabelecimento
C = make_cnpj("445556660001")


def _code(error: pytest.ExceptionInfo[RegulatoryError]) -> IngestionError:
    return error.value.code


# --- CVM: Participantes Intermediários -----------------------------------------------------


def test_intermed_reads_only_the_main_file_and_keeps_the_source_status() -> None:
    zipped = intermed_zip([intermed_row(A, "CORRETORA ÁGUIA INTERMEDIAÇÃO S.A.")])
    parsed = parse_cvm(Dataset.CVM_INTERMED, zipped)
    [record] = parsed.records
    assert record.legal_name == "CORRETORA ÁGUIA INTERMEDIAÇÃO S.A."  # ISO-8859-1 lido certo
    assert (record.cnpj_full, record.cnpj_root) == (A, A[:8])
    assert record.institution_type is InstitutionType.PARTICIPANTE_INTERMEDIARIO
    assert record.regulatory_category == "CORRETORAS"
    assert record.regulatory_status_raw == "EM FUNCIONAMENTO NORMAL"
    assert record.trade_name == "ALFA"
    assert str(record.valid_from) == "2005-11-25" and record.valid_until is None
    assert parsed.read == 1 and parsed.rejections == {}


def test_no_personal_or_contact_data_reaches_the_records() -> None:
    parsed = parse_cvm(Dataset.CVM_INTERMED, intermed_zip([intermed_row(A)]))
    dump = repr(parsed)
    assert SENTINEL_PERSON not in dump and SENTINEL_EMAIL not in dump
    allowed = {field.name for field in fields(RegulatoryRecord)}
    assert allowed.isdisjoint({"email", "phone", "address", "responsible", "cpf", "auditor"})


def test_the_responsible_persons_file_is_never_read() -> None:
    # O arquivo de responsáveis é inválido de propósito: se fosse aberto, a carga falharia.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("cad_intermed.csv", csv_bytes(INTERMED_COLUMNS, [intermed_row(A)]))
        archive.writestr("cad_intermed_resp.csv", b"\xff\xfe nao e csv " + SENTINEL_PERSON.encode())
    parsed = parse_cvm(Dataset.CVM_INTERMED, buffer.getvalue())
    assert len(parsed.records) == 1 and SENTINEL_PERSON not in repr(parsed)


def test_same_company_with_several_participant_types_keeps_one_record_each() -> None:
    rows = [
        intermed_row(A),
        intermed_row(A, TP_PARTIC="DISTRIBUIDORAS", CD_CVM="1002"),
        intermed_row(B, CD_CVM="1003"),
    ]
    records = parse_cvm(Dataset.CVM_INTERMED, intermed_zip(rows)).records
    assert len({record.key for record in records}) == 3
    assert {record.cnpj_full for record in records} == {A, B}  # matriz e filial distintas
    assert {record.cnpj_root for record in records} == {A[:8]}


def test_rejections_are_counted_by_reason_without_values() -> None:
    rows = [
        intermed_row(A),
        {**intermed_row(B), "CNPJ": formatted(B)[:-1] + "0", "CD_CVM": "2"},  # dígito inválido
        {**intermed_row(C), "CNPJ": "", "CD_CVM": "3"},
        {**intermed_row(make_cnpj("777888990001")), "DENOM_SOCIAL": "", "CD_CVM": "4"},
        {**intermed_row(make_cnpj("888999000001")), "DT_REG": "31/12/2020", "CD_CVM": "5"},
    ]
    parsed = parse_cvm(Dataset.CVM_INTERMED, intermed_zip(rows))
    assert len(parsed.records) == 1 and parsed.read == 5
    assert parsed.rejections == {
        "INVALID_CNPJ": 1,
        "MISSING_CNPJ": 1,
        "MISSING_NAME": 1,
        "INVALID_DATE": 1,
    }


def test_duplicate_keys_are_an_integrity_failure() -> None:
    with pytest.raises(RegulatoryError) as error:
        parse_cvm(Dataset.CVM_INTERMED, intermed_zip([intermed_row(A), intermed_row(A)]))
    assert _code(error) is IngestionError.DUPLICATE_KEYS


@pytest.mark.parametrize(
    "payload",
    [b"PK\x03\x04isto-nao-e-um-zip", b"", b"texto qualquer"],
)
def test_corrupted_archive_is_rejected(payload: bytes) -> None:
    with pytest.raises(RegulatoryError) as error:
        parse_cvm(Dataset.CVM_INTERMED, payload)
    assert _code(error) is IngestionError.CORRUPT_ARCHIVE


def test_truncated_archive_is_rejected() -> None:
    good = intermed_zip([intermed_row(A)])
    with pytest.raises(RegulatoryError) as error:
        parse_cvm(Dataset.CVM_INTERMED, good[: len(good) // 2])
    assert _code(error) is IngestionError.CORRUPT_ARCHIVE


def test_archive_without_the_expected_member_is_a_schema_change() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("outro_nome.csv", csv_bytes(INTERMED_COLUMNS, [intermed_row(A)]))
    with pytest.raises(RegulatoryError) as error:
        parse_cvm(Dataset.CVM_INTERMED, buffer.getvalue())
    assert _code(error) is IngestionError.SCHEMA_CHANGED


def test_oversized_member_is_refused_before_extraction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cvm, "MAX_UNCOMPRESSED_BYTES", 100)
    with pytest.raises(RegulatoryError) as error:
        parse_cvm(Dataset.CVM_INTERMED, intermed_zip([intermed_row(A)]))
    assert _code(error) is IngestionError.INVALID_FORMAT


@pytest.mark.parametrize("dropped", ["SIT", "CNPJ", "DENOM_SOCIAL", "CD_CVM"])
def test_missing_required_column_is_a_schema_change(dropped: str) -> None:
    columns = [c for c in INTERMED_COLUMNS if c != dropped]
    rows = [{k: v for k, v in intermed_row(A).items() if k != dropped}]
    with pytest.raises(RegulatoryError) as error:
        parse_cvm(Dataset.CVM_INTERMED, intermed_zip(rows, columns=columns, with_resp=False))
    assert _code(error) is IngestionError.SCHEMA_CHANGED


def test_extra_columns_added_by_the_source_are_tolerated_and_ignored() -> None:
    columns = [*INTERMED_COLUMNS, "NOVA_COLUNA"]
    rows = [{**intermed_row(A), "NOVA_COLUNA": "x"}]
    assert len(parse_cvm(Dataset.CVM_INTERMED, intermed_zip(rows, columns=columns)).records) == 1


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_unexpected_utf8_encoding_is_refused(encoding: str) -> None:
    zipped = intermed_zip([intermed_row(A, "CORRETORA ÁGUIA S.A.")], encoding=encoding)
    with pytest.raises(RegulatoryError) as error:
        parse_cvm(Dataset.CVM_INTERMED, zipped)
    assert _code(error) is IngestionError.UNEXPECTED_ENCODING


def test_cp1252_control_range_bytes_are_refused() -> None:
    text = csv_bytes(INTERMED_COLUMNS, [intermed_row(A, "CORRETORA “ALFA” S.A.")], "cp1252")
    with pytest.raises(RegulatoryError) as error:
        parse_cvm(Dataset.CVM_INTERMED, text and intermed_zip_raw(text))
    assert _code(error) is IngestionError.UNEXPECTED_ENCODING


def intermed_zip_raw(csv_content: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("cad_intermed.csv", csv_content)
    return buffer.getvalue()


# --- CVM: Companhias Abertas ---------------------------------------------------------------


def test_cia_aberta_keeps_both_original_statuses_and_ignores_responsible_and_auditor() -> None:
    parsed = parse_cvm(
        Dataset.CVM_CIA_ABERTA, cia_csv([cia_row(A, SIT="SUSPENSO(A) - DECISÃO ADM")])
    )
    [record] = parsed.records
    assert record.regulatory_status_raw == "SUSPENSO(A) - DECISÃO ADM"
    assert record.secondary_status_raw == "FASE OPERACIONAL"
    assert record.regulatory_category == "Categoria A"
    assert record.institution_type is InstitutionType.COMPANHIA_ABERTA
    assert record.source_record_key == f"{A}|2002|BOLSA"
    dump = repr(parsed)
    assert SENTINEL_PERSON not in dump and SENTINEL_EMAIL not in dump
    assert "AUDITORIA SINTETICA" not in dump


def test_cia_aberta_same_cnpj_in_different_markets_are_different_records() -> None:
    rows = [cia_row(A), cia_row(A, TP_MERC="BALCÃO ORGANIZADO")]
    assert len(parse_cvm(Dataset.CVM_CIA_ABERTA, cia_csv(rows)).records) == 2


def test_cia_aberta_header_change_is_a_schema_change() -> None:
    columns = [c.replace("SIT_EMISSOR", "SITUACAO_EMISSOR") for c in CIA_COLUMNS]
    with pytest.raises(RegulatoryError) as error:
        parse_cvm(Dataset.CVM_CIA_ABERTA, cia_csv([], columns=columns))
    assert _code(error) is IngestionError.SCHEMA_CHANGED


# --- CVM: download -------------------------------------------------------------------------


class FakeClient:
    def __init__(
        self, response: HttpResponse | EgressError | list[HttpResponse | EgressError]
    ) -> None:
        self.queue = response if isinstance(response, list) else [response]
        self.urls: list[str] = []

    def get(self, url: str, headers: dict[str, str] | None = None) -> HttpResponse:
        self.urls.append(url)
        item = self.queue.pop(0) if len(self.queue) > 1 else self.queue[0]
        if isinstance(item, EgressError):
            raise item
        return item


def _ok(body: bytes, **headers: str) -> HttpResponse:
    return HttpResponse(200, {"last-modified": "Wed, 02 Dec 2026 04:10:14 GMT", **headers}, body)


def test_cvm_download_returns_the_body_and_the_source_date() -> None:
    body = intermed_zip([intermed_row(A)])
    client = FakeClient(_ok(body, **{"content-length": str(len(body))}))
    fetched = CvmFetcher(client).fetch(Dataset.CVM_INTERMED)  # type: ignore[arg-type]
    assert fetched.content == body and str(fetched.reference_date) == "2026-12-02"
    assert fetched.source_updated_at is not None
    assert client.urls == [cvm.CVM_URLS[Dataset.CVM_INTERMED]]


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (EgressError(EgressCode.UNAVAILABLE), IngestionError.SOURCE_UNAVAILABLE),
        (EgressError(EgressCode.HTTP_ERROR, 503), IngestionError.SOURCE_UNAVAILABLE),
        (_ok(b""), IngestionError.INVALID_RESPONSE),
        (_ok(b"PK\x03\x04abc", **{"content-length": "999"}), IngestionError.INVALID_RESPONSE),
        (_ok(b"<html>erro</html>"), IngestionError.CORRUPT_ARCHIVE),
    ],
)
def test_cvm_download_failures_have_stable_codes(
    response: HttpResponse | EgressError, code: IngestionError
) -> None:
    with pytest.raises(RegulatoryError) as error:
        CvmFetcher(FakeClient(response)).fetch(Dataset.CVM_INTERMED)  # type: ignore[arg-type]
    assert _code(error) is code


# --- BCB -----------------------------------------------------------------------------------

_LIST_PATH = "ProcessosAutorizacaoFuncionamentoEmAberto"
_STATUS_PATH = "SituacaoProcessosAutorizacao"


class BcbFake:
    """Simula o serviço OData; `failures` lista chamadas (por trecho da URL) que devem falhar."""

    def __init__(
        self,
        rows: list[dict[str, object]],
        *,
        failing_months: tuple[str, ...] = (),
        status_failures: int = 0,
        status_value: list[dict[str, object]] | None = None,
    ) -> None:
        self.rows, self.failing_months = rows, failing_months
        self.status_failures = status_failures
        self.status_value = status_value
        self.urls: list[str] = []

    def get(self, url: str, headers: dict[str, str] | None = None) -> HttpResponse:
        self.urls.append(url)
        if _LIST_PATH in url:
            if any(f"'{month}'" in url for month in self.failing_months):
                raise EgressError(EgressCode.HTTP_ERROR, 500)
            return HttpResponse(200, {}, json.dumps({"value": self.rows}).encode())
        if self.status_failures > 0:
            self.status_failures -= 1
            raise EgressError(EgressCode.UNAVAILABLE)
        value = (
            self.status_value
            if self.status_value is not None
            else [{"NumeroPE": 1, "Situacao": "Em Agenda", "SubunidadeResponsavel": "X"}]
        )
        return HttpResponse(200, {}, json.dumps({"value": value}).encode())


def _raw_row(
    cnpj: str = "", cpf: str = "", name: str = "EMPRESA", number: int = 1
) -> dict[str, object]:
    return {
        "DataBase": "30/11/2026",
        "NumeroPE": number,
        "NomeInteressado": name,
        "CNPJInteressado": formatted_root(cnpj) if cnpj else "",
        "CPFInteressado": cpf,
        "DataProtocolo": "",
        "SegmentoPretendido": "Instituição de Pagamento",
    }


def _bcb(fake: BcbFake) -> BcbFetcher:
    return BcbFetcher(fake, FixedClock(), sleep=lambda _: None)  # type: ignore[arg-type]


def test_bcb_drops_natural_persons_at_the_boundary_and_counts_them() -> None:
    rows = [
        _raw_row(A, name="FINTECH GAMA LTDA"),
        _raw_row(cpf=SENTINEL_CPF, name=SENTINEL_PERSON, number=2),
        _raw_row(name="SEM IDENTIFICADOR", number=3),
    ]
    fetched = _bcb(BcbFake(rows)).fetch(Dataset.BCB_PROCESSOS_AUTORIZACAO)
    text = fetched.content.decode()
    assert SENTINEL_PERSON not in text and SENTINEL_CPF not in text
    assert "SEM IDENTIFICADOR" not in text and "CPFInteressado" not in text
    parsed = parse_bcb(fetched.content)
    assert parsed.read == 3 and len(parsed.records) == 1
    assert parsed.rejections == {"NATURAL_PERSON": 1, "NO_IDENTIFIER_IN_SOURCE": 1}
    [record] = parsed.records
    # o BCB só informa a raiz: o CNPJ completo nunca é inventado nem completado
    assert (record.cnpj_root, record.cnpj_full) == (A[:8], None)
    assert record.institution_type is InstitutionType.PROCESSO_AUTORIZACAO_EM_ABERTO
    assert record.regulatory_status_raw == "Em Agenda"
    assert record.source_record_key == "PE1" and str(parsed.reference_date) == "2026-11-30"


def test_bcb_falls_back_to_the_previous_month_when_the_current_one_is_not_ready() -> None:
    fake = BcbFake([_raw_row(A)], failing_months=("2026-11",))
    _bcb(fake).fetch(Dataset.BCB_PROCESSOS_AUTORIZACAO)
    months = [u for u in fake.urls if _LIST_PATH in u]
    assert "'2026-11'" in months[0] and "'2026-10'" in months[1]


def test_bcb_unavailable_in_both_months_is_a_source_failure() -> None:
    fake = BcbFake([_raw_row(A)], failing_months=("2026-11", "2026-10"))
    with pytest.raises(RegulatoryError) as error:
        _bcb(fake).fetch(Dataset.BCB_PROCESSOS_AUTORIZACAO)
    assert _code(error) is IngestionError.SOURCE_UNAVAILABLE


def test_bcb_retries_the_process_status_and_then_gives_up() -> None:
    assert _bcb(BcbFake([_raw_row(A)], status_failures=2)).fetch(Dataset.BCB_PROCESSOS_AUTORIZACAO)
    with pytest.raises(RegulatoryError) as error:
        _bcb(BcbFake([_raw_row(A)], status_failures=9)).fetch(Dataset.BCB_PROCESSOS_AUTORIZACAO)
    assert _code(error) is IngestionError.SOURCE_UNAVAILABLE


def test_bcb_status_missing_is_kept_as_unknown_not_invented() -> None:
    fetched = _bcb(BcbFake([_raw_row(A)], status_value=[])).fetch(Dataset.BCB_PROCESSOS_AUTORIZACAO)
    assert parse_bcb(fetched.content).records[0].regulatory_status_raw is None


def test_bcb_changed_row_schema_is_refused() -> None:
    broken = [{"NumeroPE": 1, "Nome": "x"}]
    with pytest.raises(RegulatoryError) as error:
        _bcb(BcbFake(broken)).fetch(Dataset.BCB_PROCESSOS_AUTORIZACAO)
    assert _code(error) is IngestionError.SCHEMA_CHANGED


def test_bcb_parser_rejects_invalid_cnpj_and_duplicates() -> None:
    bad = bcb_row(B, 2)
    bad["CNPJInteressado"] = "00.000.000"
    parsed = parse_bcb(bcb_document([bcb_row(A, 1), bad]))
    assert len(parsed.records) == 1 and parsed.rejections == {"INVALID_CNPJ": 1}
    with pytest.raises(RegulatoryError) as error:
        parse_bcb(bcb_document([bcb_row(A, 1), bcb_row(A, 1)]))
    assert _code(error) is IngestionError.DUPLICATE_KEYS


def test_bcb_parser_refuses_garbage() -> None:
    with pytest.raises(RegulatoryError) as error:
        parse_bcb(b"nao e json")
    assert _code(error) is IngestionError.INVALID_FORMAT
