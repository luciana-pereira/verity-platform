"""Pacote público da base derivada CVM/BCB (ODbL 1.0; decisão D-ODBL-1).

A base derivada é só a tabela `trust_reg_entities`, gerada pelo ETL a partir dos três conjuntos
licenciados. O pacote leva a base inteira (registros correntes e os marcados com `absent_since`)
em JSON Lines, um manifesto com licença, proveniência, versão de cada conjunto, transformações e
o método de geração (cláusula 4.6), e um aviso de atribuição (cláusula 4.3).

Fica de fora: tabelas de carga e de execução, tabelas próprias da VERITY (registro, auditoria,
incidentes) e qualquer dado pessoal, que o ETL descarta antes de gravar. O código da VERITY não
é coberto pela ODbL; continua sob a licença do repositório.
"""

import hashlib
import io
import json
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from verity.shared.kernel.clock import ClockPort
from verity.trust.application.ports import DerivedDatabaseSource
from verity.trust.application.regulatory_model import DatasetSnapshot
from verity.trust.domain.regulatory import DATASET_PROVENANCE, ODBL_ID, ODBL_URL, attribution

PACKAGE_VERSION: Final = "verity-odbl-package-1"
RECORDS_FILE: Final = "records.jsonl"
MANIFEST_FILE: Final = "manifest.json"
NOTICE_FILE: Final = "NOTICE.txt"

# Colunas da base derivada publicadas no pacote, na ordem. Nenhuma coluna de execução interna.
EXPORT_FIELDS: Final = (
    "dataset", "source_record_key", "cnpj_root", "cnpj_full", "source", "legal_name",
    "trade_name", "institution_type", "regulatory_category", "regulatory_status_raw",
    "secondary_status_raw", "valid_from", "valid_until", "content_hash", "source_updated_at",
    "reference_date", "absent_since",
)

TRANSFORMATIONS: Final = (
    "Coleta por HTTPS do arquivo ou serviço oficial de cada conjunto; o SHA-256 do arquivo e a "
    "data de atualização da fonte ficam registrados por execução.",
    "Seleção de colunas: só identificação da pessoa jurídica, nomes, datas de registro e "
    "cancelamento e situação cadastral. CVM Intermediários: o arquivo de responsáveis "
    "(cad_intermed_resp.csv) nunca é lido. BCB: só a raiz do CNPJ; linhas com CPF ou sem CNPJ "
    "são descartadas no download.",
    "Normalização: CNPJ validado (dígitos verificadores; raiz de 8 dígitos no BCB), espaços "
    "limpos, datas em AAAA-MM-DD. Linhas com CNPJ inválido, nome vazio ou data inválida são "
    "rejeitadas e só contadas.",
    "Classificação fixa por conjunto em institution_type (PARTICIPANTE_INTERMEDIARIO, "
    "COMPANHIA_ABERTA, PROCESSO_AUTORIZACAO_EM_ABERTO). A situação cadastral é mantida como veio "
    "da fonte (regulatory_status_raw).",
    "content_hash: SHA-256 dos campos publicados de cada registro, para detectar alteração.",
    "Publicação incremental com checagens de sanidade: registros novos são inseridos, alterados "
    "são atualizados e os que somem da fonte recebem absent_since, sem serem apagados.",
)

METHOD_CODE: Final = (
    "apps/backend/src/verity/trust/infrastructure/regulatory/cvm.py",
    "apps/backend/src/verity/trust/infrastructure/regulatory/bcb.py",
    "apps/backend/src/verity/trust/application/regulatory.py",
    "apps/backend/src/verity/trust/infrastructure/regulatory/store.py",
    "apps/backend/src/verity/trust/domain/regulatory.py",
    "apps/backend/migrations/versions/0006_regulatory_registry.py",
)

EXCLUDED: Final = (
    "Dados pessoais descartados pelo ETL (responsáveis, CPF, contatos, endereços, auditor).",
    "Tabelas de carga e de execução (trust_reg_staging, trust_reg_runs, trust_reg_datasets); "
    "os metadados de versão de cada conjunto vão no manifesto.",
    "Tabelas próprias da VERITY (registro assinado, auditoria, incidentes, contadores).",
)

