"""Fixtures SINTÉTICAS no layout real dos conjuntos da CVM e do BCB (observado em 2026-12-02).

Nomes de colunas, separador, codificação e quebra de linha seguem as fontes; todos os valores
(CNPJs, nomes, pessoas, e-mails) são inventados. Nada aqui vem de dado real.
"""

import io
import json
import zipfile

INTERMED_COLUMNS = [
    "TP_PARTIC",
    "CNPJ",
    "DENOM_SOCIAL",
    "DENOM_COMERC",
    "DT_REG",
    "DT_CANCEL",
    "MOTIVO_CANCEL",
    "SIT",
    "DT_INI_SIT",
    "CD_CVM",
    "SETOR_ATIV",
    "CONTROLE_ACIONARIO",
    "VL_PATRIM_LIQ",
    "DT_PATRIM_LIQ",
    "TP_ENDER",
    "LOGRADOURO",
    "COMPL",
    "BAIRRO",
    "MUN",
    "UF",
    "PAIS",
    "CEP",
    "DDD_TEL",
    "TEL",
    "DDD_FAX",
    "FAX",
    "EMAIL",
    "SITE_WEB",
]
INTERMED_RESP_COLUMNS = [
    "TP_PARTIC",
    "CNPJ",
    "DENOM_SOCIAL",
    "DT_REG",
    "TP_RESP",
    "RESP",
    "DT_INI_RESP",
    "EMAIL_RESP",
]
CIA_COLUMNS = [
    "CNPJ_CIA",
    "DENOM_SOCIAL",
    "DENOM_COMERC",
    "DT_REG",
    "DT_CONST",
    "DT_CANCEL",
    "MOTIVO_CANCEL",
    "SIT",
    "DT_INI_SIT",
    "CD_CVM",
    "SETOR_ATIV",
    "TP_MERC",
    "CATEG_REG",
    "DT_INI_CATEG",
    "SIT_EMISSOR",
    "DT_INI_SIT_EMISSOR",
    "CONTROLE_ACIONARIO",
    "TP_ENDER",
    "LOGRADOURO",
    "COMPL",
    "BAIRRO",
    "MUN",
    "UF",
    "PAIS",
    "CEP",
    "DDD_TEL",
    "TEL",
    "DDD_FAX",
    "FAX",
    "EMAIL",
    "TP_RESP",
    "RESP",
    "DT_INI_RESP",
    "LOGRADOURO_RESP",
    "COMPL_RESP",
    "BAIRRO_RESP",
    "MUN_RESP",
    "UF_RESP",
    "PAIS_RESP",
    "CEP_RESP",
    "DDD_TEL_RESP",
    "TEL_RESP",
    "DDD_FAX_RESP",
    "FAX_RESP",
    "EMAIL_RESP",
    "CNPJ_AUDITOR",
    "AUDITOR",
]

# Marcadores de dados pessoais usados só para provar que nunca são ingeridos.
SENTINEL_PERSON = "PESSOA-SENTINELA-ZZ"
SENTINEL_EMAIL = "sentinela-pessoal@exemplo.invalid"
SENTINEL_CPF = "123.456.789-09"


def _check_digit(base: str, weights: list[int]) -> str:
    total = sum((ord(char) - 48) * weight for char, weight in zip(base, weights, strict=True))
    remainder = total % 11
    return "0" if remainder < 2 else str(11 - remainder)


def make_cnpj(base12: str) -> str:
    """CNPJ válido (14 caracteres) a partir de 12 caracteres; cálculo independente do código."""
    first = _check_digit(base12, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    second = _check_digit(base12 + first, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    return base12 + first + second


def formatted(cnpj: str) -> str:
    return f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}"


def formatted_root(cnpj: str) -> str:
    return f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}"


def _line(columns: list[str], values: dict[str, str]) -> str:
    unknown = set(values) - set(columns)
    assert not unknown, unknown
    return ";".join(values.get(column, "") for column in columns)


def csv_bytes(columns: list[str], rows: list[dict[str, str]], encoding: str = "latin-1") -> bytes:
    text = "\r\n".join([";".join(columns), *(_line(columns, row) for row in rows)]) + "\r\n"
    return text.encode(encoding)


