"""Pacote público da base derivada CVM/BCB (ODbL 1.0; decisão D-ODBL-1).

A base derivada é só a tabela `trust_reg_entities`, gerada pelo ETL a partir dos três conjuntos
licenciados. O pacote leva a base inteira (registros correntes e os marcados com `absent_since`)
em JSON Lines, um manifesto com licença, proveniência, versão de cada conjunto, versão do código
gerador, transformações e método de geração (cláusula 4.6), e um aviso de atribuição (4.3).

Determinismo: o pacote depende só da versão lógica da base (metadados publicados de cada
conjunto e registros) e da versão do código gerador. Não há horário do pedido em lugar nenhum:
a data registrada é a da última publicação de um conjunto, e os horários internos do ZIP são
fixos. Duas exportações da mesma versão produzem os mesmos bytes.

Fica de fora: tabelas de carga e de execução, tabelas próprias da VERITY (registro, auditoria,
incidentes) e qualquer dado pessoal, que o ETL descarta antes de gravar. O código da VERITY não
é coberto pela ODbL; continua sob a licença do repositório.
"""

import hashlib
import io
import json
import threading
import time
import zipfile
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from functools import cached_property
from typing import Any, Final

from verity.trust.application.ports import DerivedDatabaseSource
from verity.trust.application.regulatory_model import DatasetSnapshot, GeneratorInfo
from verity.trust.domain.regulatory import (
    DATASET_DOCUMENTATION,
    DATASET_PROVENANCE,
    ODBL_ID,
    ODBL_URL,
    attribution,
    derived_database_notice,
)

PACKAGE_VERSION: Final = "verity-odbl-package-2"
RECORDS_FILE: Final = "records.jsonl"
MANIFEST_FILE: Final = "manifest.json"
NOTICE_FILE: Final = "NOTICE.txt"
# Horário fixo das entradas do ZIP (o menor que o formato aceita): não depende do pedido.
ZIP_TIMESTAMP: Final = (1980, 1, 1, 0, 0, 0)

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

# Arquivos que definem a geração da base e do pacote (ETL, modelo, armazenamento, exportação).
# O conteúdo deles forma `generator.code_sha256`; a lista também é o "método" do manifesto.
GENERATOR_SOURCES: Final = (
    "apps/backend/migrations/versions/0006_regulatory_registry.py",
    "apps/backend/src/verity/trust/application/odbl_export.py",
    "apps/backend/src/verity/trust/application/regulatory.py",
    "apps/backend/src/verity/trust/application/regulatory_model.py",
    "apps/backend/src/verity/trust/domain/cnpj.py",
    "apps/backend/src/verity/trust/domain/regulatory.py",
    "apps/backend/src/verity/trust/infrastructure/orm.py",
    "apps/backend/src/verity/trust/infrastructure/regulatory/bcb.py",
    "apps/backend/src/verity/trust/infrastructure/regulatory/cvm.py",
    "apps/backend/src/verity/trust/infrastructure/regulatory/store.py",
)
METHOD_CODE: Final = GENERATOR_SOURCES
CACHE_MAX_AGE_S: Final = 300.0
MAX_SNAPSHOT_ATTEMPTS: Final = 3


class InconsistentSnapshotError(Exception):
    """A leitura viu metadados e registros de publicações diferentes (corrida com o ETL)."""

EXCLUDED: Final = (
    "Dados pessoais descartados pelo ETL (responsáveis, CPF, contatos, endereços, auditor).",
    "Tabelas de carga e de execução (trust_reg_staging, trust_reg_runs, trust_reg_datasets); "
    "os metadados de versão de cada conjunto vão no manifesto.",
    "Tabelas próprias da VERITY (registro assinado, auditoria, incidentes, contadores).",
    "Dicionários de dados das fontes: só referenciados (documentation), não copiados, porque os "
    "termos de redistribuição desses documentos não foram confirmados.",
)