LICENSE_SCOPE: Final = (
    "A ODbL 1.0 cobre somente esta base derivada (tabela trust_reg_entities). O código-fonte da "
    "VERITY continua sob a licença do repositório, e as demais tabelas da VERITY não fazem parte "
    "deste pacote.")


@dataclass(frozen=True)
class DerivedPackage:
    manifest: dict[str, Any]
    records: bytes  # JSON Lines, UTF-8

    def notice(self) -> str:
        lines = [
            "VERITY: base derivada regulatória CVM/BCB",
            f"Licença: Open Database License (ODbL) 1.0, {ODBL_URL}",
            LICENSE_SCOPE, "", "Atribuição:"]
        lines += [f"- {s['attribution']} Fonte: {s['url']}" for s in self.manifest["sources"]]
        lines += ["", "Método de geração e transformações: manifest.json "
                  "(method, transformations)."]
        return "\n".join(lines) + "\n"

    def zip_bytes(self) -> bytes:
        """ZIP determinístico: mesma base e mesmo horário geram os mesmos bytes."""
        stamp = datetime.fromisoformat(self.manifest["generated_at"].replace("Z", "+00:00"))
        when = (max(stamp.year, 1980), stamp.month, stamp.day, stamp.hour, stamp.minute,
                stamp.second - stamp.second % 2)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            files = ((MANIFEST_FILE, json.dumps(self.manifest, ensure_ascii=False, indent=2)
                      .encode("utf-8")),
                     (RECORDS_FILE, self.records),
                     (NOTICE_FILE, self.notice().encode("utf-8")))
            for name, data in files:
                info = zipfile.ZipInfo(name, date_time=when)
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, data)
        return buffer.getvalue()


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def build_package(datasets: tuple[DatasetSnapshot, ...],
                  records: tuple[dict[str, str | None], ...],
                  generated_at: datetime) -> DerivedPackage:
    lines = [json.dumps({f: record.get(f) for f in EXPORT_FIELDS}, ensure_ascii=False,
                        separators=(",", ":")) for record in records]
    body = ("\n".join(lines) + "\n").encode("utf-8") if lines else b""
    total = Counter(str(r.get("dataset")) for r in records)
    current = Counter(str(r.get("dataset")) for r in records if r.get("absent_since") is None)
    snapshots = {s.dataset: s for s in datasets}
    sources = []
    for dataset in DATASET_PROVENANCE:
        snap = snapshots.get(dataset)
        sources.append({
            "dataset": dataset, **(attribution(dataset) or {}),
            "file_sha256": snap.file_sha256 if snap else None,
            "source_updated_at": snap.source_updated_at if snap else None,
            "reference_date": snap.reference_date if snap else None,
            "published_at": snap.published_at if snap else None,
            "published_record_count": snap.record_count if snap else 0,
            "records_in_package": total.get(dataset, 0),
            "current_records_in_package": current.get(dataset, 0),
        })
    manifest = {
        "package_version": PACKAGE_VERSION,
        "name": "VERITY: base derivada regulatória CVM/BCB (trust_reg_entities)",
        "generated_at": _stamp(generated_at),
        "license": {"id": ODBL_ID, "url": ODBL_URL, "scope": LICENSE_SCOPE},
        "records": {"file": RECORDS_FILE, "format": "JSON Lines, UTF-8",
                    "fields": list(EXPORT_FIELDS), "count": len(records),
                    "sha256": hashlib.sha256(body).hexdigest()},
        "sources": sources,
        "transformations": list(TRANSFORMATIONS),
        "method": {
            "description": ("A base é gerada pelo ETL da VERITY a partir dos arquivos oficiais "
                            "listados em sources; o código abaixo reproduz a geração."),
            "code": list(METHOD_CODE),
            "documentation": "docs/compliance/odbl-cvm-bcb-matrix.md"},
        "excluded": list(EXCLUDED),
    }
    return DerivedPackage(manifest, body)


class ExportDerivedDatabase:
    """Monta o pacote a partir de uma leitura da base derivada."""

    def __init__(self, source: DerivedDatabaseSource, clock: ClockPort) -> None:
        self._source = source
        self._clock = clock

    def execute(self) -> DerivedPackage:
        datasets, records = self._source.snapshot()
        return build_package(datasets, records, self._clock.now())