def intermed_row(cnpj: str, name: str = "CORRETORA ALFA S.A.", **extra: str) -> dict[str, str]:
    row = {
        "TP_PARTIC": "CORRETORAS",
        "CNPJ": formatted(cnpj),
        "DENOM_SOCIAL": name,
        "DENOM_COMERC": "ALFA",
        "DT_REG": "2005-11-25",
        "SIT": "EM FUNCIONAMENTO NORMAL",
        "DT_INI_SIT": "2005-11-25",
        "CD_CVM": "1001",
        "EMAIL": SENTINEL_EMAIL,
        "LOGRADOURO": "RUA DOS TESTES",
        "TEL": "30000000",
    }
    row.update(extra)
    return row


def intermed_zip(
    rows: list[dict[str, str]],
    *,
    with_resp: bool = True,
    columns: list[str] | None = None,
    encoding: str = "latin-1",
) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("cad_intermed.csv", csv_bytes(columns or INTERMED_COLUMNS, rows, encoding))
        if with_resp:
            resp = [
                {
                    "TP_PARTIC": "CORRETORAS",
                    "CNPJ": rows[0]["CNPJ"] if rows else "",
                    "DENOM_SOCIAL": SENTINEL_PERSON,
                    "TP_RESP": "DIRETOR",
                    "RESP": SENTINEL_PERSON,
                    "EMAIL_RESP": SENTINEL_EMAIL,
                    "DT_INI_RESP": "2020-01-01",
                }
            ]
            archive.writestr("cad_intermed_resp.csv", csv_bytes(INTERMED_RESP_COLUMNS, resp))
    return buffer.getvalue()


def cia_row(cnpj: str, name: str = "COMPANHIA BETA S.A.", **extra: str) -> dict[str, str]:
    row = {
        "CNPJ_CIA": formatted(cnpj),
        "DENOM_SOCIAL": name,
        "DENOM_COMERC": "BETA",
        "DT_REG": "2010-05-03",
        "SIT": "ATIVO",
        "DT_INI_SIT": "2010-05-03",
        "CD_CVM": "2002",
        "TP_MERC": "BOLSA",
        "CATEG_REG": "Categoria A",
        "SIT_EMISSOR": "FASE OPERACIONAL",
        "RESP": SENTINEL_PERSON,
        "EMAIL_RESP": SENTINEL_EMAIL,
        "TP_RESP": "DRI",
        "CNPJ_AUDITOR": formatted(make_cnpj("999888770001")),
        "AUDITOR": "AUDITORIA SINTETICA",
    }
    row.update(extra)
    return row


def cia_csv(rows: list[dict[str, str]], columns: list[str] | None = None) -> bytes:
    return csv_bytes(columns or CIA_COLUMNS, rows)


def bcb_document(
    rows: list[dict[str, object]],
    *,
    natural_persons: int = 0,
    without_identifier: int = 0,
    month: str = "2026-11",
) -> bytes:
    """Documento composto produzido pelo `BcbFetcher` (sem CPF e sem pessoas físicas)."""
    document = {
        "month": month,
        "total_rows": len(rows) + natural_persons + without_identifier,
        "natural_persons": natural_persons,
        "without_identifier": without_identifier,
        "rows": rows,
    }
    return json.dumps(document, ensure_ascii=False, sort_keys=True).encode("utf-8")


def bcb_row(
    cnpj: str, number: int = 1, name: str = "FINTECH GAMA LTDA", **extra: object
) -> dict[str, object]:
    row: dict[str, object] = {
        "DataBase": "30/11/2026",
        "NumeroPE": number,
        "NomeInteressado": name,
        # O BCB informa só a raiz do CNPJ, no formato 99.999.999.
        "CNPJInteressado": formatted_root(cnpj),
        "DataProtocolo": "15/10/2026",
        "SegmentoPretendido": "Instituição de Pagamento",
        "Situacao": "Em Agenda",
    }
    row.update(extra)
    return row
