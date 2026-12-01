"""Fixtures do laboratório isolado (D-10).

Estes testes só rodam dentro do container `lab-tests`, na rede Docker `lab_net` (`internal:
true`, sem rota de saída para a internet). `VERITY_LAB_TARGET_URL` é fixado no `compose.yaml`
como `http://juice-shop:3000`: o nome do serviço na rede isolada, nunca um endereço do host, de
produção ou de terceiros.
"""

import os
import time
from collections.abc import Iterator
from urllib.parse import urlparse

import httpx
import pytest

ALLOWED_HOSTS = {"juice-shop"}  # único alvo autorizado: o Juice Shop isolado desta rede


def _require_lab_target(url: str) -> str:
    """Recusa qualquer alvo que não seja o serviço isolado (FR-LAB-02, FR-LAB-04)."""
    host = urlparse(url).hostname
    if host not in ALLOWED_HOSTS:
        raise RuntimeError(
            f"alvo recusado: {host!r} não está em ALLOWED_HOSTS {sorted(ALLOWED_HOSTS)}. "
            "O laboratório só testa o Juice Shop isolado em lab_net; nunca a Glina, a "
            "plataforma do hackathon, produção ou qualquer outro terceiro (FR-LAB-04)."
        )
    return url


@pytest.fixture(scope="session")
def target_url() -> str:
    url = os.environ.get("VERITY_LAB_TARGET_URL")
    if not url:
        raise RuntimeError("VERITY_LAB_TARGET_URL não definido; use o compose.yaml do laboratório")
    return _require_lab_target(url)


@pytest.fixture(scope="session", autouse=True)
def wait_for_target(target_url: str) -> Iterator[None]:
    """Espera o Juice Shop responder antes da suíte (a imagem é distroless, sem healthcheck)."""
    deadline = time.monotonic() + 60
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            response = httpx.get(f"{target_url}/rest/admin/application-version", timeout=2)
            if response.status_code == 200:
                yield
                return
        except httpx.HTTPError as error:
            last_error = error
        time.sleep(1)
    raise RuntimeError(f"Juice Shop não respondeu em {target_url}: {last_error}")


@pytest.fixture
def client(target_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=target_url, timeout=5) as client:
        yield client
