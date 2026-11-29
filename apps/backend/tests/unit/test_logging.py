import json
import logging
import sys

import pytest

from verity.shared.infrastructure.logging import REDACTED, JsonFormatter, request_id_var

SENTINEL = "SENTINEL-9f3c2a"


def _format(message: str, *args: object, **extra: object) -> str:
    record = logging.LogRecord("verity.test", logging.INFO, __file__, 1, message, args, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return JsonFormatter().format(record)


@pytest.mark.parametrize(
    "message",
    [
        f"login password={SENTINEL}",
        f"header Authorization: Bearer {SENTINEL}",
        f"-----BEGIN PRIVATE KEY-----\n{SENTINEL}\n-----END PRIVATE KEY-----",
        f"api_key: {SENTINEL}",
    ],
)
def test_secrets_in_message_are_redacted(message: str) -> None:
    line = _format(message)
    assert SENTINEL not in line
    assert REDACTED in line


def test_sensitive_extra_fields_are_redacted() -> None:
    line = _format("request", token=SENTINEL, details={"cookie": SENTINEL, "path": "/health"},
                   app_secret_key=SENTINEL)
    assert SENTINEL not in line
    assert json.loads(line)["details"]["path"] == "/health"


def test_record_is_single_line_json_with_request_id() -> None:
    token = request_id_var.set("req-12345678")
    try:
        line = _format("forged\n{\"level\": \"ERROR\"}")
    finally:
        request_id_var.reset(token)
    assert "\n" not in line
    payload = json.loads(line)
    assert payload["level"] == "INFO"
    assert payload["request_id"] == "req-12345678"


def test_exception_text_is_scrubbed() -> None:
    try:
        raise RuntimeError(f"failed with token={SENTINEL}")
    except RuntimeError:
        record = logging.LogRecord("verity.test", logging.ERROR, __file__, 1, "boom", (),
                                   sys.exc_info())
    line = JsonFormatter().format(record)
    assert SENTINEL not in line
    assert "\n" not in line
