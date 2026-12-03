"""lab/report.py: relatório do laboratório e validação de caminhos (S2083)."""
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests.support import BACKEND_DIR

SCRIPT = BACKEND_DIR.parents[1] / "lab" / "report.py"
JUNIT = ('<testsuite><testcase classname="tests.test_lab_guard" name="test_ok" time="0.1"/>'
         '</testsuite>')


def _module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("lab_report", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["lab_report"] = module
    spec.loader.exec_module(module)
    return module


report = _module()


@pytest.fixture
def area(tmp_path: Path) -> tuple[Path, Path, tuple[str, ...]]:
    allowed, outside = tmp_path / "permitido", tmp_path / "fora"
    (allowed / "evidence").mkdir(parents=True)
    outside.mkdir()
    (allowed / "evidence" / "lab.xml").write_text(JUNIT, encoding="utf-8")
    (outside / "lab.xml").write_text(JUNIT, encoding="utf-8")
    return allowed, outside, (str(allowed),)


def run(area: tuple[Path, Path, tuple[str, ...]], evidence: str, output: str) -> int:
    code: int = report.main(["report.py", evidence, output], roots=area[2])
    return code


def test_valid_paths_produce_the_report(area: tuple[Path, Path, tuple[str, ...]]) -> None:
    allowed = area[0]
    assert run(area, str(allowed / "evidence"), str(allowed / "r.md")) == 0
    assert "D10-SEC-00" in (allowed / "r.md").read_text(encoding="utf-8")


def test_relative_paths_inside_are_accepted(area: tuple[Path, Path, tuple[str, ...]],
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(area[0])
    assert run(area, "evidence", "r.md") == 0


@pytest.mark.parametrize("evidence", ["../fora", "/etc", "evidence/../../fora"])
def test_evidence_outside_the_allowed_directory_is_refused(
        area: tuple[Path, Path, tuple[str, ...]], evidence: str,
        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(area[0])
    assert run(area, evidence, "r.md") == 2
    assert "caminho recusado" in capsys.readouterr().err
    assert not (area[0] / "r.md").exists()


@pytest.mark.parametrize("absolute", [False, True])
def test_output_outside_the_allowed_directory_is_refused(
        area: tuple[Path, Path, tuple[str, ...]], absolute: bool,
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(area[0])
    output = str(area[1] / "r.md") if absolute else "../fora/r.md"
    assert run(area, "evidence", output) == 2
    assert not (area[1] / "r.md").exists()


def test_a_symlinked_evidence_directory_pointing_outside_is_refused(
        area: tuple[Path, Path, tuple[str, ...]]) -> None:
    allowed, outside, _ = area
    (allowed / "link").symlink_to(outside, target_is_directory=True)
    assert run(area, str(allowed / "link"), str(allowed / "r.md")) == 2


def test_a_symlinked_xml_pointing_outside_refuses_the_whole_report(
        area: tuple[Path, Path, tuple[str, ...]]) -> None:
    allowed, outside, _ = area
    (allowed / "evidence" / "extra.xml").symlink_to(outside / "lab.xml")
    assert run(area, str(allowed / "evidence"), str(allowed / "r.md")) == 2
    assert not (allowed / "r.md").exists()


def test_output_through_a_symlink_is_refused_and_the_target_is_untouched(
        area: tuple[Path, Path, tuple[str, ...]]) -> None:
    allowed, outside, _ = area
    victim = outside / "alvo.txt"
    victim.write_text("original", encoding="utf-8")
    (allowed / "r.md").symlink_to(victim)
    assert run(area, str(allowed / "evidence"), str(allowed / "r.md")) == 2
    assert victim.read_text(encoding="utf-8") == "original"


def test_a_null_byte_or_an_empty_path_is_refused(area: tuple[Path, Path, tuple[str, ...]]) -> None:
    assert run(area, "evid\x00ence", "r.md") == 2
    assert run(area, "", "r.md") == 2


def test_a_failed_case_makes_the_report_fail(area: tuple[Path, Path, tuple[str, ...]]) -> None:
    allowed = area[0]
    (allowed / "evidence" / "bad.xml").write_text(
        '<testsuite><testcase classname="c" name="n"><failure/></testcase></testsuite>',
        encoding="utf-8")
    assert run(area, str(allowed / "evidence"), str(allowed / "r.md")) == 1


def test_default_roots_are_the_repository_and_runner_temp(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    assert report.allowed_roots() == (str(report.REPO.resolve()), str(tmp_path.resolve()))
