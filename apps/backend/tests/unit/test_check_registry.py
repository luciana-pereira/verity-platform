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
                      now=NOW + timedelta(hours=20), roots=(str(tmp_path),))
    assert code == check.EXPIRING_SOON
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["status"] == "EXPIRING_SOON" and result["sequence"] == 1
    printed = capsys.readouterr().out
    assert "EXPIRING_SOON" in printed
    assert "PRIVATE KEY" not in printed and "signature" not in printed.lower()


def test_cli_reports_missing_files_as_usage_error(tmp_path: Path) -> None:
    assert check.main(["--document", str(tmp_path / "nao-existe.json")], now=NOW,
                      roots=(str(tmp_path),)) == check.USAGE


def test_cli_validates_the_margin(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        check.main([*_files(tmp_path, doc()), "--margin-hours", "30"], now=NOW,
                   roots=(str(tmp_path),))


def test_the_script_never_touches_private_keys() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    assert "Ed25519PrivateKey" not in text and "private_key" not in text
    assert "load_pem_private_key" not in text and ".sign(" not in text


# ---------------------------------------------------------------- caminhos (S2083) -------------
@pytest.fixture
def area(tmp_path: Path) -> tuple[Path, Path, tuple[str, ...]]:
    """Diretório autorizado com registro e âncoras, e um diretório vizinho fora dele."""
    allowed, outside = tmp_path / "permitido", tmp_path / "fora"
    allowed.mkdir()
    outside.mkdir()
    (allowed / "r.json").write_text(json.dumps(doc()), encoding="utf-8")
    (allowed / "a.json").write_text(json.dumps(ANCHORS), encoding="utf-8")
    (outside / "r.json").write_text(json.dumps(doc()), encoding="utf-8")
    return allowed, outside, (str(allowed),)


def _cli(allowed: Path, roots: tuple[str, ...], *extra: str) -> int:
    code: int = check.main(["--document", str(allowed / "r.json"), "--anchors",
                       str(allowed / "a.json"), *extra], now=NOW + timedelta(hours=1),
                      roots=roots)
    return code


def test_valid_paths_inside_the_allowed_directory_are_accepted(
        area: tuple[Path, Path, tuple[str, ...]], monkeypatch: pytest.MonkeyPatch) -> None:
    allowed, _, roots = area
    monkeypatch.chdir(allowed)
    assert check.main(["--document", "r.json", "--anchors", "./a.json", "--json-out",
                       "saida.json"], now=NOW + timedelta(hours=1), roots=roots) == check.OK
    assert json.loads((allowed / "saida.json").read_text(encoding="utf-8"))["status"] == "VALID"


@pytest.mark.parametrize("option", ["--document", "--previous"])
def test_traversal_out_of_the_allowed_directory_is_refused(
        area: tuple[Path, Path, tuple[str, ...]], option: str,
        capsys: pytest.CaptureFixture[str]) -> None:
    allowed, _, roots = area
    escaped = str(allowed / ".." / "fora" / "r.json")
    args = [option, escaped] if option == "--previous" else []
    code = (check.main(["--document", escaped, "--anchors", str(allowed / "a.json")],
                       now=NOW, roots=roots) if option == "--document"
            else _cli(allowed, roots, *args))
    assert code == check.USAGE
    assert "caminho recusado" in capsys.readouterr().err


def test_an_absolute_path_outside_the_allowed_directory_is_refused(
        area: tuple[Path, Path, tuple[str, ...]]) -> None:
    allowed, outside, roots = area
    assert _cli(allowed, roots, "--previous", str(outside / "r.json")) == check.USAGE
    assert _cli(allowed, roots, "--previous", "/etc/passwd") == check.USAGE


def test_a_symlink_inside_that_points_outside_is_refused_for_reading(
        area: tuple[Path, Path, tuple[str, ...]]) -> None:
    allowed, outside, roots = area
    (allowed / "link.json").symlink_to(outside / "r.json")
    assert _cli(allowed, roots, "--previous", str(allowed / "link.json")) == check.USAGE


def test_a_symlink_inside_that_points_inside_is_accepted(
        area: tuple[Path, Path, tuple[str, ...]]) -> None:
    allowed, _, roots = area
    (allowed / "anterior.json").symlink_to(allowed / "r.json")
    assert _cli(allowed, roots, "--previous", str(allowed / "anterior.json")) == check.OK


@pytest.mark.parametrize("absolute", [False, True])
def test_output_outside_the_allowed_directory_is_refused(
        area: tuple[Path, Path, tuple[str, ...]], absolute: bool,
        monkeypatch: pytest.MonkeyPatch) -> None:
    allowed, outside, roots = area
    monkeypatch.chdir(allowed)
    target = str(outside / "saida.json") if absolute else "../fora/saida.json"
    assert _cli(allowed, roots, "--json-out", target) == check.USAGE
    assert not (outside / "saida.json").exists()


def test_output_through_a_symlink_is_refused_and_the_target_is_untouched(
        area: tuple[Path, Path, tuple[str, ...]]) -> None:
    allowed, outside, roots = area
    victim = outside / "alvo.txt"
    victim.write_text("original", encoding="utf-8")
    (allowed / "saida.json").symlink_to(victim)
    assert _cli(allowed, roots, "--json-out", str(allowed / "saida.json")) == check.USAGE
    assert victim.read_text(encoding="utf-8") == "original"


def test_output_in_a_symlinked_directory_pointing_outside_is_refused(
        area: tuple[Path, Path, tuple[str, ...]]) -> None:
    allowed, outside, roots = area
    (allowed / "pasta").symlink_to(outside, target_is_directory=True)
    assert _cli(allowed, roots, "--json-out", str(allowed / "pasta" / "saida.json")) \
        == check.USAGE
    assert not (outside / "saida.json").exists()


def test_a_directory_as_output_and_a_null_byte_are_refused(
        area: tuple[Path, Path, tuple[str, ...]]) -> None:
    allowed, _, roots = area
    (allowed / "dir").mkdir()
    assert _cli(allowed, roots, "--json-out", str(allowed / "dir")) == check.USAGE
    with pytest.raises(check.UnsafePathError):
        check.safe_input_file("r\x00.json", roots)


def test_a_step_summary_outside_the_allowed_directories_is_skipped(
        area: tuple[Path, Path, tuple[str, ...]], monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    allowed, outside, roots = area
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(outside / "resumo.md"))
    assert _cli(allowed, roots) == check.OK
    assert not (outside / "resumo.md").exists()
    assert "resumo não gravado" in capsys.readouterr().err


def test_default_roots_are_the_repository_and_runner_temp(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    roots = check.allowed_roots()
    assert roots == (str(check.REPO.resolve()), str(tmp_path.resolve()))
    monkeypatch.delenv("RUNNER_TEMP")
    assert check.allowed_roots() == (str(check.REPO.resolve()),)


# ---------------------------------------------------------------- expirado nunca passa ---------
def _expired_cli(tmp_path: Path, *extra: str, fetch: Any = None) -> tuple[int, dict[str, Any]]:
    out = tmp_path / "out.json"
    kwargs: dict[str, Any] = {"now": NOW + timedelta(hours=30), "roots": (str(tmp_path),)}
    if fetch is not None:
        kwargs["fetch"] = fetch
    code = check.main([*_files(tmp_path, doc()), "--json-out", str(out), *extra], **kwargs)
    return code, json.loads(out.read_text(encoding="utf-8"))


def test_document_mode_reports_expired_with_a_valid_signature_and_fails(tmp_path: Path) -> None:
    code, result = _expired_cli(tmp_path)
    assert (result["status"], result["signature_valid"], result["reasons"]) == \
        ("EXPIRED", True, ["REGISTRY_EXPIRED"])
    assert code == check.PROBLEM


def test_candidate_mode_never_accepts_an_expired_candidate(tmp_path: Path) -> None:
    first = doc(1)
    (tmp_path / "prev.json").write_text(json.dumps(first), encoding="utf-8")
    out = tmp_path / "out.json"
    files = _files(tmp_path, doc(2, previous=first))
    code = check.main([*files, "--previous", str(tmp_path / "prev.json"), "--candidate",
                       "--json-out", str(out)], now=NOW + timedelta(hours=30),
                      roots=(str(tmp_path),))
    assert code == check.PROBLEM
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "EXPIRED"


def test_published_mode_blocks_an_expired_registry_reported_by_the_application(
        tmp_path: Path) -> None:
    code, result = _expired_cli(
        tmp_path, "--public-url", "https://verity.example",
        fetch=lambda url: (503, b'{"reason_codes": ["REGISTRY_EXPIRED"]}'))
    assert code == check.PROBLEM
    assert result["published"]["reason_codes"] == ["REGISTRY_EXPIRED"]


def test_published_mode_blocks_an_expired_registry_even_if_the_application_serves_it(
        tmp_path: Path) -> None:
    document = doc()
    code, result = _expired_cli(tmp_path, "--public-url", "https://verity.example",
                                fetch=lambda url: (200, _served(document)))
    assert code == check.PROBLEM
    assert result["published"]["status"] == "EXPIRED"


@pytest.mark.parametrize("status", ["EXPIRED", "INVALID", "NOT_YET_VALID", "UNKNOWN"])
def test_no_non_valid_status_ever_maps_to_a_passing_exit_code(status: str) -> None:
    report = check.Report(status=status)
    assert check.exit_code(report) == check.PROBLEM


# ---------------------------------------------------------------- política de expiração --------
def _policy_cli(tmp_path: Path, document: dict[str, Any], at_hours: float, *extra: str,
                fetch: Any = None) -> tuple[int, dict[str, Any]]:
    out = tmp_path / "policy.json"
    kwargs: dict[str, Any] = {"now": NOW + timedelta(hours=at_hours), "roots": (str(tmp_path),)}
    if fetch is not None:
        kwargs["fetch"] = fetch
    code = check.main([*_files(tmp_path, document), "--json-out", str(out), *extra], **kwargs)
    return code, json.loads(out.read_text(encoding="utf-8"))


def test_the_cli_default_policy_is_fail(tmp_path: Path) -> None:
    code, result = _policy_cli(tmp_path, doc(), 30)
    assert (code, result["status"], result["expiry_policy"], result["expiry_warned"]) == \
        (check.PROBLEM, "EXPIRED", "fail", False)


def test_document_warn_turns_expiry_into_a_warning_but_keeps_the_expired_status(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    code, result = _policy_cli(tmp_path, doc(), 30, "--expiry-policy", "warn")
    assert code == check.OK
    assert (result["status"], result["signature_valid"], result["reasons"]) == \
        ("EXPIRED", True, ["REGISTRY_EXPIRED"])
    assert (result["expiry_policy"], result["expiry_warned"]) == ("warn", True)
    printed = capsys.readouterr().out
    assert "::warning title=Registro assinado::" in printed and "::error" not in printed
    assert "não** está apto para uso em produção" in printed
    assert "| Estado | EXPIRED |" in printed


def test_document_warn_also_covers_the_expiry_margin(tmp_path: Path) -> None:
    code, result = _policy_cli(tmp_path, doc(), 20, "--expiry-policy", "warn")
    assert (code, result["status"], result["expiry_warned"]) == (check.OK, "EXPIRING_SOON", True)


def test_document_warn_on_a_valid_registry_is_a_plain_success(tmp_path: Path) -> None:
    code, result = _policy_cli(tmp_path, doc(), 1, "--expiry-policy", "warn")
    assert (code, result["status"], result["expiry_warned"]) == (check.OK, "VALID", False)


def _tampered() -> dict[str, Any]:
    tampered = copy.deepcopy(doc())
    tampered["payload"]["entries"][0]["normalized_value"] = "https://glina-falso.example"
    return tampered


@pytest.mark.parametrize(("name", "make", "at"), [
    ("assinatura inválida", _tampered, 30),
    ("chave desconhecida", lambda: (lambda s: s.sign(s.payload()))(DocumentSigner()), 30),
    ("schema inválido", lambda: {"payload": {"sequence": 1}, "signature": "x", "key_id": "y"}, 30),
    ("ainda não vigente", lambda: doc(start_offset=timedelta(hours=40), issued_at=ts(NOW)), 30),
    ("validade acima de 24 h", lambda: doc(hours=25), 30),
])
def test_document_warn_never_excuses_a_non_temporal_failure(
        tmp_path: Path, name: str, make: Any, at: float) -> None:
    code, result = _policy_cli(tmp_path, make(), at, "--expiry-policy", "warn")
    assert code == check.PROBLEM, name
    assert result["expiry_warned"] is False
    assert result["status"] != "VALID"


def test_document_warn_never_excuses_a_rollback_on_an_expired_document(tmp_path: Path) -> None:
    (tmp_path / "prev.json").write_text(json.dumps(doc(3)), encoding="utf-8")
    code, result = _policy_cli(tmp_path, doc(2), 30, "--previous", str(tmp_path / "prev.json"),
                               "--expiry-policy", "warn")
    assert code == check.PROBLEM
    assert "ROLLBACK_DETECTED" in result["reasons"]


def test_document_warn_never_excuses_a_broken_chain_on_an_expired_document(
        tmp_path: Path) -> None:
    (tmp_path / "prev.json").write_text(json.dumps(doc(1)), encoding="utf-8")
    broken = doc(2, previous_document_hash="0" * 64)
    code, result = _policy_cli(tmp_path, broken, 30, "--previous", str(tmp_path / "prev.json"),
                               "--expiry-policy", "warn")
    assert code == check.PROBLEM
    assert result["status"] == "INVALID" and "PREVIOUS_HASH_MISMATCH" in result["reasons"]


@pytest.mark.parametrize("extra", [
    ["--candidate"],
    ["--public-url", "https://verity.example"],
    ["--candidate", "--public-url", "https://verity.example"],
])
def test_warn_cannot_be_combined_with_candidate_or_published(
        tmp_path: Path, extra: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        check.main([*_files(tmp_path, doc()), "--expiry-policy", "warn", *extra],
                   now=NOW + timedelta(hours=30), roots=(str(tmp_path),),
                   fetch=lambda url: (200, b"{}"))
    assert caught.value.code == check.USAGE
    assert "só vale para a validação documental" in capsys.readouterr().err


def test_an_unknown_policy_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as caught:
        check.main([*_files(tmp_path, doc()), "--expiry-policy", "ignore"], now=NOW,
                   roots=(str(tmp_path),))
    assert caught.value.code == check.USAGE
    with pytest.raises(ValueError):
        check.exit_code(check.Report(status="VALID"), "ignore")


def test_candidate_mode_keeps_blocking_an_expired_candidate_under_the_default(
        tmp_path: Path) -> None:
    first = doc(1)
    (tmp_path / "prev.json").write_text(json.dumps(first), encoding="utf-8")
    code, result = _policy_cli(tmp_path, doc(2, previous=first), 30, "--previous",
                               str(tmp_path / "prev.json"), "--candidate")
    assert (code, result["status"], result["expiry_warned"]) == (check.PROBLEM, "EXPIRED", False)


@pytest.mark.parametrize(("http_status", "body"), [
    (503, b'{"reason_codes": ["REGISTRY_EXPIRED"]}'),
    (200, None),  # a aplicação serve o próprio documento expirado
])
def test_published_mode_keeps_blocking_an_expired_registry(
        tmp_path: Path, http_status: int, body: bytes | None) -> None:
    document = doc()
    served = body if body is not None else _served(document)
    code, result = _policy_cli(tmp_path, document, 30, "--public-url", "https://verity.example",
                               fetch=lambda url: (http_status, served))
    assert (code, result["status"], result["expiry_warned"]) == (check.PROBLEM, "EXPIRED", False)


def test_published_mode_blocks_an_expired_served_document_even_if_the_repository_is_valid(
        tmp_path: Path) -> None:
    old = doc(1)
    new = doc(2, start_offset=timedelta(hours=26), previous=old)
    code, result = _policy_cli(tmp_path, new, 27, "--public-url", "https://verity.example",
                               fetch=lambda url: (200, _served(old)))
    assert code == check.PROBLEM
    assert result["status"] == "VALID" and result["published"]["status"] == "EXPIRED"


@pytest.mark.parametrize("status", ["EXPIRED", "EXPIRING_SOON", "INVALID", "NOT_YET_VALID",
                                    "UNKNOWN", "VALID"])
def test_exit_code_matrix_by_policy(status: str) -> None:
    signed_only_by_time = check.Report(status=status, signature_valid=True,
                                       reasons=["REGISTRY_EXPIRED"] if status == "EXPIRED" else [])
    fail = check.exit_code(signed_only_by_time, "fail")
    warn = check.exit_code(signed_only_by_time, "warn")
    expected_fail = {"VALID": check.OK, "EXPIRING_SOON": check.EXPIRING_SOON}.get(status,
                                                                                check.PROBLEM)
    expected_warn = check.OK if status in ("VALID", "EXPIRED", "EXPIRING_SOON") else check.PROBLEM
    assert (fail, warn) == (expected_fail, expected_warn)


def test_warn_never_applies_when_the_published_registry_was_checked() -> None:
    report = check.Report(status="EXPIRED", signature_valid=True, reasons=["REGISTRY_EXPIRED"],
                          published={"http_status": 503, "reason_codes": ["REGISTRY_EXPIRED"]})
    assert check.exit_code(report, "warn") == check.PROBLEM


@pytest.mark.parametrize("report", [
    check.Report(status="EXPIRED", signature_valid=None, reasons=["REGISTRY_EXPIRED"]),
    check.Report(status="EXPIRED", signature_valid=False, reasons=["REGISTRY_EXPIRED"]),
    check.Report(status="EXPIRED", signature_valid=True,
                 reasons=["REGISTRY_EXPIRED", "ROLLBACK_DETECTED"]),
    check.Report(status="EXPIRED", signature_valid=True, reasons=["SEQUENCE_NOT_INCREASING"]),
])
def test_warn_requires_a_verified_signature_and_expiry_as_the_only_reason(
        report: Any) -> None:
    assert check.exit_code(report, "warn") == check.PROBLEM

