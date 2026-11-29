"""Persistência de contadores agregados (CN-31)."""

from collections.abc import Mapping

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
