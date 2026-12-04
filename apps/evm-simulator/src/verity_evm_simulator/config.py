"""Configuração por variáveis de ambiente.

O endereço do Anvil não é configurável: é sempre o loopback (ADR-0005, ADR-0024). Nenhuma
variável permite apontar para outro RPC.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlsplit

ANVIL_HOST = "127.0.0.1"
ANVIL_PORT = 8545
ANVIL_RPC_URL = f"http://{ANVIL_HOST}:{ANVIL_PORT}"
CHAIN_ID = 31337


class ConfigError(ValueError):
    pass


def _origin(value: str) -> str:
    parts = urlsplit(value)
    local = parts.hostname in {"localhost", "127.0.0.1"}
    if parts.scheme not in {"https", "http"} or (parts.scheme == "http" and not local):
        raise ConfigError("origem permitida precisa ser https (http só para localhost)")
    if not parts.hostname or parts.path not in {"", "/"} or parts.query or parts.fragment:
        raise ConfigError("origem permitida deve ser só esquema, host e porta")
    if parts.username or parts.password or "*" in value:
        raise ConfigError("origem permitida não aceita credencial nem curinga")
    return f"{parts.scheme}://{parts.netloc}".lower()


def _int(env: dict[str, str], name: str, default: int, low: int, high: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    if not raw.isdigit() or not low <= int(raw) <= high:
        raise ConfigError(f"{name} deve ser inteiro entre {low} e {high}")
    return int(raw)


@dataclass(frozen=True)
class Settings:
    port: int = 7860
    allowed_origins: tuple[str, ...] = ()
    anvil_bin: str = "anvil"
    contract_bin_path: str = "/app/contracts/DemoToken.bin"
    simulations_per_minute: int = 10
    reads_per_minute: int = 60
    max_waiting: int = 4
    simulation_timeout_s: int = 10
    trusted_proxy_hops: int = 0

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        source = dict(os.environ) if env is None else env
        raw_origins = source.get("SIMULATOR_ALLOWED_ORIGINS", "")
        origins = tuple(_origin(item.strip()) for item in raw_origins.split(",") if item.strip())
        return cls(
            port=_int(source, "PORT", 7860, 1, 65535),
            allowed_origins=origins,
            anvil_bin=source.get("SIMULATOR_ANVIL_BIN", "anvil").strip() or "anvil",
            contract_bin_path=source.get("SIMULATOR_CONTRACT_BIN",
                                         "/app/contracts/DemoToken.bin").strip(),
            simulations_per_minute=_int(source, "SIMULATOR_SIMULATIONS_PER_MINUTE", 10, 1, 120),
            reads_per_minute=_int(source, "SIMULATOR_READS_PER_MINUTE", 60, 1, 600),
            max_waiting=_int(source, "SIMULATOR_MAX_WAITING", 4, 0, 32),
            simulation_timeout_s=_int(source, "SIMULATOR_TIMEOUT_SECONDS", 10, 2, 30),
            trusted_proxy_hops=_int(source, "SIMULATOR_TRUSTED_PROXY_HOPS", 0, 0, 5),
        )
