"""Redes aceitas pela análise (ADR-0005 e emenda D3; ADR-0020).

- Anvil local (31337): ambiente de teste e do simulador isolado (ADR-0024). Nunca é consultado
  pelos adaptadores públicos.
- Ethereum (1), Polygon PoS (137), BNB Smart Chain (56), Arbitrum One (42161) e Base (8453):
  decisão D3. Somente leitura, por adaptadores independentes do ADR-0020; nenhuma assinatura nem
  transmissão de transação.

Qualquer outro chain ID é recusado (`CHAIN_NOT_ALLOWED`).
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

LOCAL_CHAIN_ID: Final = 31337


class NetworkEnvironment(StrEnum):
    LOCAL_TEST = "LOCAL_TEST"
    PUBLIC_MAINNET = "PUBLIC_MAINNET"


@dataclass(frozen=True)
class Network:
    chain_id: int
    name: str
    native_symbol: str
    native_decimals: int
    environment: NetworkEnvironment
    # Chave curta, estável, usada só na configuração do backend (EVM_RPC_<KEY>_PRIMARY).
    key: str

    @property
    def public(self) -> bool:
        return self.environment is NetworkEnvironment.PUBLIC_MAINNET


NETWORKS: Final[tuple[Network, ...]] = (
    Network(LOCAL_CHAIN_ID, "Anvil (rede local de teste)", "ETH", 18,
            NetworkEnvironment.LOCAL_TEST, "LOCAL"),
    Network(1, "Ethereum", "ETH", 18, NetworkEnvironment.PUBLIC_MAINNET, "ETHEREUM"),
    Network(137, "Polygon PoS", "POL", 18, NetworkEnvironment.PUBLIC_MAINNET, "POLYGON"),
    Network(56, "BNB Smart Chain", "BNB", 18, NetworkEnvironment.PUBLIC_MAINNET, "BSC"),
    Network(42161, "Arbitrum One", "ETH", 18, NetworkEnvironment.PUBLIC_MAINNET, "ARBITRUM"),
    Network(8453, "Base", "ETH", 18, NetworkEnvironment.PUBLIC_MAINNET, "BASE"),
)
BY_CHAIN_ID: Final[dict[int, Network]] = {network.chain_id: network for network in NETWORKS}
PUBLIC_NETWORKS: Final[tuple[Network, ...]] = tuple(n for n in NETWORKS if n.public)
# ADR-0026: redes habilitadas quando EVM_RPC_ENABLED_CHAINS não é definida. BNB Smart Chain (56) e
# Arbitrum One (42161) continuam aceitas pela D3, mas só leem com autorização explícita na lista.
DEFAULT_ENABLED_CHAIN_IDS: Final[frozenset[int]] = frozenset({1, 137, 8453})


def network_for(chain_id: int) -> Network | None:
    return BY_CHAIN_ID.get(chain_id)
