"""Logs estruturados em JSON, de uma linha, com sanitização (QA-SEC-07, SC-17, T-40)."""

import json
import logging
import re
from contextvars import ContextVar
from typing import Final

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

REDACTED: Final = "[REDACTED]"
SENSITIVE_KEYS: Final = frozenset(
    {"password", "passwd", "token", "access_token", "refresh_token", "secret", "app_secret_key",
     "private_key", "api_key", "authorization", "cookie", "set-cookie", "session",
     "csrf_token", "message_text", "raw_identifier", "calldata"}
)
_SECRET_PATTERNS: Final = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.S),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+"),
    re.compile(r"(?i)\b(password|passwd|token|secret|api[_-]?key)\s*[=:]\s*\S+"),
)
_STANDARD_ATTRS: Final = frozenset(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}


def _scrub_text(text: str) -> str:
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def _sanitize(value: object, key: str | None = None) -> object:
    if key is not None and key.lower() in SENSITIVE_KEYS:
        return REDACTED
    if isinstance(value, dict):
        return {str(k): _sanitize(v, str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_sanitize(item) for item in value]
    if isinstance(value, str):
        return _scrub_text(value)
    if value is None or isinstance(value, bool | int | float):
        return value
    return _scrub_text(repr(value))


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "level": record.levelname,
            "logger": record.name,
            "message": _scrub_text(record.getMessage()),
            "request_id": request_id_var.get(),
        }
        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = _sanitize(value, key)
        if record.exc_info:
            payload["exception"] = _scrub_text(self.formatException(record.exc_info))
        # json.dumps escapa quebras de linha e caracteres de controle: um registro por linha.
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
