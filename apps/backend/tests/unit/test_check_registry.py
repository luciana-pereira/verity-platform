"""scripts/check-registry.py: monitor e validação do registro assinado, sem assinar nada.
Documentos assinados com chave efêmera (tests/trust_support.py); a rede é simulada."""
import copy
import importlib.util
import json
import sys
from datetime import timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from trust_core import REGISTRY_PREFIX, document_hash, signing_input

from tests.support import BACKEND_DIR
from tests.trust_support import NOW, DocumentSigner, anchors, ts

SCRIPT = BACKEND_DIR.parents[1] / "scripts" / "check-registry.py"
MARGIN = timedelta(hours=6)


def _module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_registry", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_registry"] = module
    spec.loader.exec_module(module)
    return module


check = _module()
SIGNER = DocumentSigner()
ANCHORS = anchors(SIGNER)


def doc(sequence: int = 1, hours: int = 24, start_offset: timedelta = timedelta(0),
        previous: dict[str, Any] | None = None, **overrides: Any) -> dict[str, Any]:
    if previous is not None:
        overrides.setdefault("previous_document_hash", str(document_hash(
            signing_input(REGISTRY_PREFIX, previous["payload"]))))
    return SIGNER.sign(SIGNER.payload(sequence=sequence, start=NOW + start_offset, hours=hours,
                                      **overrides))


def run(document: dict[str, Any], at_hours: float, **kwargs: Any) -> Any:
    return check.check_document(document, ANCHORS, NOW + timedelta(hours=at_hours), MARGIN,
                                **kwargs)


# ---------------------------------------------------------------- validade --------------------
def test_a_fresh_registry_is_valid_with_hours_left() -> None:
    report = run(doc(), 1)
    assert (report.status, report.signature_valid, report.hours_left) == ("VALID", True, 23.0)
    assert check.exit_code(report) == check.OK
    assert report.alerts == []


@pytest.mark.parametrize(("at", "status"), [(17.9, "VALID"), (18.0, "EXPIRING_SOON"),
                                            (23.99, "EXPIRING_SOON")])
def test_the_alert_margin_is_six_hours(at: float, status: str) -> None:
    report = run(doc(), at)
    assert report.status == status
    if status == "EXPIRING_SOON":
        assert check.exit_code(report) == check.EXPIRING_SOON
        assert "vence em" in report.alerts[0]


def test_the_margin_is_configurable() -> None:
    report = check.check_document(doc(), ANCHORS, NOW + timedelta(hours=10), timedelta(hours=16))
    assert report.status == "EXPIRING_SOON"


def test_an_expired_registry_is_a_problem_but_its_signature_is_reported_valid() -> None:
    report = run(doc(), 24)  # expires_at estrito, sem tolerância
    assert (report.status, report.reasons, report.signature_valid) == \
        ("EXPIRED", ["REGISTRY_EXPIRED"], True)
    assert report.hours_left == 0.0
    assert check.exit_code(report) == check.PROBLEM


def test_a_registry_that_is_not_yet_valid_is_a_problem() -> None:
    report = run(doc(start_offset=timedelta(hours=2), issued_at=ts(NOW)), 0)
    assert report.status == "NOT_YET_VALID"
    assert check.exit_code(report) == check.PROBLEM


def test_validity_longer_than_24_hours_is_invalid() -> None:
    report = run(doc(hours=25), 1)
    assert (report.status, report.reasons) == ("INVALID", ["VALIDITY_TOO_LONG"])


# ---------------------------------------------------------------- assinatura e integridade -----
def test_a_tampered_payload_fails_the_signature() -> None:
    tampered = copy.deepcopy(doc())
    tampered["payload"]["entries"][0]["normalized_value"] = "https://glina-falso.example"
    report = run(tampered, 1)
    assert (report.status, report.reasons, report.signature_valid) == \
        ("INVALID", ["SIGNATURE_INVALID"], False)


def test_a_document_signed_by_a_key_outside_the_anchors_is_refused() -> None:
    other = DocumentSigner()
    report = check.check_document(other.sign(other.payload()), ANCHORS,
                                  NOW + timedelta(hours=1), MARGIN)
    assert (report.status, report.reasons) == ("INVALID", ["KEY_UNKNOWN"])


def test_a_malformed_document_is_schema_invalid() -> None:
    report = run({"payload": {"sequence": 1}, "signature": "x", "key_id": "y"}, 1)
    assert report.status == "INVALID"
    assert report.reasons == ["SCHEMA_INVALID"]


# ---------------------------------------------------------------- sequência --------------------
def test_a_renewed_candidate_must_chain_to_the_previous_document() -> None:
    first = doc(1)
    second = doc(2, previous=first)
    report = run(second, 1, previous=first, candidate=True)
    assert (report.status, report.previous_sequence) == ("VALID", 1)


def test_a_rollback_to_an_older_sequence_is_refused() -> None:
    first = doc(2)
    older = doc(1)
    report = run(older, 1, previous=first)
    assert report.status == "INVALID"
    assert "ROLLBACK_DETECTED" in report.reasons


def test_the_same_sequence_with_a_different_document_is_a_conflict() -> None:
    first = doc(1)
    other = doc(1, code_prefixes=["GLN"])
    report = run(other, 1, previous=first)
    assert report.status == "INVALID"
    assert "SEQUENCE_CONFLICT" in report.reasons


