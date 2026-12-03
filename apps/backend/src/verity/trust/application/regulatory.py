"""Ingestão diária da base cadastral regulatória e consulta por CNPJ (ADR-0022).

A falha de qualquer etapa preserva a última versão publicada: a publicação é uma única
transação e o staging é descartado ao fim de cada execução. Nenhum valor da fonte (nome, CNPJ)
vai para logs ou mensagens de erro; só contagens e códigos.
"""

import hashlib
import logging
from datetime import datetime, timedelta
from uuid import uuid4

from verity.shared.kernel.clock import ClockPort
from verity.trust.application.ports import (
    RegulatoryFetcher,
    RegulatoryParser,
    RegulatoryReadStore,
    RegulatoryStore,
)
from verity.trust.application.regulatory_model import (
    DEFAULT_STALE_AFTER_DAYS,
    LEASE_SECONDS,
    ParsedDataset,
    PublishedState,
    RegulatoryError,
    RunStatus,
    RunSummary,
)
from verity.trust.domain.cadastral_evidence import DatasetFreshness, RegulatoryLookup
from verity.trust.domain.cnpj import Cnpj
from verity.trust.domain.regulatory import (
    MAX_REJECTION_RATIO,
    MAX_SHRINK_RATIO,
    POLICY_EXCLUSIONS,
    Dataset,
    IngestionError,
)

logger = logging.getLogger(__name__)


class IngestRegulatoryDataset:
    def __init__(
        self,
        fetcher: RegulatoryFetcher,
        parser: RegulatoryParser,
        store: RegulatoryStore,
        clock: ClockPort,
    ) -> None:
        self._fetcher = fetcher
        self._parser = parser
        self._store = store
        self._clock = clock

    def execute(
        self, dataset: Dataset, *, trigger: str = "SCHEDULE", force: bool = False
    ) -> RunSummary:
        run = RunSummary(str(uuid4()), dataset, RunStatus.FAILED, trigger, self._clock.now())
        if not self._store.acquire(dataset, run.run_id, run.started_at, LEASE_SECONDS):
            run.status = RunStatus.SKIPPED_LOCKED
            run.error_code = "ALREADY_RUNNING"
            run.finished_at = run.started_at
            logger.info(
                "regulatory ingestion skipped: another run holds the lease",
                extra={"dataset": dataset.value},
            )
            return run
        try:
            self._store.start_run(run)
            self._run(run, force)
        except RegulatoryError as error:
            self._fail(run, error.code)
        except Exception as error:  # nunca deixa a execução sem registro nem o staging para trás
            logger.error(
                "regulatory ingestion failed",
                extra={"dataset": dataset.value, "error_type": type(error).__name__},
            )
            self._fail(run, IngestionError.UNEXPECTED)
        finally:
            try:
                self._store.discard_staging(run.run_id)
            finally:
                self._store.release(dataset, run.run_id)
        return run

    def _fail(self, run: RunSummary, code: IngestionError) -> None:
        run.status = RunStatus.FAILED
        run.error_code = code.value
        run.finished_at = self._clock.now()
        self._store.finish_run(run)
        logger.warning(
            "regulatory ingestion failed",
            extra={"dataset": run.dataset.value, "error_code": code.value},
        )

    def _run(self, run: RunSummary, force: bool) -> None:
        fetched = self._fetcher.fetch(run.dataset)
        run.collected_at = self._clock.now()
        run.file_sha256 = hashlib.sha256(fetched.content).hexdigest()
        run.source_updated_at = fetched.source_updated_at
        run.reference_date = fetched.reference_date

        previous = self._store.published(run.dataset)
        if previous and previous.file_sha256 == run.file_sha256 and not force:
            run.status = RunStatus.UNCHANGED
            run.unchanged = previous.record_count
            run.finished_at = self._clock.now()
            self._store.finish_run(run)
            return

        parsed = self._parser.parse(run.dataset, fetched.content)
        run.records_read = parsed.read
        run.records_valid = len(parsed.records)
        run.rejection_summary = dict(parsed.rejections)
        run.rejected = sum(parsed.rejections.values())
        if parsed.reference_date is not None:
            run.reference_date = parsed.reference_date
        self._sanity(run, parsed, previous)

        try:
            self._store.stage(run, parsed.records)
            counts = self._store.publish(run)
        except Exception as error:  # a transação de publicação foi desfeita; a base não muda
            logger.error(
                "regulatory publication rolled back",
                extra={"dataset": run.dataset.value, "error_type": type(error).__name__},
            )
            raise RegulatoryError(IngestionError.PUBLISH_FAILED) from error
        run.inserted, run.updated = counts.inserted, counts.updated
        run.removed, run.unchanged = counts.removed, counts.unchanged
        run.status = RunStatus.PUBLISHED
        run.finished_at = self._clock.now()
        logger.info(
            "regulatory dataset published",
            extra={
                "dataset": run.dataset.value,
                "inserted": counts.inserted,
                "updated": counts.updated,
                "removed": counts.removed,
            },
        )

    @staticmethod
    def _sanity(run: RunSummary, parsed: ParsedDataset, previous: PublishedState | None) -> None:
        if not parsed.records:
            raise RegulatoryError(IngestionError.EMPTY_SOURCE)
        defects = sum(
            count for reason, count in parsed.rejections.items() if reason not in POLICY_EXCLUSIONS
        )
        if parsed.read and defects / parsed.read > MAX_REJECTION_RATIO:
            raise RegulatoryError(IngestionError.TOO_MANY_REJECTIONS)
        if previous and previous.record_count:
            floor = previous.record_count * (1 - MAX_SHRINK_RATIO)
            if len(parsed.records) < floor:
                raise RegulatoryError(IngestionError.SUSPICIOUS_SHRINK)


class LookupRegulatory:
    """Consulta a base local por CNPJ completo e raiz; informa a idade dos dados."""

    def __init__(
        self,
        store: RegulatoryReadStore,
        clock: ClockPort,
        stale_after_days: int = DEFAULT_STALE_AFTER_DAYS,
    ) -> None:
        self._store = store
        self._clock = clock
        self._stale_after = timedelta(days=stale_after_days)

    def now(self) -> datetime:
        return self._clock.now()

    def freshness(self) -> tuple[DatasetFreshness, ...]:
        now = self._clock.now()
        items = []
        for name, source, reference, updated, published, last_success in self._store.datasets():
            age_days: int | None = None
            stale = True
            if last_success is not None:
                age = now - datetime.fromisoformat(last_success)
                age_days = max(0, age.days)
                stale = age > self._stale_after
            items.append(
                DatasetFreshness(name, source, reference, updated, published, age_days, stale)
            )
        return tuple(items)

    def execute(self, cnpj: Cnpj) -> RegulatoryLookup:
        freshness = tuple(item for item in self.freshness() if item.published_at is not None)
        published = {item.dataset for item in freshness}
        missing = tuple(d.value for d in Dataset if d.value not in published)
        if not freshness:
            return RegulatoryLookup(False, (), (), (), missing)
        exact, same_root = self._store.lookup(cnpj.full, cnpj.root)
        return RegulatoryLookup(True, exact, same_root, freshness, missing)
