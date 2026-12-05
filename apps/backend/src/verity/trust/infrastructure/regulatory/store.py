"""Persistência da base cadastral regulatória: execuções, staging, publicação e consultas.

Concorrência: cada conjunto tem um arrendamento (`lease_*`) adquirido por UPDATE condicional,
que funciona igual em SQLite e PostgreSQL e expira se o processo morrer. A publicação é uma única
transação: ou toda a versão nova é aplicada e o ponteiro do conjunto se move, ou nada muda.
"""

import json
import logging
from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from verity.shared.infrastructure.audit_log import SqlAuditLog
from verity.shared.kernel.clock import ClockPort, to_rfc3339
from verity.trust.application.odbl_export import EXPORT_FIELDS
from verity.trust.application.regulatory_model import (
    DatasetRow,
    DatasetSnapshot,
    PublishCounts,
    PublishedState,
    RunStatus,
    RunSummary,
)
from verity.trust.domain.cadastral_evidence import RegulatoryMatch
from verity.trust.domain.regulatory import Dataset, RegulatoryRecord
from verity.trust.infrastructure.orm import (
    TrustRegDatasetRow,
    TrustRegEntityRow,
    TrustRegRunRow,
    TrustRegStagingRow,
)

logger = logging.getLogger(__name__)

ACTOR = "system:regulatory-etl"
_CHUNK = 500
_RECORD_FIELDS = (
    "cnpj_root",
    "cnpj_full",
    "source",
    "legal_name",
    "trade_name",
    "institution_type",
    "regulatory_category",
    "regulatory_status_raw",
    "secondary_status_raw",
    "valid_from",
    "valid_until",
    "content_hash",
)


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day else None


def _stamp(moment: datetime | None) -> str | None:
    return to_rfc3339(moment) if moment else None


def _record_values(record: RegulatoryRecord) -> dict[str, object]:
    return {
        "source_record_key": record.source_record_key,
        "dataset": record.dataset.value,
        "cnpj_root": record.cnpj_root,
        "cnpj_full": record.cnpj_full,
        "source": record.dataset.source.value,
        "legal_name": record.legal_name,
        "trade_name": record.trade_name,
        "institution_type": record.institution_type.value,
        "regulatory_category": record.regulatory_category,
        "regulatory_status_raw": record.regulatory_status_raw,
        "secondary_status_raw": record.secondary_status_raw,
        "valid_from": _iso(record.valid_from),
        "valid_until": _iso(record.valid_until),
        "content_hash": record.content_hash(),
    }


def _chunks(items: Sequence[dict[str, object]]) -> Iterable[Sequence[dict[str, object]]]:
    for start in range(0, len(items), _CHUNK):
        yield items[start : start + _CHUNK]


def _run_values(run: RunSummary) -> dict[str, object]:
    return {
        "status": run.status.value,
        "finished_at": _stamp(run.finished_at),
        "collected_at": _stamp(run.collected_at),
        "file_sha256": run.file_sha256,
        "source_updated_at": _stamp(run.source_updated_at),
        "reference_date": _iso(run.reference_date),
        "records_read": run.records_read,
        "records_valid": run.records_valid,
        "rejected": run.rejected,
        "rejection_summary": json.dumps(run.rejection_summary, sort_keys=True),
        "inserted": run.inserted,
        "updated": run.updated,
        "removed": run.removed,
        "unchanged": run.unchanged,
        "error_code": run.error_code,
    }