LICENSE_SCOPE: Final = (
    "A ODbL 1.0 cobre somente esta base derivada (tabela trust_reg_entities). O código-fonte da "
    "VERITY continua sob a licença do repositório, e as demais tabelas da VERITY não fazem parte "
    "deste pacote.")


def _json(value: Any) -> bytes:
    """Serialização canônica: chaves ordenadas, UTF-8, separadores fixos, quebra de linha final."""
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


@dataclass(frozen=True)
class DerivedPackage:
    manifest: dict[str, Any]
    records: bytes  # JSON Lines, UTF-8

    def notice(self) -> str:
        derived = self.manifest["derived_database"]
        lines = [
            "VERITY: base derivada regulatória CVM/BCB",
            f"Licença: Open Database License (ODbL) 1.0, {ODBL_URL}",
            LICENSE_SCOPE, "",
            "Fontes originais (atribuição):"]
        lines += [f"- {s['attribution']} Fonte: {s['url']}" for s in self.manifest["sources"]]
        lines += ["", f"Base derivada da VERITY: {derived['notice']}",
                  f"Manifesto: {derived['manifest_url']}", f"Pacote: {derived['package_url']}",
                  "", "Método de geração e transformações: manifest.json "
                  "(generator, method, transformations)."]
        return "\n".join(lines) + "\n"

    @cached_property
    def manifest_bytes(self) -> bytes:
        return _json(self.manifest)

    @cached_property
    def zip_bytes(self) -> bytes:
        """ZIP determinístico: horários fixos, ordem fixa, atributos fixos."""
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in ((MANIFEST_FILE, self.manifest_bytes), (RECORDS_FILE, self.records),
                               (NOTICE_FILE, self.notice().encode())):
                info = zipfile.ZipInfo(name, date_time=ZIP_TIMESTAMP)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3  # Unix, independente do sistema que gera
                info.external_attr = 0o644 << 16
                archive.writestr(info, data)
        return buffer.getvalue()

    @cached_property
    def zip_sha256(self) -> str:
        return hashlib.sha256(self.zip_bytes).hexdigest()


def build_package(datasets: tuple[DatasetSnapshot, ...],
                  records: tuple[dict[str, str | None], ...],
                  generator: GeneratorInfo) -> DerivedPackage:
    lines = [json.dumps({f: record.get(f) for f in EXPORT_FIELDS}, ensure_ascii=False,
                        separators=(",", ":")) for record in records]
    body = ("\n".join(lines) + "\n").encode("utf-8") if lines else b""
    records_sha256 = hashlib.sha256(body).hexdigest()
    total = Counter(str(r.get("dataset")) for r in records)
    current = Counter(str(r.get("dataset")) for r in records if r.get("absent_since") is None)
    snapshots = {s.dataset: s for s in datasets}
    sources = []
    for dataset in sorted(DATASET_PROVENANCE):
        snap = snapshots.get(dataset)
        sources.append({
            "dataset": dataset, **(attribution(dataset) or {}),
            "documentation": DATASET_DOCUMENTATION.get(dataset),
            "file_sha256": snap.file_sha256 if snap else None,
            "source_updated_at": snap.source_updated_at if snap else None,
            "reference_date": snap.reference_date if snap else None,
            "published_at": snap.published_at if snap else None,
            "published_record_count": snap.record_count if snap else 0,
            "records_in_package": total.get(dataset, 0),
            "current_records_in_package": current.get(dataset, 0),
        })
    published = [s.published_at for s in datasets if s.published_at]
    generator_info = asdict(generator)
    # Identificador da versão lógica: só o que define o conteúdo (fontes, registros, gerador).
    version_id = hashlib.sha256(_json({
        "datasets": [{k: v for k, v in asdict(s).items() if k != "run_id"}
                     for s in sorted(datasets, key=lambda s: s.dataset)],
        "records_sha256": records_sha256, "generator": generator_info,
        "package_version": PACKAGE_VERSION})).hexdigest()
    manifest = {
        "package_version": PACKAGE_VERSION,
        "name": "VERITY: base derivada regulatória CVM/BCB (trust_reg_entities)",
        "version": {"id": version_id,
                    # Data de geração da versão = última publicação de um conjunto (nunca a do
                    # pedido); nula enquanto nada foi publicado.
                    "generated_at": max(published) if published else None},
        "generator": generator_info,
        "license": {"id": ODBL_ID, "url": ODBL_URL, "scope": LICENSE_SCOPE},
        "derived_database": derived_database_notice(),
        "records": {"file": RECORDS_FILE, "format": "JSON Lines, UTF-8",
                    "fields": list(EXPORT_FIELDS), "count": len(records),
                    "sha256": records_sha256},
        "sources": sources,
        "transformations": list(TRANSFORMATIONS),
        "method": {
            "description": ("A base é gerada pelo ETL da VERITY a partir dos arquivos oficiais "
                            "listados em sources; o código abaixo, na revisão de generator, "
                            "reproduz a geração."),
            "code": list(METHOD_CODE),
            "documentation": "docs/compliance/odbl-cvm-bcb-matrix.md"},
        "excluded": list(EXCLUDED),
    }
    return DerivedPackage(manifest, body)


