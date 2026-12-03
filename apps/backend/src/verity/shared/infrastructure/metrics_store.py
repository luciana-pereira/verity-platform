"""Persistência de contadores agregados (CN-31)."""

from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session

from verity.shared.infrastructure.db import MetricCounterRow
from verity.shared.kernel.clock import ClockPort
from verity.shared.kernel.metrics import label_key


def increment(
    session: Session, clock: ClockPort, metric: str, labels: Mapping[str, str]
) -> int:
    key = label_key(metric, labels)
    day = clock.now().date().isoformat()
    row = session.get(MetricCounterRow, {"metric": metric, "label_key": key, "day": day})
    if row is None:
        row = MetricCounterRow(metric=metric, label_key=key, day=day, count=0)
        session.add(row)
    row.count += 1
    session.flush()
    return row.count

def latency_counts(session: Session, input_type: str | None = None) -> dict[str, int]:
    """Soma, por faixa, as contagens de latência de todos os dias (opcionalmente de um tipo)."""
    rows = session.execute(
        select(MetricCounterRow.label_key, MetricCounterRow.count)
        .where(MetricCounterRow.metric == "verification_latency")
    ).all()
    totals: dict[str, int] = {}
    for key, count in rows:
        labels = dict(part.split("=", 1) for part in key.split(","))
        if input_type is not None and labels.get("input_type") != input_type:
            continue
        bucket = labels["bucket"]
        totals[bucket] = totals.get(bucket, 0) + count
    return totals
