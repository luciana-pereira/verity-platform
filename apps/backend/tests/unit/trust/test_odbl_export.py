"""Manifesto, determinismo e cache do pacote ODbL (sem banco nem rede)."""
import hashlib
import io
import json
import tomllib
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from tests.support import BACKEND_DIR
from verity import __version__
from verity.main import generator_info
from verity.shared.config import Settings
from verity.trust.application.odbl_export import (
    EXPORT_FIELDS,
    GENERATOR_SOURCES,
    ZIP_TIMESTAMP,
    ExportDerivedDatabase,
    InconsistentSnapshotError,
    build_package,
)
from verity.trust.application.regulatory_model import DatasetSnapshot, GeneratorInfo
from verity.trust.domain.regulatory import DATASET_DOCUMENTATION, DATASET_PROVENANCE
from verity.trust.infrastructure.regulatory.generator_identity import code_fingerprint

GEN = GeneratorInfo("verity-backend", "0.1.0", "unknown", "unavailable")
DATASETS = (
    DatasetSnapshot("cvm-intermed", "a" * 64, "2026-12-05T08:00:39Z", "2026-12-04",
                    "2026-12-05T09:00:00Z", 1, "run-1"),
    DatasetSnapshot("cvm-cia-aberta", "b" * 64, None, None, "2026-12-05T09:05:00Z", 0, "run-2"),
)


def record(key: str, absent: str | None = None) -> dict[str, str | None]:
    base: dict[str, str | None] = {f: None for f in EXPORT_FIELDS}
    return {**base, "dataset": "cvm-intermed", "source_record_key": key, "cnpj_root": "11222333",
            "legal_name": "EMPRESA SINTETICA S.A.", "content_hash": "c" * 64,
            "absent_since": absent}


RECORDS = (record("k1"), record("k2", "2026-12-05T10:00:00Z"))


def test_manifest_records_generator_versions_sources_and_hash() -> None:
    package = build_package(DATASETS, RECORDS, GEN)
    m = package.manifest
    assert m["generator"] == {"project": "verity-backend", "project_version": "0.1.0",
                              "commit": "unknown", "commit_source": "unavailable",
                              "code_sha256": "unknown", "code_files": 0,
                              "tree_state": "not_verified"}
    assert m["version"]["generated_at"] == "2026-12-05T09:05:00Z"  # última publicação
    assert m["records"]["count"] == 2
    assert m["records"]["sha256"] == hashlib.sha256(package.records).hexdigest()
    by_dataset = {s["dataset"]: s for s in m["sources"]}
    assert set(by_dataset) == set(DATASET_PROVENANCE)
    assert by_dataset["cvm-intermed"]["file_sha256"] == "a" * 64
    assert (by_dataset["cvm-intermed"]["records_in_package"],
            by_dataset["cvm-intermed"]["current_records_in_package"]) == (2, 1)
    assert by_dataset["bcb-processos-autorizacao"]["published_at"] is None
    for dataset, doc in DATASET_DOCUMENTATION.items():
        assert by_dataset[dataset]["documentation"] == doc
        assert doc["url"].startswith("https://")
    assert m["derived_database"]["package_url"].endswith("/package.zip")
    assert m["transformations"] and m["method"]["code"]


def test_same_logical_version_gives_identical_bytes() -> None:
    first = build_package(DATASETS, RECORDS, GEN)
    second = build_package(tuple(reversed(DATASETS)), RECORDS, GEN)  # ordem de leitura diferente
    assert first.manifest["version"]["id"] == second.manifest["version"]["id"]
    assert first.zip_bytes == second.zip_bytes and first.zip_sha256 == second.zip_sha256


@pytest.mark.parametrize("change", [
    lambda d, r, g: (d, (*r, record("k3")), g),
    lambda d, r, g: ((replace(d[0], file_sha256="d" * 64), d[1]), r, g),
    lambda d, r, g: (d, r, replace(g, commit="0123abc", commit_source="VERITY_GIT_COMMIT")),
])
def test_any_change_in_content_or_generator_changes_the_version(change: object) -> None:
    base = build_package(DATASETS, RECORDS, GEN)
    changed = build_package(*change(DATASETS, RECORDS, GEN))  # type: ignore[operator]
    assert changed.manifest["version"]["id"] != base.manifest["version"]["id"]
    assert changed.zip_sha256 != base.zip_sha256


