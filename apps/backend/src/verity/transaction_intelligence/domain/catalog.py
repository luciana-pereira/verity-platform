"""Catálogo fechado de funções `AbiCatalog` v1.0.0 (design §2, ADR-0016).

Os seletores são constantes; um teste recalcula cada um com Keccak-256 a partir da assinatura
canônica. Fora desta lista, tudo é `UNKNOWN_FUNCTION`, inclusive `increaseAllowance` e
`decreaseAllowance` (Q-TX-2) e `permit` (Q-TX-6). F-04 e F-05 ficam reservados.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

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
    """Perfil técnico de contrato (§2.5, ADR-0016). Só para contratos sintéticos da rede local.

    Descreve a ABI e as unidades do contrato naquele endereço exato. Não atesta legitimidade,
    titular nem reputação: isso é outro assunto (reconhecimento em Trust)."""

    chain_id: int
    address: bytes
    standard: str  # "ERC20" ou "ERC721_OR_1155_OPERATOR"
    decimals: int | None
    display_symbol: str
    supported_functions: frozenset[str]
    profile_id: str
    profile_version: str
    origin: "ProfileOrigin"
    source: str  # de onde vem o código conferido (arquivo e compilação)
    runtime_code_hash: bytes  # Keccak-256 do código implantado (eth_getCode)
    reviewed_at: datetime
    review_valid_until: datetime


class ProfileOrigin(StrEnum):
    SYNTHETIC_FIXTURE = "SYNTHETIC_FIXTURE"  # contrato sintético próprio, só no Anvil local


class ProfileStatus(StrEnum):
    """Resultado da conferência do perfil para o contrato chamado (§2.5)."""

    PROFILE_MATCHED = "PROFILE_MATCHED"  # rede, endereço e código conferidos; revisão vigente
    PROFILE_NOT_CHECKED = "PROFILE_NOT_CHECKED"  # código não lido: não aplicado
    PROFILE_CODE_MISMATCH = "PROFILE_CODE_MISMATCH"  # código lido diferente: não aplicado
    PROFILE_STALE = "PROFILE_STALE"  # revisão vencida: não aplicado
    NO_PROFILE = "NO_PROFILE"  # nenhum perfil para essa rede e esse endereço


# Decisão de segurança (2026-12-06, D-TX-4): só o código conferido aplica o perfil. No Anvil, o
# primeiro contrato implantado pela conta 0 sempre ocupa o endereço do DemoToken; rede e endereço
# sozinhos não provam que o contrato chamado é o DemoToken.
_APPLIED = frozenset({ProfileStatus.PROFILE_MATCHED})


@dataclass(frozen=True)
class ProfileCheck:
    status: ProfileStatus
    candidate: ContractProfile | None = None  # perfil da rede e do endereço, aplicado ou não

    @property
    def applied(self) -> ContractProfile | None:
        """O perfil só vale com MATCHED. Código não lido, divergente ou revisão vencida: nunca."""
        return self.candidate if self.status in _APPLIED else None


# Prazo da revisão de um perfil (P-TX-14, proposto): passado esse prazo, o perfil não é aplicado
# até nova revisão.
PROFILE_REVIEW_VALIDITY = timedelta(days=180)
_DEMO_REVIEWED_AT = datetime(2026, 12, 6, tzinfo=UTC)

# Primeiro perfil (ADR-0016, nota de 2026-12-06): o DemoToken do simulador isolado (ADR-0024),
# implantado pela conta 0 do Anvil com nonce 0. O hash é o do código de runtime compilado de
# `apps/evm-simulator/contracts/DemoToken.sol` com o solc fixado no Dockerfile do simulador e
# conferido por `eth_getCode` num Anvil local (2026-12-06). Nenhum perfil de rede pública.
DEMO_TOKEN = ContractProfile(
    chain_id=31337,
    address=bytes.fromhex("5fbdb2315678afecb367f032d93f642f64180aa3"),
    standard="ERC20",
    decimals=18,
    display_symbol="VDT",
    supported_functions=frozenset({"F-01", "F-02", "F-03"}),
    profile_id="DEMO_TOKEN_31337",
    profile_version="1.0.0",
    origin=ProfileOrigin.SYNTHETIC_FIXTURE,
    source="apps/evm-simulator/contracts/DemoToken.sol (solc 0.8.28, --optimize "
           "--optimize-runs 200, --evm-version cancun)",
    runtime_code_hash=bytes.fromhex(
        "0122b31d8bf9bfb9038458128ee31044b9dff4ce566bcbceca9732af571deb4d"),
    reviewed_at=_DEMO_REVIEWED_AT,
    review_valid_until=_DEMO_REVIEWED_AT + PROFILE_REVIEW_VALIDITY,
)

# Fixture divergente de teste (D-TX-5, Q-TX-4): contrato sintético com ABI de ERC-20 e
# comportamento deliberadamente fora do padrão, implantado pela conta 0 do Anvil com nonce 2. O
# perfil descreve só ABI e unidades; o comportamento divergente é o que R-TX-018 e R-TX-019 medem
# na simulação. Hash conferido por `eth_getCode` no Anvil real do simulador (2026-12-06).
DIVERGENT_TOKEN = ContractProfile(
    chain_id=31337,
    address=bytes.fromhex("9fe46736679d2d9a65f0992f2272de9f3c7fa6e0"),
    standard="ERC20",
    decimals=18,
    display_symbol="VXT",
    supported_functions=frozenset({"F-01", "F-02", "F-03"}),
    profile_id="DIVERGENT_TOKEN_31337",
    profile_version="1.0.0",
    origin=ProfileOrigin.SYNTHETIC_FIXTURE,
    source="apps/evm-simulator/contracts/DivergentToken.sol (fixture divergente de teste; solc "
           "0.8.28, --optimize --optimize-runs 200, --evm-version cancun)",
    runtime_code_hash=bytes.fromhex(
        "cb39769e089ffae5e565119190927bb01b958719a9ad658c5c2778766df542de"),
    reviewed_at=_DEMO_REVIEWED_AT,
    review_valid_until=_DEMO_REVIEWED_AT + PROFILE_REVIEW_VALIDITY,
)

# Sem perfil, `transfer`, `transferFrom` e `approve` saem com semântica não confirmada (I-TX-15).
PROFILES: tuple[ContractProfile, ...] = (DEMO_TOKEN, DIVERGENT_TOKEN)


def profile_for(chain_id: int, address: bytes) -> ContractProfile | None:
    """Correspondência exata de rede e endereço (20 bytes); nada de prefixo ou outra rede."""
    return next((p for p in PROFILES if p.chain_id == chain_id and p.address == address), None)


def check_profile(chain_id: int, address: bytes, now: datetime,
                  runtime_code_hash: bytes | None = None) -> ProfileCheck:
    """`runtime_code_hash` é o Keccak-256 do código lido no endereço; None quando não foi lido
    (análise estática). Código divergente prevalece sobre os demais estados."""
    profile = profile_for(chain_id, address)
    if profile is None:
        return ProfileCheck(ProfileStatus.NO_PROFILE)
    if runtime_code_hash is not None and runtime_code_hash != profile.runtime_code_hash:
        return ProfileCheck(ProfileStatus.PROFILE_CODE_MISMATCH, profile)
    if not profile.reviewed_at <= now < profile.review_valid_until:
        return ProfileCheck(ProfileStatus.PROFILE_STALE, profile)
    if runtime_code_hash is None:
        return ProfileCheck(ProfileStatus.PROFILE_NOT_CHECKED, profile)
    return ProfileCheck(ProfileStatus.PROFILE_MATCHED, profile)
