"""scripts/generate-advisory-vectors.py: só aceita as sementes da RFC 8032 §7.1 (D3).

Nenhum teste aqui usa semente da RFC: o caminho de geração é conferido pelos próprios vetores
(`test_advisory_vectors.py`) e pela verificação com OpenSSL registrada no `SOURCES.md`.
"""
import importlib.util
import io
import json
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "generate-advisory-vectors.py"
RFC_VECTORS = (REPO / "packages" / "trust-core" / "test-vectors" / "ed25519"
               / "rfc8032-section-7.1.json")
# Entradas recusadas, montadas em tempo de execução; não são chaves de ninguém.
REFUSED_SEED = "1" * 64
ZERO_SEED = "0" * 64


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("generate_advisory_vectors", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["generate_advisory_vectors"] = module
    spec.loader.exec_module(module)
    return module


gen = load()


class Pipe(io.StringIO):
    def isatty(self) -> bool:
        return False


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def seeds_input(**values: str) -> Pipe:
    data = dict.fromkeys(gen.ALLOWED_PUBLIC_KEYS, ZERO_SEED)
    data.update({k.replace("_", " "): v for k, v in values.items()})
    return Pipe(json.dumps(data))


def refusal(stream: io.StringIO) -> str:
    with pytest.raises(gen.GeneratorError) as raised:
        gen.read_seeds(stream)
    return str(raised.value)


def test_allowlist_is_exactly_the_rfc8032_public_keys() -> None:
    rfc = json.loads(RFC_VECTORS.read_text(encoding="utf-8"))
    published = {t["name"]: t["public_key_hex"] for t in rfc["tests"]}
    assert published == gen.ALLOWED_PUBLIC_KEYS


def test_script_contains_no_seed() -> None:
    # Todo valor de 64 hex no gerador é uma das quatro chaves públicas da RFC.
    tokens = set(re.findall(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])",
                            SCRIPT.read_text(encoding="utf-8")))
    assert tokens == set(gen.ALLOWED_PUBLIC_KEYS.values())


def test_terminal_input_is_refused() -> None:
    assert "pipe" in refusal(Terminal(json.dumps(dict.fromkeys(gen.ALLOWED_PUBLIC_KEYS,
                                                                ZERO_SEED))))


@pytest.mark.parametrize("payload", [
    "", "não é json", "[]", json.dumps({"TEST 1": ZERO_SEED}),
    json.dumps(dict.fromkeys([*gen.ALLOWED_PUBLIC_KEYS, "TEST 1024"], ZERO_SEED)),
])
def test_wrong_set_of_names_is_refused(payload: str) -> None:
    message = refusal(Pipe(payload))
    assert ZERO_SEED not in message


@pytest.mark.parametrize("value", [ZERO_SEED, REFUSED_SEED, "AB" * 32, "ab" * 31, "zz" * 32,
                                   " " + "ab" * 32])
def test_any_seed_other_than_the_rfc_one_is_refused_without_echo(value: str) -> None:
    message = refusal(seeds_input(TEST_1=value))
    assert message == "semente não permitida para TEST 1"
    assert value.strip() not in message


def test_non_string_seed_is_refused() -> None:
    data = dict.fromkeys(gen.ALLOWED_PUBLIC_KEYS, ZERO_SEED)
    data["TEST 1"] = 1  # type: ignore[assignment]
    assert refusal(Pipe(json.dumps(data))) == "semente não permitida para TEST 1"


def test_oversized_input_is_refused() -> None:
    assert "grande" in refusal(Pipe("x" * (gen.MAX_INPUT_BYTES + 1)))


def test_main_refuses_and_writes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    before = sorted(p.name for p in gen.OUTPUT_DIR.glob("*")) if gen.OUTPUT_DIR.exists() else []
    code = gen.main(["--output", str(gen.OUTPUT_DIR)], stdin=seeds_input(TEST_2=REFUSED_SEED))
    captured = capsys.readouterr()
    assert code == gen.EXIT_REFUSED
    assert captured.out == ""
    assert REFUSED_SEED not in captured.err and ZERO_SEED not in captured.err
    after = sorted(p.name for p in gen.OUTPUT_DIR.glob("*")) if gen.OUTPUT_DIR.exists() else []
    assert after == before


def test_output_outside_the_vector_directory_is_refused(tmp_path: Path) -> None:
    with pytest.raises(gen.GeneratorError):
        gen.resolve_output(str(tmp_path))
    with pytest.raises(gen.GeneratorError):
        gen.resolve_output(str(gen.OUTPUT_DIR / ".."))
    assert gen.resolve_output(str(gen.OUTPUT_DIR)) == gen.OUTPUT_DIR


def test_main_checks_the_output_before_reading_seeds(capsys: pytest.CaptureFixture[str],
                                                     tmp_path: Path) -> None:
    stream = Terminal("")
    assert gen.main(["--output", str(tmp_path)], stdin=stream) == gen.EXIT_REFUSED
    assert "saída" in capsys.readouterr().err


def test_published_vector_is_never_overwritten(tmp_path: Path) -> None:
    (tmp_path / "a.json").write_bytes(b"publicado\n")
    (tmp_path / "b.json").write_bytes(b"igual\n")
    with pytest.raises(gen.GeneratorError, match="vetor publicado não muda"):
        gen.plan_writes(tmp_path, {"a.json": b"outro\n", "b.json": b"igual\n"})
    assert gen.plan_writes(tmp_path, {"b.json": b"igual\n", "c.json": b"novo\n"}) == ["c.json"]


def test_symlink_target_is_refused(tmp_path: Path) -> None:
    (tmp_path / "real.json").write_bytes(b"x")
    (tmp_path / "link.json").symlink_to(tmp_path / "real.json")
    with pytest.raises(gen.GeneratorError, match="link"):
        gen.plan_writes(tmp_path, {"link.json": b"x"})


def test_generator_reads_no_environment_and_opens_no_network() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    assert "os.environ" not in source and "getenv" not in source
    for forbidden in ("socket", "urllib", "http", "requests", "logging"):
        assert not re.search(rf"^\s*(import|from) {forbidden}\b", source, re.MULTILINE)