class SqlRegulatoryStore:
    def __init__(self, sessions: sessionmaker[Session], clock: ClockPort) -> None:
        self._sessions = sessions
        self._clock = clock

    # --- arrendamento (um processo por conjunto) ---------------------------------------------
    def acquire(self, dataset: Dataset, run_id: str, now: datetime, lease_seconds: int) -> bool:
        expires = to_rfc3339(now + timedelta(seconds=lease_seconds))
        try:
            with self._sessions.begin() as session:
                session.add(
                    TrustRegDatasetRow(
                        dataset=dataset.value,
                        lease_run_id=run_id,
                        lease_expires_at=expires,
                        record_count=0,
                    )
                )
            acquired = True
        except IntegrityError:  # a linha do conjunto já existe: disputa pelo arrendamento
            with self._sessions.begin() as session:
                result = session.execute(
                    update(TrustRegDatasetRow)
                    .where(
                        TrustRegDatasetRow.dataset == dataset.value,
                        or_(
                            TrustRegDatasetRow.lease_run_id.is_(None),
                            TrustRegDatasetRow.lease_expires_at < to_rfc3339(now),
                        ),
                    )
                    .values(lease_run_id=run_id, lease_expires_at=expires)
                )
                acquired = cast("CursorResult[Any]", result).rowcount == 1
        if acquired:
            self._close_abandoned_runs(dataset, run_id, now)
        return acquired

    def _close_abandoned_runs(self, dataset: Dataset, run_id: str, now: datetime) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(TrustRegRunRow)
                .where(
                    TrustRegRunRow.dataset == dataset.value,
                    TrustRegRunRow.status == "RUNNING",
                    TrustRegRunRow.run_id != run_id,
                )
                .values(status="FAILED", error_code="ABANDONED", finished_at=to_rfc3339(now))
            )
            session.execute(
                delete(TrustRegStagingRow).where(
                    TrustRegStagingRow.dataset == dataset.value, TrustRegStagingRow.run_id != run_id
                )
            )

    def release(self, dataset: Dataset, run_id: str) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(TrustRegDatasetRow)
                .where(
                    TrustRegDatasetRow.dataset == dataset.value,
                    TrustRegDatasetRow.lease_run_id == run_id,
                )
                .values(lease_run_id=None, lease_expires_at=None)
            )

    # --- execuções ---------------------------------------------------------------------------
    def published(self, dataset: Dataset) -> PublishedState | None:
        with self._sessions() as session:
            row = session.get(TrustRegDatasetRow, dataset.value)
            if row is None or row.current_run_id is None:
                return None
            return PublishedState(
                row.current_run_id, row.file_sha256, row.record_count, row.published_at
            )

    def start_run(self, run: RunSummary) -> None:
        with self._sessions.begin() as session:
            session.add(
                TrustRegRunRow(
                    run_id=run.run_id,
                    dataset=run.dataset.value,
                    source=run.dataset.source.value,
                    trigger=run.trigger,
                    status="RUNNING",
                    started_at=to_rfc3339(run.started_at),
                )
            )

    def finish_run(self, run: RunSummary) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(TrustRegRunRow)
                .where(TrustRegRunRow.run_id == run.run_id)
                .values(**_run_values(run))
            )
            if run.status is RunStatus.UNCHANGED:
                session.execute(
                    update(TrustRegDatasetRow)
                    .where(TrustRegDatasetRow.dataset == run.dataset.value)
                    .values(last_success_at=_stamp(run.finished_at))
                )
            self._audit(session, run)

    def _audit(self, session: Session, run: RunSummary) -> None:
        detail = f"run={run.run_id[:8]}"
        if run.error_code:
            detail += f" error={run.error_code}"
        else:
            detail += (
                f" lidos={run.records_read} novos={run.inserted} alterados={run.updated} "
                f"ausentes={run.removed} iguais={run.unchanged} rejeitados={run.rejected}"
            )
        SqlAuditLog(session, self._clock).append(
            actor=ACTOR,
            action=f"REGULATORY_INGESTION_{run.status.value}",
            target=run.dataset.value,
            context=detail,
        )

    # --- staging e publicação ----------------------------------------------------------------
    def stage(self, run: RunSummary, records: tuple[RegulatoryRecord, ...]) -> None:
        rows = [{**_record_values(record), "run_id": run.run_id} for record in records]
        with self._sessions.begin() as session:
            for chunk in _chunks(rows):
                session.execute(insert(TrustRegStagingRow), list(chunk))

    def publish(self, run: RunSummary) -> PublishCounts:
        now = to_rfc3339(self._clock.now())
        with self._sessions.begin() as session:
            existing = {
                row.source_record_key: (row.content_hash, row.absent_since)
                for row in session.execute(
                    select(
                        TrustRegEntityRow.source_record_key,
                        TrustRegEntityRow.content_hash,
                        TrustRegEntityRow.absent_since,
                    ).where(TrustRegEntityRow.dataset == run.dataset.value)
                )
            }
            staged = (
                session.execute(
                    select(TrustRegStagingRow).where(TrustRegStagingRow.run_id == run.run_id)
                )
                .scalars()
                .all()
            )
            inserted = updated = unchanged = 0
            seen: set[str] = set()
            for row in staged:
                key = row.source_record_key
                seen.add(key)
                values = {field: getattr(row, field) for field in _RECORD_FIELDS}
                meta = {
                    "source_updated_at": _stamp(run.source_updated_at),
                    "reference_date": _iso(run.reference_date),
                    "ingested_at": now,
                    "last_seen_run_id": run.run_id,
                    "absent_since": None,
                }
                if key not in existing:
                    session.add(
                        TrustRegEntityRow(
                            dataset=run.dataset.value,
                            source_record_key=key,
                            first_seen_run_id=run.run_id,
                            **values,
                            **meta,
                        )
                    )
                    inserted += 1
                    continue
                previous_hash, absent_since = existing[key]
                if previous_hash != row.content_hash or absent_since is not None:
                    session.execute(
                        update(TrustRegEntityRow)
                        .where(
                            TrustRegEntityRow.dataset == run.dataset.value,
                            TrustRegEntityRow.source_record_key == key,
                        )
                        .values(**values, **meta)
                    )
                    updated += 1
                else:
                    unchanged += 1
            vanished = [
                key for key, (_, absent) in existing.items() if key not in seen and absent is None
            ]
            for key in vanished:
                session.execute(
                    update(TrustRegEntityRow)
                    .where(
                        TrustRegEntityRow.dataset == run.dataset.value,
                        TrustRegEntityRow.source_record_key == key,
                    )
                    .values(absent_since=now)
                )
            session.execute(
                update(TrustRegEntityRow)
                .where(
                    TrustRegEntityRow.dataset == run.dataset.value,
                    TrustRegEntityRow.absent_since.is_(None),
                )
                .values(last_seen_run_id=run.run_id)
            )

            counts = PublishCounts(inserted, updated, len(vanished), unchanged)
            run.inserted, run.updated, run.removed, run.unchanged = (
                counts.inserted,
                counts.updated,
                counts.removed,
                counts.unchanged,
            )
            run.status = RunStatus.PUBLISHED
            run.finished_at = self._clock.now()
            session.execute(
                update(TrustRegRunRow)
                .where(TrustRegRunRow.run_id == run.run_id)
                .values(**_run_values(run))
            )
            session.execute(
                update(TrustRegDatasetRow)
                .where(TrustRegDatasetRow.dataset == run.dataset.value)
                .values(
                    current_run_id=run.run_id,
                    published_at=now,
                    file_sha256=run.file_sha256,
                    source_updated_at=_stamp(run.source_updated_at),
                    reference_date=_iso(run.reference_date),
                    record_count=len(staged),
                    last_success_at=now,
                )
            )
            session.execute(
                delete(TrustRegStagingRow).where(TrustRegStagingRow.run_id == run.run_id)
            )
            self._audit(session, run)
        return counts

    def discard_staging(self, run_id: str) -> None:
        with self._sessions.begin() as session:
            session.execute(delete(TrustRegStagingRow).where(TrustRegStagingRow.run_id == run_id))

    # --- consultas ---------------------------------------------------------------------------
    def lookup(
        self, cnpj_full: str, cnpj_root: str
    ) -> tuple[tuple[RegulatoryMatch, ...], tuple[RegulatoryMatch, ...]]:
        with self._sessions() as session:
            exact = (
                session.execute(
                    select(TrustRegEntityRow)
                    .where(
                        TrustRegEntityRow.cnpj_full == cnpj_full,
                        TrustRegEntityRow.absent_since.is_(None),
                    )
                    .order_by(TrustRegEntityRow.dataset, TrustRegEntityRow.source_record_key)
                )
                .scalars()
                .all()
            )
            same_root = (
                session.execute(
                    select(TrustRegEntityRow)
                    .where(
                        TrustRegEntityRow.cnpj_root == cnpj_root,
                        or_(
                            TrustRegEntityRow.cnpj_full.is_(None),
                            TrustRegEntityRow.cnpj_full != cnpj_full,
                        ),
                        TrustRegEntityRow.absent_since.is_(None),
                    )
                    .order_by(TrustRegEntityRow.dataset, TrustRegEntityRow.source_record_key)
                    .limit(50)
                )
                .scalars()
                .all()
            )
            return tuple(_match(r) for r in exact), tuple(_match(r) for r in same_root)

    def datasets(self) -> tuple[DatasetRow, ...]:
        with self._sessions() as session:
            rows = (
                session.execute(select(TrustRegDatasetRow).order_by(TrustRegDatasetRow.dataset))
                .scalars()
                .all()
            )
            return tuple(
                (
                    row.dataset,
                    Dataset(row.dataset).source.value,
                    row.reference_date,
                    row.source_updated_at,
                    row.published_at,
                    row.last_success_at,
                )
                for row in rows
            )

    @staticmethod
    def _dataset_snapshots(session: Session) -> tuple[DatasetSnapshot, ...]:
        return tuple(
            DatasetSnapshot(row.dataset, row.file_sha256, row.source_updated_at,
                            row.reference_date, row.published_at, row.record_count,
                            row.current_run_id)
            for row in session.execute(
                select(TrustRegDatasetRow).order_by(TrustRegDatasetRow.dataset)).scalars())

    def datasets_snapshot(self) -> tuple[DatasetSnapshot, ...]:
        with self._sessions() as session:
            return self._dataset_snapshots(session)

    def snapshot(self) -> tuple[tuple[DatasetSnapshot, ...],
                                tuple[dict[str, str | None], ...]]:
        """Base derivada inteira, numa só transação, para o pacote ODbL. No PostgreSQL a leitura
        é REPEATABLE READ: metadados e registros vêm do mesmo instante. No SQLite a transação de
        leitura já vê um único instante."""
        with self._sessions() as session:
            if session.get_bind().dialect.name == "postgresql":
                session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            datasets = self._dataset_snapshots(session)
            records = tuple(
                {name: getattr(row, name) for name in EXPORT_FIELDS}
                for row in session.execute(
                    select(TrustRegEntityRow).order_by(
                        TrustRegEntityRow.dataset, TrustRegEntityRow.source_record_key)
                ).scalars())
        return datasets, records

    def count_current(self, dataset: Dataset) -> int:
        with self._sessions() as session:
            return int(
                session.execute(
                    select(func.count())
                    .select_from(TrustRegEntityRow)
                    .where(
                        TrustRegEntityRow.dataset == dataset.value,
                        TrustRegEntityRow.absent_since.is_(None),
                    )
                ).scalar_one()
            )


def _match(row: TrustRegEntityRow) -> RegulatoryMatch:
    return RegulatoryMatch(
        cnpj_full=row.cnpj_full,
        cnpj_root=row.cnpj_root,
        legal_name=row.legal_name,
        trade_name=row.trade_name,
        source=row.source,
        dataset=row.dataset,
        institution_type=row.institution_type,
        regulatory_category=row.regulatory_category,
        status_raw=row.regulatory_status_raw,
        secondary_status_raw=row.secondary_status_raw,
        valid_from=row.valid_from,
        valid_until=row.valid_until,
        reference_date=row.reference_date,
        source_updated_at=row.source_updated_at,
    )
