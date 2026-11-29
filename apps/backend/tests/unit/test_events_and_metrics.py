import pytest

from verity.shared.kernel.events import EventValidationError, integration_event
from verity.shared.kernel.ids import new_id
from verity.shared.kernel.metrics import MetricValidationError, label_key

OCCURRED_AT = "2026-11-28T12:00:00.000000Z"


def test_integration_event_payload_is_read_only() -> None:
    envelope = integration_event(
        event_id=new_id(), event_type="ChannelRevoked", event_version=1,
        occurred_at=OCCURRED_AT, payload={"channel_id": "c-1"},
    )
    with pytest.raises(TypeError):
        envelope.payload["channel_id"] = "other"  # type: ignore[index]


@pytest.mark.parametrize("event_type", ["AuditRecorded", "TimelineEntryAdded", "channelrevoked"])
def test_local_facts_are_not_integration_events(event_type: str) -> None:
    with pytest.raises(EventValidationError, match="CN-32"):
        integration_event(event_id=new_id(), event_type=event_type, event_version=1,
                          occurred_at=OCCURRED_AT, payload={})


@pytest.mark.parametrize(
    "payload",
    [{"token": "abc"}, {"details": {"Private_Key": "x"}}, {"items": [{"message_text": "hi"}]}],
)
def test_payload_with_sensitive_keys_is_rejected(payload: dict[str, object]) -> None:
    with pytest.raises(EventValidationError, match="forbidden"):
        integration_event(event_id=new_id(), event_type="IncidentDeclared", event_version=1,
                          occurred_at=OCCURRED_AT, payload=payload)


def test_invalid_version_and_float_payload_are_rejected() -> None:
    with pytest.raises(EventValidationError):
        integration_event(event_id=new_id(), event_type="IncidentClosed", event_version=0,
                          occurred_at=OCCURRED_AT, payload={})
    with pytest.raises(ValueError, match="float"):
        integration_event(event_id=new_id(), event_type="IncidentClosed", event_version=1,
                          occurred_at=OCCURRED_AT, payload={"score": 0.5})


def test_label_key_is_stable_and_sorted() -> None:
    key = label_key("verification_completed", {"state": "RECOGNIZED", "reason_code": "OK"})
    assert key == "reason_code=OK,state=RECOGNIZED"


@pytest.mark.parametrize(
    ("metric", "labels"),
    [
        ("unknown_metric", {}),
        ("verification_completed", {"identifier": "ABC"}),
        ("verification_completed", {"state": "https://phish.example"}),
        ("verification_completed", {"state": "0xAbC123"}),
        ("transaction_analyzed", {"mode": "192.168.0.1"}),
    ],
)
def test_metrics_reject_individual_or_free_text_data(metric: str, labels: dict[str, str]) -> None:
    # CN-31: contadores não guardam identificador, URL, endereço, IP nem texto livre.
    with pytest.raises(MetricValidationError):
        label_key(metric, labels)
