"""Configuração por variáveis de ambiente.

O endereço do Anvil não é configurável: é sempre o loopback (ADR-0005, ADR-0024). Nenhuma
variável permite apontar para outro RPC.

HTTP sem TLS só existe entre a API e o Anvil, dentro do mesmo processo/container, pelo loopback:
o tráfego não sai da interface `lo`, o Anvil não oferece TLS e nunca é publicado. Qualquer outro
destino é recusado por `require_loopback_rpc_url`, inclusive HTTPS remoto: o simulador não fala
com nenhum nó fora do loopback (regra 40-evm).

Endereço de escuta da API (`SIMULATOR_BIND_HOST`): loopback por padrão. Aceitar conexões de fora
do loopback só é possível dentro do container, que precisa escutar no endereço não especificado
para receber o tráfego da porta publicada; isso exige também `SIMULATOR_IN_CONTAINER=true`, que só
a imagem define. Quem decide a exposição é a publicação da porta, nunca o código.
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from .http import IPNetwork, parse_networks

ANVIL_HOST = "127.0.0.1"
ANVIL_PORT = 8545
# Literal de propósito: destino fixo no loopback (ver docstring). Conferido por teste contra
# ANVIL_HOST e ANVIL_PORT e validado por `require_loopback_rpc_url` no cliente.
ANVIL_RPC_URL = "http://127.0.0.1:8545"
LOOPBACK_BIND_HOST = "127.0.0.1"
CHAIN_ID = 31337


class ConfigError(ValueError):
    pass


def _is_loopback_host(host: str | None) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def require_loopback_rpc_url(url: str) -> str:
    """Só o nó local: `http` no loopback, sem credencial, caminho, consulta ou fragmento."""
    parts = urlsplit(url)
    if parts.scheme != "http" or not _is_loopback_host(parts.hostname):
        raise ConfigError("o RPC do simulador só pode ser o Anvil no loopback")
    if parts.username or parts.password or parts.path not in {"", "/"} or parts.query \
            or parts.fragment:
        raise ConfigError("o RPC do simulador não aceita credencial, caminho nem consulta")
    return url


def _bind_host(env: dict[str, str]) -> str:
    raw = env.get("SIMULATOR_BIND_HOST", "").strip()
    if not raw:
        return LOOPBACK_BIND_HOST
    try:
        address = ipaddress.ip_address(raw)
    except ValueError as error:
        raise ConfigError("SIMULATOR_BIND_HOST deve ser um endereço IP literal") from error
    if address.is_loopback:
        return str(address)
    in_container = env.get("SIMULATOR_IN_CONTAINER", "").strip().lower() == "true"
    if address.is_unspecified and in_container:
        return str(address)
    raise ConfigError("SIMULATOR_BIND_HOST aceita loopback; o endereço não especificado só "
                      "dentro do container (SIMULATOR_IN_CONTAINER=true)")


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
    bind_host: str = LOOPBACK_BIND_HOST
    allowed_origins: tuple[str, ...] = ()
    anvil_bin: str = "anvil"
    contract_bin_path: str = "/app/contracts/DemoToken.bin"
    # Fixture divergente de teste (D-TX-5). Vazio: não é implantada e os cenários dela são
    # recusados.
    divergent_bin_path: str | None = "/app/contracts/DivergentToken.bin"
    simulations_per_minute: int = 10
    reads_per_minute: int = 60
    # Um pedido esperando além do que executa: com execução de até 10 s, a espera máxima fica
    # perto dos 20 s em que o frontend desiste. Acima disso, 503 `SIMULATOR_BUSY`.
    max_waiting: int = 1
    simulation_timeout_s: int = 10
    trusted_proxy_hops: int = 0
    # Redes do Cloudflare (CIDR). Vazio: `CF-Connecting-IP` nunca é usado (ver http.client_key).
    cloudflare_networks: tuple[IPNetwork, ...] = ()
    # Pedidos HTTP em andamento no processo; o uvicorn recebe o dobro como limite de conexões.
    max_in_flight: int = 8

    @property
    def http_limit_concurrency(self) -> int:
        return self.max_in_flight * 2

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        source = dict(os.environ) if env is None else env
        raw_origins = source.get("SIMULATOR_ALLOWED_ORIGINS", "")
        origins = tuple(_origin(item.strip()) for item in raw_origins.split(",") if item.strip())
        hops = _int(source, "SIMULATOR_TRUSTED_PROXY_HOPS", 0, 0, 5)
        try:
            networks = parse_networks(source.get("SIMULATOR_CLOUDFLARE_IPS", ""))
        except ValueError as error:
            raise ConfigError("SIMULATOR_CLOUDFLARE_IPS aceita só redes CIDR públicas, "
                              "separadas por vírgula") from error
        if networks and hops < 1:
            raise ConfigError("SIMULATOR_CLOUDFLARE_IPS exige SIMULATOR_TRUSTED_PROXY_HOPS >= 1: "
                              "sem proxy confiável, o salto do Cloudflare não pode ser conferido")
        return cls(
            port=_int(source, "PORT", 7860, 1, 65535),
            bind_host=_bind_host(source),
            allowed_origins=origins,
            anvil_bin=source.get("SIMULATOR_ANVIL_BIN", "anvil").strip() or "anvil",
            contract_bin_path=source.get("SIMULATOR_CONTRACT_BIN",
                                         "/app/contracts/DemoToken.bin").strip(),
            divergent_bin_path=source.get("SIMULATOR_DIVERGENT_CONTRACT_BIN",
                                          "/app/contracts/DivergentToken.bin").strip() or None,
            simulations_per_minute=_int(source, "SIMULATOR_SIMULATIONS_PER_MINUTE", 10, 1, 120),
            reads_per_minute=_int(source, "SIMULATOR_READS_PER_MINUTE", 60, 1, 600),
            max_waiting=_int(source, "SIMULATOR_MAX_WAITING", 1, 0, 8),
            simulation_timeout_s=_int(source, "SIMULATOR_TIMEOUT_SECONDS", 10, 2, 30),
            trusted_proxy_hops=hops,
            cloudflare_networks=networks,
            max_in_flight=_int(source, "SIMULATOR_MAX_IN_FLIGHT", 8, 2, 64),
        )
