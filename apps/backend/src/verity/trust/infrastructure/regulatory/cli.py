"""Linha de comando da ingestão regulatória (executada pelo GitHub Actions e manualmente).

Uso, em `apps/backend`:
  DATABASE_URL=... python -m verity.trust.infrastructure.regulatory.cli --dataset all
  python -m verity.trust.infrastructure.regulatory.cli --dataset cvm-intermed --force
  python -m verity.trust.infrastructure.regulatory.cli --check-freshness

A URL do banco vem SOMENTE da variável de ambiente `DATABASE_URL` (nunca de argumento, para não
aparecer em lista de processos nem em log). A saída traz só contagens e códigos.
Código de saída: 0 sem falhas; 1 se alguma fonte falhou ou a base está desatualizada; 2 se o
banco não está pronto (migração 0006 não aplicada) ou a configuração é inválida.
"""

import argparse
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Engine, inspect

from verity.shared.config import normalize_database_url
from verity.shared.infrastructure.db import create_db_engine, session_factory
from verity.shared.kernel.clock import ClockPort, SystemClock
from verity.trust.application.ports import RegulatoryFetcher, RegulatoryParser
from verity.trust.application.regulatory import IngestRegulatoryDataset, LookupRegulatory
from verity.trust.application.regulatory_model import (
    DEFAULT_STALE_AFTER_DAYS,
    FetchedDataset,
    ParsedDataset,
    RunStatus,
    RunSummary,
)
from verity.trust.domain.regulatory import Dataset
from verity.trust.infrastructure.regulatory.bcb import BcbFetcher, BcbParser
from verity.trust.infrastructure.regulatory.cvm import CvmFetcher, CvmParser
from verity.trust.infrastructure.regulatory.egress import EgressClient
from verity.trust.infrastructure.regulatory.store import SqlRegulatoryStore

EXIT_OK, EXIT_FAILED, EXIT_NOT_READY = 0, 1, 2
REQUIRED_TABLES = (
    "trust_reg_datasets",
    "trust_reg_runs",
    "trust_reg_entities",
    "trust_reg_staging",
)


class RoutingFetcher:
    def __init__(self, cvm: RegulatoryFetcher, bcb: RegulatoryFetcher) -> None:
        self._cvm, self._bcb = cvm, bcb

    def fetch(self, dataset: Dataset) -> FetchedDataset:
        is_bcb = dataset is Dataset.BCB_PROCESSOS_AUTORIZACAO
        return (self._bcb if is_bcb else self._cvm).fetch(dataset)


class RoutingParser:
    def __init__(self, cvm: RegulatoryParser, bcb: RegulatoryParser) -> None:
        self._cvm, self._bcb = cvm, bcb

    def parse(self, dataset: Dataset, content: bytes) -> ParsedDataset:
        is_bcb = dataset is Dataset.BCB_PROCESSOS_AUTORIZACAO
        return (self._bcb if is_bcb else self._cvm).parse(dataset, content)


def summary_line(run: RunSummary) -> str:
    return (
        f"{run.dataset.value}: {run.status.value} lidos={run.records_read} "
        f"validos={run.records_valid} rejeitados={run.rejected} inseridos={run.inserted} "
        f"atualizados={run.updated} removidos={run.removed} inalterados={run.unchanged}"
        + (f" erro={run.error_code}" if run.error_code else "")
    )