def check_consistency(datasets: tuple[DatasetSnapshot, ...],
                      records: tuple[dict[str, str | None], ...]) -> None:
    """Cada conjunto publicado tem exatamente `record_count` registros correntes."""
    current = Counter(str(r.get("dataset")) for r in records if r.get("absent_since") is None)
    published = {s.dataset for s in datasets if s.published_at}
    for snap in datasets:
        if snap.published_at and current.get(snap.dataset, 0) != snap.record_count:
            raise InconsistentSnapshotError(snap.dataset)
    if set(current) - published:
        raise InconsistentSnapshotError("UNPUBLISHED_RECORDS")


@dataclass
class _Cache:
    key: tuple[DatasetSnapshot, ...] | None = None
    package: DerivedPackage | None = None
    built_at: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock)  # leitura e troca do cache
    build: threading.Lock = field(default_factory=threading.Lock)  # uma montagem por vez


class ExportDerivedDatabase:
    """Monta o pacote e o guarda por versão.

    Chave do cache: metadados publicados de cada conjunto, inclusive a execução publicada
    (`run_id`). Toda inclusão, alteração ou remoção de registro pelo ETL passa por uma publicação,
    que troca essa chave. Alteração feita por fora do ETL não troca a chave; por isso o pacote
    em cache vale no máximo `CACHE_MAX_AGE_S` segundos. Montagens simultâneas são serializadas:
    pedidos concorrentes recebem o mesmo pacote, montado de uma única leitura consistente."""

    def __init__(self, source: DerivedDatabaseSource, generator: GeneratorInfo,
                 monotonic: Callable[[], float] = time.monotonic,
                 max_age_s: float = CACHE_MAX_AGE_S) -> None:
        self._source = source
        self._generator = generator
        self._monotonic = monotonic
        self._max_age_s = max_age_s
        self._cache = _Cache()

    def _cached(self, key: tuple[DatasetSnapshot, ...]) -> DerivedPackage | None:
        with self._cache.lock:
            fresh = self._monotonic() - self._cache.built_at <= self._max_age_s
            if self._cache.package is not None and self._cache.key == key and fresh:
                return self._cache.package
        return None

    def execute(self) -> DerivedPackage:
        hit = self._cached(self._source.datasets_snapshot())
        if hit is not None:
            return hit
        with self._cache.build:
            # Outro pedido pode ter montado enquanto este esperava.
            hit = self._cached(self._source.datasets_snapshot())
            if hit is not None:
                return hit
            for attempt in range(MAX_SNAPSHOT_ATTEMPTS):
                datasets, records = self._source.snapshot()
                try:
                    check_consistency(datasets, records)
                    break
                except InconsistentSnapshotError:
                    if attempt == MAX_SNAPSHOT_ATTEMPTS - 1:
                        raise
            package = build_package(datasets, records, self._generator)
            with self._cache.lock:
                self._cache.key, self._cache.package = datasets, package
                self._cache.built_at = self._monotonic()
            return package
