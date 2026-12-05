"""scripts/update-public-suffix-list.py: validação e fixação da cópia da PSL (D-06). Sem rede."""
import importlib.util
import shutil
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests.support import BACKEND_DIR
from verity.trust.domain.registrable import PSL_PATH

SCRIPT = BACKEND_DIR.parents[1] / "scripts" / "update-public-suffix-list.py"
MODULE = BACKEND_DIR / "src" / "verity" / "trust" / "domain" / "registrable.py"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("update_psl", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["update_psl"] = module
    spec.loader.exec_module(module)
    return module


psl = load()


@pytest.fixture
def copies(tmp_path: Path) -> tuple[Path, Path]:
    dest, module = tmp_path / "psl.dat", tmp_path / "registrable.py"
    shutil.copyfile(PSL_PATH, dest)
    shutil.copyfile(MODULE, module)
    return dest, module


def test_check_accepts_the_versioned_copy(copies: tuple[Path, Path]) -> None:
    dest, module = copies
    assert psl.main(["--check", "--dest", str(dest), "--module", str(module)]) == 0


def test_check_detects_a_copy_that_differs_from_the_pin(copies: tuple[Path, Path]) -> None:
    dest, module = copies
    dest.write_bytes(dest.read_bytes() + b"\nexemplo-extra.com\n")
    assert psl.main(["--check", "--dest", str(dest), "--module", str(module)]) == 1


def test_install_from_file_replaces_the_copy_and_the_pin(copies: tuple[Path, Path],
                                                         tmp_path: Path) -> None:
    dest, module = copies
    new = tmp_path / "nova.dat"
    new.write_bytes(PSL_PATH.read_bytes().replace(
        b"// VERSION: 2026-12-04_14-00-15_UTC", b"// VERSION: 2027-01-01_00-00-00_UTC"))
    assert psl.main(["--from-file", str(new), "--dest", str(dest), "--module", str(module)]) == 0
    assert dest.read_bytes() == new.read_bytes()
    pins = psl.pinned(module)
    assert pins["PSL_VERSION"] == "2027-01-01_00-00-00_UTC"
    assert psl.main(["--check", "--dest", str(dest), "--module", str(module)]) == 0


@pytest.mark.parametrize(("change", "reason"), [
    (lambda b: b.replace(b"Mozilla Public", b"Outra licenca"), "PSL_LICENSE_NOTICE_MISSING"),
    (lambda b: b.replace(b"// COMMIT:", b"// X:"), "PSL_VERSION_MISSING"),
    (lambda b: b.replace(b"===BEGIN PRIVATE DOMAINS===", b"==="), "PSL_SECTION_MISSING"),
    (lambda b: b.split(b"// ===BEGIN ICANN")[0] + b"// ===BEGIN ICANN DOMAINS===\ncom\n"
     b"// ===END ICANN DOMAINS===\n// ===BEGIN PRIVATE DOMAINS===\n"
     b"// ===END PRIVATE DOMAINS===\n", "PSL_TOO_FEW_RULES"),
])
def test_invalid_lists_never_replace_the_copy(copies: tuple[Path, Path], tmp_path: Path,
                                              change: object, reason: str,
                                              capsys: pytest.CaptureFixture[str]) -> None:
    dest, module = copies
    before, pins = dest.read_bytes(), psl.pinned(module)
    bad = tmp_path / "ruim.dat"
    bad.write_bytes(change(PSL_PATH.read_bytes()))  # type: ignore[operator]
    assert psl.main(["--from-file", str(bad), "--dest", str(dest), "--module", str(module)]) == 1
    assert reason in capsys.readouterr().err
    assert dest.read_bytes() == before and psl.pinned(module) == pins


def test_only_the_official_source_is_used() -> None:
    assert psl.SOURCE_URL == "https://publicsuffix.org/list/public_suffix_list.dat"
