"""Registro cadastral regulatório local (CVM e Banco Central): modelo e conjuntos aprovados.

É evidência complementar: nunca produz `RECOGNIZED` (ADR-0009, ADR-0020, ADR-0022). Guarda só
pessoas jurídicas; dados de pessoas físicas (responsáveis, diretores, CPF) não entram aqui.
A situação cadastral é guardada como veio da fonte; nada é convertido em booleano nem inferido
de outra fonte.
"""

import hashlib
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Final


class RegulatorySource(StrEnum):
    CVM = "CVM"
    BCB = "BCB"


class Dataset(StrEnum):
    CVM_INTERMED = "cvm-intermed"
    CVM_CIA_ABERTA = "cvm-cia-aberta"
    BCB_PROCESSOS_AUTORIZACAO = "bcb-processos-autorizacao"

    @property
    def source(self) -> RegulatorySource:
        if self is Dataset.BCB_PROCESSOS_AUTORIZACAO:
            return RegulatorySource.BCB
        return RegulatorySource.CVM


class InstitutionType(StrEnum):
    PARTICIPANTE_INTERMEDIARIO = "PARTICIPANTE_INTERMEDIARIO"
    COMPANHIA_ABERTA = "COMPANHIA_ABERTA"
    # Processo de autorização em aberto no Banco Central: NÃO é uma autorização concedida.
    PROCESSO_AUTORIZACAO_EM_ABERTO = "PROCESSO_AUTORIZACAO_EM_ABERTO"


class RejectionReason(StrEnum):
    INVALID_CNPJ = "INVALID_CNPJ"
    MISSING_CNPJ = "MISSING_CNPJ"
    NATURAL_PERSON = "NATURAL_PERSON"
    NO_IDENTIFIER_IN_SOURCE = "NO_IDENTIFIER_IN_SOURCE"
    MISSING_NAME = "MISSING_NAME"
    INVALID_DATE = "INVALID_DATE"


class IngestionError(StrEnum):
    """Códigos de falha de uma execução; nunca carregam valores da fonte."""

    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
    INVALID_RESPONSE = "INVALID_RESPONSE"
    CORRUPT_ARCHIVE = "CORRUPT_ARCHIVE"
    UNEXPECTED_ENCODING = "UNEXPECTED_ENCODING"
    SCHEMA_CHANGED = "SCHEMA_CHANGED"
    INVALID_FORMAT = "INVALID_FORMAT"
    EMPTY_SOURCE = "EMPTY_SOURCE"
    DUPLICATE_KEYS = "DUPLICATE_KEYS"
    TOO_MANY_REJECTIONS = "TOO_MANY_REJECTIONS"
    SUSPICIOUS_SHRINK = "SUSPICIOUS_SHRINK"
    PUBLISH_FAILED = "PUBLISH_FAILED"
    UNEXPECTED = "UNEXPECTED"


@dataclass(frozen=True)
class RegulatoryRecord:
    """Um registro de uma fonte. `cnpj_full` é nulo quando a fonte só informa a raiz (BCB):
    nesse caso o registro só pode gerar correspondência parcial, nunca identidade exata."""

    cnpj_root: str
    cnpj_full: str | None
    legal_name: str
    trade_name: str | None
    institution_type: InstitutionType
    regulatory_category: str | None
    regulatory_status_raw: str | None
    secondary_status_raw: str | None
    dataset: Dataset
    source_record_key: str
    valid_from: date | None
    valid_until: date | None

    @property
    def key(self) -> str:
        return self.source_record_key

    def content_hash(self) -> str:
        """Hash dos campos publicados, para distinguir alteração de registro idêntico."""
        parts = (
            self.cnpj_root,
            self.cnpj_full,
            self.legal_name,
            self.trade_name,
            self.institution_type.value,
            self.regulatory_category,
            self.regulatory_status_raw,
            self.secondary_status_raw,
            self.dataset.value,
            self.source_record_key,
            self.valid_from.isoformat() if self.valid_from else None,
            self.valid_until.isoformat() if self.valid_until else None,
        )
        encoded = "\x1f".join("" if part is None else str(part) for part in parts)
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


# Exclusões previstas pela política (pessoa física; processo ainda sem CNPJ na fonte): não são
# defeito de dado e não entram no limite de rejeições.
POLICY_EXCLUSIONS = frozenset(
    {RejectionReason.NATURAL_PERSON.value, RejectionReason.NO_IDENTIFIER_IN_SOURCE.value}
)

# Limites de sanidade de uma carga (parâmetros iniciais, a medir).
MAX_REJECTION_RATIO = 0.02
MAX_SHRINK_RATIO = 0.30


