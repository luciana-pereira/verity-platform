from datetime import datetime, timedelta, timezone

import pytest

from verity.shared.kernel.clock import SystemClock, to_rfc3339
from verity.shared.kernel.ids import is_valid_id, new_id


def test_system_clock_is_timezone_aware() -> None:
    assert SystemClock().now().utcoffset() == timedelta(0)


def test_rfc3339_normalizes_to_utc_with_z() -> None:
    moment = datetime(2026, 11, 28, 9, 0, tzinfo=timezone(timedelta(hours=-3)))
    assert to_rfc3339(moment) == "2026-11-28T12:00:00.000000Z"


def test_rfc3339_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        to_rfc3339(datetime(2026, 11, 28, 12, 0))


def test_new_ids_are_unique_uuid4() -> None:
    ids = {new_id() for _ in range(1000)}
    assert len(ids) == 1000
    assert all(is_valid_id(value) for value in ids)


@pytest.mark.parametrize(
    "value",
    [
        "",
        "not-a-uuid",
        "00000000-0000-1000-8000-000000000000",  # versão 1
        "6F9619FF-8B86-4D11-B42D-00C04FC964FF",  # forma não canônica (maiúsculas)
    ],
)
def test_is_valid_id_rejects_other_forms(value: str) -> None:
    assert not is_valid_id(value)
