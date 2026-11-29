"""Âncoras e documento assinado lidos de arquivos somente leitura (D-F2-3). Sem rede."""

from pathlib import Path
from typing import Final

from trust_core import CanonicalizationError, loads_strict

from verity.trust.application.ports import SourceUnavailableError
from verity.trust.domain.model import SignedDocument, TrustAnchors
from verity.trust.domain.schema import SchemaError, parse_anchors, parse_signed_document

MAX_FILE_BYTES: Final = 5 * 1024 * 1024


def _read_json(path: Path | None) -> object:
    if path is None:
        raise SourceUnavailableError("path not configured")
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
    except OSError as error:
        raise SourceUnavailableError("file not readable") from error
    if len(data) > MAX_FILE_BYTES:
        raise SchemaError("file too large")
    try:
        return loads_strict(data)
    except CanonicalizationError as error:
        raise SchemaError("invalid JSON") from error


class FileTrustAnchorSource:
    def __init__(self, path: Path | None) -> None:
        self._path = path

    def load(self) -> TrustAnchors:
        return parse_anchors(_read_json(self._path))


class FileRegistryDocumentSource:
    def __init__(self, path: Path | None) -> None:
        self._path = path

    def load(self) -> SignedDocument:
        return parse_signed_document(_read_json(self._path))