# Proveniência e licença dos conjuntos (ODbL 1.0), conferidas nos metadados CKAN oficiais em
# 2026-12-05. `data_url` é o endereço que o ETL lê. A atribuição da cláusula 4.3 acompanha cada
# resultado público que usa a base, e o pacote da base derivada (cláusula 4.6).
ODBL_ID: Final = "ODbL-1.0"
ODBL_URL: Final = "https://opendatacommons.org/licenses/odbl/1-0/"
DATASET_PROVENANCE: Final[dict[str, dict[str, str]]] = {
    Dataset.CVM_INTERMED.value: {
        "publisher": "Comissão de Valores Mobiliários (CVM)",
        "title": "Participantes Intermediários: Informação Cadastral",
        "url": "https://dados.cvm.gov.br/dataset/intermed-cad",
        "data_url": "https://dados.cvm.gov.br/dados/INTERMED/CAD/DADOS/cad_intermed.zip"},
    Dataset.CVM_CIA_ABERTA.value: {
        "publisher": "Comissão de Valores Mobiliários (CVM)",
        "title": "Cias Abertas: Informação Cadastral",
        "url": "https://dados.cvm.gov.br/dataset/cia_aberta-cad",
        "data_url": "https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv"},
    Dataset.BCB_PROCESSOS_AUTORIZACAO.value: {
        "publisher": "Banco Central do Brasil (BCB/Deorf)",
        "title": "Processos de autorização",
        "url": "https://dadosabertos.bcb.gov.br/dataset/processos-de-autorizacao",
        "data_url": "https://olinda.bcb.gov.br/olinda/servico/Processos_Autorizacao/versao/v1/"
                    "odata/"},
}


def attribution(dataset: str) -> dict[str, str] | None:
    """Proveniência, licença e frase de atribuição (ODbL 4.3) de um conjunto conhecido."""
    meta = DATASET_PROVENANCE.get(dataset)
    if meta is None:
        return None
    return {**meta, "license": ODBL_ID, "license_url": ODBL_URL,
            "attribution": (f"Contém informações de {meta['title']} ({meta['publisher']}), "
                            "disponibilizadas sob a Open Database License (ODbL) 1.0.")}


# Dicionários de dados oficiais (recursos CKAN conferidos em 2026-12-05). Só referência: os termos
# de redistribuição desses documentos não foram confirmados, e eles não são copiados no pacote.
DATASET_DOCUMENTATION: Final[dict[str, dict[str, str]]] = {
    Dataset.CVM_INTERMED.value: {
        "title": "Dicionário de Dados (meta_cad_intermed.zip)",
        "url": "https://dados.cvm.gov.br/dados/INTERMED/CAD/META/meta_cad_intermed.zip",
        "catalog_modified": "2022-09-15T18:22:13"},
    Dataset.CVM_CIA_ABERTA.value: {
        "title": "Dicionário de Dados (meta_cad_cia_aberta.txt)",
        "url": "https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/META/meta_cad_cia_aberta.txt",
        "catalog_modified": "2022-09-15T18:32:15"},
    Dataset.BCB_PROCESSOS_AUTORIZACAO.value: {
        "title": "Documentação do serviço OData Processos_Autorizacao v1",
        "url": "https://olinda.bcb.gov.br/olinda/servico/Processos_Autorizacao/versao/v1/"
               "documentacao",
        "catalog_modified": "2025-01-21T20:20:39"},
}

# Endereço público do pacote da base derivada (ODbL 4.6), relativo à API publicada.
DERIVED_DATABASE_MANIFEST_PATH: Final = "/api/v1/regulatory/derived-database"
DERIVED_DATABASE_PACKAGE_PATH: Final = "/api/v1/regulatory/derived-database/package.zip"


def derived_database_notice() -> dict[str, str]:
    """Aviso da base derivada da VERITY, à parte da atribuição às fontes originais."""
    return {
        "name": "Base derivada regulatória da VERITY (CVM/BCB)",
        "license": ODBL_ID, "license_url": ODBL_URL,
        "manifest_url": DERIVED_DATABASE_MANIFEST_PATH,
        "package_url": DERIVED_DATABASE_PACKAGE_PATH,
        "notice": ("Resultado obtido da base derivada da VERITY, gerada a partir dos conjuntos da "
                   "CVM e do Banco Central e disponibilizada gratuitamente sob a Open Database "
                   f"License (ODbL) 1.0 em {DERIVED_DATABASE_MANIFEST_PATH}."),
    }
