"""Guarda de alvo do laboratório (FR-LAB-02, FR-LAB-04).
Nenhuma requisição é feita aqui: só se confere que a guarda recusa qualquer alvo diferente do
serviço isolado `juice-shop`, antes de qualquer conexão.
"""
import pytest

from conftest import ALLOWED_HOSTS, _require_lab_target


def test_only_the_isolated_service_is_an_allowed_target() -> None:
    assert {"juice-shop"} == ALLOWED_HOSTS
    assert _require_lab_target("http://juice-shop:3000") == "http://juice-shop:3000"


@pytest.mark.parametrize("url", [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "https://verity-vxp8.onrender.com",  # a própria aplicação publicada também é recusada
    "https://example.com",
    "http://juice-shop.attacker.example:3000",
    "http://10.0.0.5:3000",
    "",
])
def test_any_other_target_is_refused_before_connecting(url: str) -> None:
    with pytest.raises(RuntimeError, match="alvo recusado"):
        _require_lab_target(url)
