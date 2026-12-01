"""Catálogo fechado de funções `AbiCatalog` v1.0.0 (design §2, ADR-0016).

Os seletores são constantes; um teste recalcula cada um com Keccak-256 a partir da assinatura
canônica. Fora desta lista, tudo é `UNKNOWN_FUNCTION`, inclusive `increaseAllowance` e
`decreaseAllowance` (Q-TX-2) e `permit` (Q-TX-6). F-04 e F-05 ficam reservados.
"""

from dataclasses import dataclass

from verity.transaction_intelligence.domain.model import SemanticType

ABI_CATALOG_VERSION = "1.0.0"


@dataclass(frozen=True)
class FunctionSpec:
    function_id: str
    signature: str
    selector: bytes
    semantic_type: SemanticType
    param_names: tuple[str, ...]
    param_types: tuple[str, ...]
    requires_profile: bool

    @property
    def calldata_length(self) -> int:  # P-TX-03: comprimento exato
        return 4 + 32 * len(self.param_types)


ACTIONS: tuple[FunctionSpec, ...] = (
    FunctionSpec("F-01", "transfer(address,uint256)", bytes.fromhex("a9059cbb"),
                 SemanticType.TOKEN_TRANSFER, ("to", "amount"), ("address", "uint256"), True),
    FunctionSpec("F-02", "transferFrom(address,address,uint256)", bytes.fromhex("23b872dd"),
                 SemanticType.DELEGATED_TRANSFER, ("from", "to", "amount"),
                 ("address", "address", "uint256"), True),
    FunctionSpec("F-03", "approve(address,uint256)", bytes.fromhex("095ea7b3"),
                 SemanticType.ALLOWANCE_SET, ("spender", "amount"), ("address", "uint256"), True),
    FunctionSpec("F-06", "setApprovalForAll(address,bool)", bytes.fromhex("a22cb465"),
                 SemanticType.OPERATOR_APPROVAL, ("operator", "approved"), ("address", "bool"),
                 False),
)

# Leituras usadas só pela simulação futura (§2.2) e eventos de evidência (§2.3); conferidos
# por vetor de teste para que o catálogo inteiro fique verificado.
READS: dict[str, tuple[str, bytes]] = {
    "R-01": ("balanceOf(address)", bytes.fromhex("70a08231")),
    "R-02": ("allowance(address,address)", bytes.fromhex("dd62ed3e")),
    "R-03": ("isApprovedForAll(address,address)", bytes.fromhex("e985e9c5")),
    "R-04": ("decimals()", bytes.fromhex("313ce567")),
}
EVENT_TOPIC_PREFIXES: dict[str, str] = {
    "Transfer(address,address,uint256)": "ddf252ad",
    "Approval(address,address,uint256)": "8c5be1e5",
    "ApprovalForAll(address,address,bool)": "17307eab",
}

BY_SELECTOR: dict[bytes, FunctionSpec] = {spec.selector: spec for spec in ACTIONS}


@dataclass(frozen=True)
class ContractProfile:
    """Perfil de contrato (§2.5). Só para contratos sintéticos da rede local."""

    chain_id: int
    address: bytes
    standard: str  # "ERC20" ou "ERC721_OR_1155_OPERATOR"
    decimals: int | None
    display_symbol: str
    supported_functions: frozenset[str]


# Nenhum perfil no v1: ainda não existem contratos sintéticos implantados (Q-TX-4). Sem perfil,
# `transfer`, `transferFrom` e `approve` saem com semântica não confirmada (I-TX-15).
PROFILES: tuple[ContractProfile, ...] = ()


def profile_for(chain_id: int, address: bytes) -> ContractProfile | None:
    return next((p for p in PROFILES if p.chain_id == chain_id and p.address == address), None)