def test_zip_entries_have_fixed_metadata_and_canonical_json() -> None:
    package = build_package(DATASETS, RECORDS, GEN)
    with zipfile.ZipFile(io.BytesIO(package.zip_bytes)) as archive:
        infos = archive.infolist()
        assert [i.filename for i in infos] == ["manifest.json", "records.jsonl", "NOTICE.txt"]
        assert {i.date_time for i in infos} == {ZIP_TIMESTAMP}
        assert {i.create_system for i in infos} == {3}
        raw = archive.read("manifest.json")
    assert raw == (json.dumps(json.loads(raw), ensure_ascii=False, sort_keys=True, indent=2)
                   + "\n").encode()
    assert "served_at" not in json.loads(raw) and "checked_at" not in json.loads(raw)


class FakeSource:
    def __init__(self) -> None:
        self.datasets: tuple[DatasetSnapshot, ...] = DATASETS
        self.records: tuple[dict[str, str | None], ...] = RECORDS
        self.full_reads = 0

    def datasets_snapshot(self) -> tuple[DatasetSnapshot, ...]:
        return self.datasets

    def snapshot(self) -> tuple[tuple[DatasetSnapshot, ...], tuple[dict[str, str | None], ...]]:
        self.full_reads += 1
        return self.datasets, self.records


def test_package_is_cached_per_version_and_rebuilt_after_a_publication() -> None:
    source = FakeSource()
    export = ExportDerivedDatabase(source, GEN)
    first = export.execute()
    assert export.execute() is first and source.full_reads == 1
    source.datasets = (replace(DATASETS[0], published_at="2026-12-06T09:00:00Z",
                               record_count=2, run_id="run-3"), DATASETS[1])
    source.records = (*RECORDS, record("k3"))
    third = export.execute()
    assert source.full_reads == 2 and third.zip_sha256 != first.zip_sha256


@pytest.mark.parametrize(("verity", "render", "commit", "origin"), [
    (None, None, "unknown", "unavailable"),
    ("0123ABCdef", None, "0123abcdef", "VERITY_GIT_COMMIT"),
    (None, "a" * 40, "a" * 40, "RENDER_GIT_COMMIT"),
    ("0123abc", "b" * 40, "0123abc", "VERITY_GIT_COMMIT"),
    ("nao-e-hash", None, "unknown", "unavailable"),
    ("abc", None, "unknown", "unavailable"),
])
def test_generator_info_never_invents_a_commit(verity: str | None, render: str | None,
                                               commit: str, origin: str) -> None:
    info = generator_info(Settings(app_env="test", verity_git_commit=verity,
                                   render_git_commit=render))
    assert (info.commit, info.commit_source, info.project_version) == (commit, origin,
                                                                       __version__)


def test_project_version_matches_pyproject() -> None:
    pyproject = tomllib.loads((BACKEND_DIR / "pyproject.toml").read_text("utf-8"))
    assert __version__ == pyproject["project"]["version"]


# ---------------------------------------------------------------- identidade do gerador

def test_generator_identity_covers_the_running_tree() -> None:
    info = generator_info(Settings(app_env="test"))
    assert info.commit == "unknown" and info.tree_state == "not_verified"
    assert info.code_files == len(GENERATOR_SOURCES) and len(info.code_sha256) == 64
    assert info.code_sha256 == code_fingerprint(BACKEND_DIR, GENERATOR_SOURCES)[0]