def test_a_wrong_previous_hash_is_refused() -> None:
    first = doc(1)
    second = doc(2, previous_document_hash="0" * 64)
    report = run(second, 1, previous=first, candidate=True)
    assert (report.status, report.reasons) == ("INVALID", ["PREVIOUS_HASH_MISMATCH"])


def test_a_candidate_that_was_not_renewed_is_refused() -> None:
    first = doc(1)
    report = run(first, 1, previous=first, candidate=True)
    assert (report.status, report.reasons) == ("INVALID", ["NOT_RENEWED"])


def test_the_monitor_accepts_the_same_published_document() -> None:
    first = doc(1)
    assert run(first, 1, previous=first).status == "VALID"


def test_an_expired_document_with_a_rollback_is_still_reported_as_invalid() -> None:
    newer = doc(3)
    older = doc(2)
    report = run(older, 30, previous=newer)
    assert report.status == "INVALID"
    assert report.reasons[0] == "REGISTRY_EXPIRED" and "ROLLBACK_DETECTED" in report.reasons


# ---------------------------------------------------------------- publicado --------------------
def _served(document: dict[str, Any]) -> bytes:
    return json.dumps({"payload": document["payload"], "signature": document["signature"],
                       "key_id": document["key_id"]}).encode()


def test_the_published_registry_matches_the_repository() -> None:
    document = doc()
    report = run(document, 1)
    report.published = check.check_published("https://verity.example", ANCHORS, report,
                                             NOW + timedelta(hours=1), MARGIN,
                                             lambda url: (200, _served(document)))
    assert report.published["matches_repository"] is True
    assert report.published["url"] == "https://verity.example/api/v1/registry/current"
    assert check.exit_code(report) == check.OK


def test_a_published_503_is_an_alert_with_the_reason() -> None:
    report = run(doc(), 1)
    report.published = check.check_published(
        "https://verity.example", ANCHORS, report, NOW + timedelta(hours=1), MARGIN,
        lambda url: (503, b'{"reason_codes": ["REGISTRY_EXPIRED"]}'))
    assert report.published["reason_codes"] == ["REGISTRY_EXPIRED"]
    assert check.exit_code(report) == check.PROBLEM
    assert any("REGISTRY_EXPIRED" in alert for alert in report.alerts)


def test_a_published_registry_different_from_the_repository_is_an_alert() -> None:
    repo_doc, served_doc = doc(2), doc(1)
    report = run(repo_doc, 1)
    report.published = check.check_published("https://verity.example", ANCHORS, report,
                                             NOW + timedelta(hours=1), MARGIN,
                                             lambda url: (200, _served(served_doc)))
    assert report.published["matches_repository"] is False
    assert check.exit_code(report) == check.PROBLEM


def test_an_unreachable_application_is_an_alert_not_a_success() -> None:
    def down(url: str) -> tuple[int, bytes]:
        raise TimeoutError

    report = run(doc(), 1)
    report.published = check.check_published("https://verity.example", ANCHORS, report,
                                             NOW + timedelta(hours=1), MARGIN, down)
    assert report.published == {"url": "https://verity.example/api/v1/registry/current",
                                "reachable": False, "error": "TimeoutError"}
    assert check.exit_code(report) == check.PROBLEM


@pytest.mark.parametrize("url", ["http://verity.example", "https://verity.example/outra",
                                 "https://user@verity.example", "ftp://verity.example",
                                 "https://verity.example?x=1"])
def test_only_an_https_base_url_is_accepted(url: str) -> None:
    with pytest.raises(ValueError):
        check.check_published(url, ANCHORS, check.Report(), NOW, MARGIN,
                              lambda u: (200, b"{}"))


# ---------------------------------------------------------------- CLI --------------------------
def _files(tmp_path: Path, document: dict[str, Any]) -> list[str]:
    (tmp_path / "r.json").write_text(json.dumps(document), encoding="utf-8")
    (tmp_path / "a.json").write_text(json.dumps(ANCHORS), encoding="utf-8")
    return ["--document", str(tmp_path / "r.json"), "--anchors", str(tmp_path / "a.json")]


def test_cli_writes_json_and_never_prints_key_material(tmp_path: Path,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "result.json"
    code = check.main([*_files(tmp_path, doc()), "--json-out", str(out)],
                      now=NOW + timedelta(hours=20))
    assert code == check.EXPIRING_SOON
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["status"] == "EXPIRING_SOON" and result["sequence"] == 1
    printed = capsys.readouterr().out
    assert "EXPIRING_SOON" in printed
    assert "PRIVATE KEY" not in printed and "signature" not in printed.lower()


def test_cli_reports_missing_files_as_usage_error(tmp_path: Path) -> None:
    assert check.main(["--document", str(tmp_path / "nao-existe.json")], now=NOW) == check.USAGE


def test_cli_validates_the_margin(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        check.main([*_files(tmp_path, doc()), "--margin-hours", "30"], now=NOW)


def test_the_script_never_touches_private_keys() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    assert "Ed25519PrivateKey" not in text and "private_key" not in text
    assert "load_pem_private_key" not in text and ".sign(" not in text