def markdown_summary(runs: Sequence[RunSummary]) -> str:
    lines = [
        "## Ingestão regulatória (CVM e BCB)",
        "",
        "| Conjunto | Resultado | Lidos | Válidos | Rejeitados | Inseridos | Atualizados | "
        "Removidos | Inalterados | Erro |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for run in runs:
        lines.append(
            f"| {run.dataset.value} | {run.status.value} | {run.records_read} | "
            f"{run.records_valid} | {run.rejected} | {run.inserted} | {run.updated} | "
            f"{run.removed} | {run.unchanged} | {run.error_code or ''} |"
        )
    return "\n".join(lines) + "\n"


def run_ingestion(
    use_case: IngestRegulatoryDataset, datasets: Sequence[Dataset], trigger: str, force: bool
) -> list[RunSummary]:
    """Uma falha de fonte não interrompe as demais."""
    return [use_case.execute(dataset, trigger=trigger, force=force) for dataset in datasets]


def check_freshness(lookup: LookupRegulatory) -> list[str]:
    problems = []
    published = {item.dataset: item for item in lookup.freshness()}
    for dataset in Dataset:
        item = published.get(dataset.value)
        if item is None or item.published_at is None:
            problems.append(f"{dataset.value}: nunca publicado")
        elif item.stale:
            problems.append(f"{dataset.value}: último sucesso há {item.age_days} dia(s)")
    return problems


@dataclass(frozen=True)
class Pipeline:
    engine: Engine
    store: SqlRegulatoryStore
    ingest: IngestRegulatoryDataset


def build(url: str, clock: ClockPort | None = None) -> Pipeline | None:
    """Monta a ingestão sobre o banco; `None` se a migração 0006 ainda não foi aplicada."""
    clock = clock or SystemClock()
    engine = create_db_engine(normalize_database_url(url))
    tables = set(inspect(engine).get_table_names())
    if not set(REQUIRED_TABLES) <= tables:
        engine.dispose()
        return None
    store = SqlRegulatoryStore(session_factory(engine), clock)
    client = EgressClient()
    ingest = IngestRegulatoryDataset(
        RoutingFetcher(CvmFetcher(client), BcbFetcher(client, clock)),
        RoutingParser(CvmParser(), BcbParser()),
        store,
        clock,
    )
    return Pipeline(engine, store, ingest)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingestão da base cadastral CVM e BCB (ADR-0022).")
    parser.add_argument("--dataset", default="all", choices=[*(d.value for d in Dataset), "all"])
    parser.add_argument("--trigger", default="MANUAL", choices=["SCHEDULE", "MANUAL"])
    parser.add_argument(
        "--force",
        action="store_true",
        help="reprocessa mesmo com o mesmo hash de arquivo (idempotente)",
    )
    parser.add_argument(
        "--check-freshness", action="store_true", help="só confere a idade dos dados publicados"
    )
    parser.add_argument("--stale-after-days", type=int, default=DEFAULT_STALE_AFTER_DAYS)
    args = parser.parse_args(argv)

    url = os.environ.get("DATABASE_URL", "")
    if not url:
        print("DATABASE_URL não definida.", file=sys.stderr)
        return EXIT_NOT_READY
    try:
        built = build(url)
    except ValueError:
        print("DATABASE_URL inválida (use sqlite:/// ou postgresql://).", file=sys.stderr)
        return EXIT_NOT_READY
    if built is None:
        print(
            "Banco não está pronto: migração 0006_regulatory_registry não aplicada.",
            file=sys.stderr,
        )
        return EXIT_NOT_READY
    engine, store, ingest = built.engine, built.store, built.ingest
    try:
        if args.check_freshness:
            lookup = LookupRegulatory(store, SystemClock(), args.stale_after_days)
            problems = check_freshness(lookup)
            for problem in problems:
                print(f"DESATUALIZADO {problem}")
            print("Dados em dia." if not problems else "Dados desatualizados.")
            return EXIT_FAILED if problems else EXIT_OK
        datasets = list(Dataset) if args.dataset == "all" else [Dataset(args.dataset)]
        runs = run_ingestion(ingest, datasets, args.trigger, args.force)
        for run in runs:
            print(summary_line(run))
        target = os.environ.get("GITHUB_STEP_SUMMARY")
        if target:
            with open(target, "a", encoding="utf-8") as handle:
                handle.write(markdown_summary(runs))
        return EXIT_FAILED if any(run.status is RunStatus.FAILED for run in runs) else EXIT_OK
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