def _copy_backend(tmp_path: Path) -> Path:
    root = tmp_path / "backend"
    for relative in GENERATOR_SOURCES:
        target = root / relative.removeprefix("apps/backend/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((BACKEND_DIR / relative.removeprefix("apps/backend/")).read_bytes())
    return root


def test_two_different_trees_without_commit_get_different_versions(tmp_path: Path) -> None:
    copy = _copy_backend(tmp_path)
    same = generator_info(Settings(app_env="test"), copy)
    assert same.code_sha256 == generator_info(Settings(app_env="test")).code_sha256
    store = copy / "src/verity/trust/infrastructure/regulatory/store.py"
    store.write_bytes(store.read_bytes() + b"\n# alteracao local\n")
    changed = generator_info(Settings(app_env="test"), copy)
    assert (changed.commit, same.commit) == ("unknown", "unknown")
    assert changed.code_sha256 != same.code_sha256
    first = build_package(DATASETS, RECORDS, same)
    second = build_package(DATASETS, RECORDS, changed)
    assert first.manifest["version"]["id"] != second.manifest["version"]["id"]


def test_fingerprint_ignores_line_endings_and_marks_missing_files(tmp_path: Path) -> None:
    copy = _copy_backend(tmp_path)
    reference = code_fingerprint(copy, GENERATOR_SOURCES)[0]
    target = copy / "src/verity/trust/domain/cnpj.py"
    target.write_bytes(target.read_bytes().replace(b"\n", b"\r\n"))
    assert code_fingerprint(copy, GENERATOR_SOURCES)[0] == reference
    target.unlink()
    sha, read, missing = code_fingerprint(copy, GENERATOR_SOURCES)
    assert (sha, read, missing) == ("unknown", len(GENERATOR_SOURCES) - 1,
                                    ("apps/backend/src/verity/trust/domain/cnpj.py",))


def test_run_id_only_invalidates_the_cache_and_never_changes_the_version() -> None:
    other_run = tuple(replace(d, run_id="outra-execucao") for d in DATASETS)
    first = build_package(DATASETS, RECORDS, GEN)
    assert build_package(other_run, RECORDS, GEN).zip_sha256 == first.zip_sha256
    assert "run_id" not in json.dumps(first.manifest)


# ---------------------------------------------------------------- invalidação do cache

class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.mark.parametrize("change", ["altered", "added", "removed", "metadata", "republished"])
def test_every_publication_invalidates_the_cache(change: str) -> None:
    source, clock = FakeSource(), Clock()
    export = ExportDerivedDatabase(source, GEN, monotonic=clock)
    first = export.execute()
    intermed = source.datasets[0]
    if change == "altered":
        source.records = ({**RECORDS[0], "regulatory_status_raw": "CANCELADO",
                           "content_hash": "e" * 64}, RECORDS[1])
        source.datasets = (replace(intermed, run_id="run-a"), source.datasets[1])
    elif change == "added":
        source.records = (*RECORDS, record("k3"))
        source.datasets = (replace(intermed, record_count=2, run_id="run-b"), source.datasets[1])
    elif change == "removed":
        source.records = ({**RECORDS[0], "absent_since": "2026-12-06T00:00:00Z"}, RECORDS[1])
        source.datasets = (replace(intermed, record_count=0, run_id="run-c"), source.datasets[1])
    elif change == "metadata":
        source.datasets = (replace(intermed, file_sha256="f" * 64, run_id="run-d"),
                           source.datasets[1])
    else:  # mesma base republicada: o cache é refeito, os bytes continuam iguais
        source.datasets = (replace(intermed, run_id="run-e"), source.datasets[1])
    second = export.execute()
    assert source.full_reads == 2
    if change == "republished":
        assert second.zip_sha256 == first.zip_sha256
    else:
        assert second.zip_sha256 != first.zip_sha256


def test_a_change_of_generator_gives_another_package() -> None:
    source = FakeSource()
    old = ExportDerivedDatabase(source, GEN).execute()
    new = ExportDerivedDatabase(source, replace(GEN, code_sha256="9" * 64)).execute()
    assert new.zip_sha256 != old.zip_sha256
    assert new.manifest["generator"]["code_sha256"] == "9" * 64


def test_changes_outside_the_etl_are_picked_up_after_the_cache_age() -> None:
    source, clock = FakeSource(), Clock()
    export = ExportDerivedDatabase(source, GEN, monotonic=clock, max_age_s=300)
    first = export.execute()
    source.records = ({**RECORDS[0], "legal_name": "ALTERADA POR FORA"}, RECORDS[1])
    clock.now = 299
    assert export.execute() is first  # sem publicação: servido do cache até expirar
    clock.now = 301
    assert export.execute().zip_sha256 != first.zip_sha256


def test_concurrent_requests_get_one_consistent_package() -> None:
    import threading
    import time

    class Slow(FakeSource):
        def snapshot(self) -> tuple[tuple[DatasetSnapshot, ...],
                                    tuple[dict[str, str | None], ...]]:
            time.sleep(0.05)
            return super().snapshot()

    source = Slow()
    export = ExportDerivedDatabase(source, GEN)
    results: list[str] = []
    threads = [threading.Thread(target=lambda: results.append(export.execute().zip_sha256))
               for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(results) == 8 and len(set(results)) == 1 and source.full_reads == 1


def test_an_inconsistent_read_is_retried_and_then_refused() -> None:
    class Racing(FakeSource):
        def snapshot(self) -> tuple[tuple[DatasetSnapshot, ...],
                                    tuple[dict[str, str | None], ...]]:
            self.full_reads += 1
            if self.full_reads == 1:  # metadados novos com registros antigos
                return (replace(DATASETS[0], record_count=5), DATASETS[1]), RECORDS
            return self.datasets, self.records

    racing = Racing()
    assert ExportDerivedDatabase(racing, GEN).execute().manifest["records"]["count"] == 2
    assert racing.full_reads == 2

    class Broken(FakeSource):
        def snapshot(self) -> tuple[tuple[DatasetSnapshot, ...],
                                    tuple[dict[str, str | None], ...]]:
            self.full_reads += 1
            return (replace(DATASETS[0], record_count=5), DATASETS[1]), RECORDS

    broken = Broken()
    with pytest.raises(InconsistentSnapshotError):
        ExportDerivedDatabase(broken, GEN).execute()
    assert broken.full_reads == 3
