"""Redes aceitas pela análise (ADR-0005).
Hoje só o Anvil local (31337). A emenda de 2026-12-02 do ADR-0005 (decisão D-D3) aprova leitura
em Ethereum (1), Polygon PoS (137), BNB Smart Chain (56), Arbitrum One (42161) e Base (8453), mas
determina que a aplicação continue restrita ao Anvil enquanto os adaptadores do ADR-0020 não
existirem; a regra de workspace `40-evm` também exige rejeitar qualquer outro chain ID. Incluir
uma rede aqui exige essa decisão atualizada, não só uma linha nova.
"""
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

LOCAL_CHAIN_ID: Final = 31337


class NetworkEnvironment(StrEnum):
    LOCAL_TEST = "LOCAL_TEST"


@dataclass(frozen=True)
class Network:
    chain_id: int
    name: str
    native_symbol: str
    native_decimals: int
    environment: NetworkEnvironment


NETWORKS: Final[tuple[Network, ...]] = (
    Network(LOCAL_CHAIN_ID, "Anvil (rede local de teste)", "ETH", 18,
            NetworkEnvironment.LOCAL_TEST),
)
BY_CHAIN_ID: Final[dict[int, Network]] = {network.chain_id: network for network in NETWORKS}


def network_for(chain_id: int) -> Network | None:
    return BY_CHAIN_ID.get(chain_id)
