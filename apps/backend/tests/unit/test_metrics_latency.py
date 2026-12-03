import pytest

from verity.shared.kernel.metrics import (
    LATENCY_BUCKETS_MS,
    LATENCY_OVERFLOW_BUCKET,
    MetricValidationError,
    label_key,
    latency_bucket,
    latency_quantile_upper_bound_ms,
)


@pytest.mark.parametrize(
    ("seconds", "bucket"),
    [
        (0.0, "LE_50MS"), (0.05, "LE_50MS"), (0.0501, "LE_100MS"), (0.25, "LE_250MS"),
        (0.9, "LE_1S"), (1.0, "LE_1S"), (2.9, "LE_3S"), (5.99, "LE_6S"), (7.0, "LE_8S"),
        (10.0, "LE_10S"), (10.001, LATENCY_OVERFLOW_BUCKET), (-1.0, "LE_50MS"),
    ],
)
def test_latency_bucket_boundaries(seconds: float, bucket: str) -> None:
    assert latency_bucket(seconds) == bucket


def test_every_bucket_code_is_a_valid_metric_label() -> None:
    for code, _ in LATENCY_BUCKETS_MS:
        label_key("verification_latency", {"input_type": "DOMAIN", "bucket": code})
    label_key("verification_latency", {"input_type": "DOMAIN", "bucket": LATENCY_OVERFLOW_BUCKET})


def test_latency_labels_cannot_carry_an_identifier() -> None:
    with pytest.raises(MetricValidationError):
        label_key("verification_latency", {"input_type": "glina.example", "bucket": "LE_1S"})
    with pytest.raises(MetricValidationError):
        label_key("verification_latency", {"input_type": "DOMAIN", "bucket": "LE_1S", "value": "X"})


def test_quantile_upper_bound_uses_the_bucket_that_holds_the_quantile() -> None:
    counts = {"LE_50MS": 90, "LE_100MS": 5, "LE_1S": 4, "LE_3S": 1}
    assert latency_quantile_upper_bound_ms(counts, 0.50) == 50
    assert latency_quantile_upper_bound_ms(counts, 0.95) == 100
    assert latency_quantile_upper_bound_ms(counts, 0.99) == 1000
    assert latency_quantile_upper_bound_ms(counts, 1.0) == 3000


def test_quantile_is_unknown_without_samples_or_beyond_ten_seconds() -> None:
    assert latency_quantile_upper_bound_ms({}, 0.95) is None
    beyond = {"LE_50MS": 1, LATENCY_OVERFLOW_BUCKET: 9}
    assert latency_quantile_upper_bound_ms(beyond, 0.95) is None
