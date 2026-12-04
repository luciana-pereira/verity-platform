from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from verity_evm_simulator.app import create_app
from verity_evm_simulator.config import Settings

ANVIL = os.environ.get("SIMULATOR_ANVIL_BIN", "anvil")
CONTRACT = os.environ.get("SIMULATOR_CONTRACT_BIN", "/app/contracts/DemoToken.bin")
HAS_ANVIL = shutil.which(ANVIL) is not None and Path(CONTRACT).is_file()

needs_anvil = pytest.mark.skipif(not HAS_ANVIL, reason="anvil ou bytecode compilado ausente")

ORIGIN = "https://verity-platform-two.vercel.app"


def make_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {"anvil_bin": ANVIL, "contract_bin_path": CONTRACT,
                               "allowed_origins": (ORIGIN,), "simulations_per_minute": 100,
                               "reads_per_minute": 200}
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    """Um Anvil real por módulo de teste (a inicialização leva poucos segundos)."""
    if not HAS_ANVIL:
        pytest.skip("anvil ou bytecode compilado ausente")
    with TestClient(create_app(make_settings())) as test_client:
        yield test_client
