"""Efeitos declarados pela chamada decodificada: permissões concedidas e movimentações.
Derivados só dos dados decodificados (design §5): descrevem o que a chamada **pede**, não o que
o contrato fará. Sem `ContractProfile`, o significado de F-01 a F-03 não é confirmado
(ADR-0016) e cada efeito sai marcado como não confirmado. Símbolo e decimais só vêm do perfil;
sem perfil, a quantidade fica em unidade mínima.
"""
from dataclasses import dataclass
from enum import StrEnum

from verity.transaction_intelligence.domain.catalog import ContractProfile
from verity.transaction_intelligence.domain.model import (
    UNLIMITED_ALLOWANCE_THRESHOLD,
    DecodedCall,
    DecodingStatus,
    TransactionInput,
)
from verity.transaction_intelligence.domain.networks import Network
from verity.transaction_intelligence.domain.units import format_units


class PermissionKind(StrEnum):
    TOKEN_ALLOWANCE = "TOKEN_ALLOWANCE"  # noqa: S105 - approve define o limite (não soma)
    OPERATOR_FOR_ALL = "OPERATOR_FOR_ALL"  # setApprovalForAll(true)
    OPERATOR_REVOKED = "OPERATOR_REVOKED"  # setApprovalForAll(false)
    ALLOWANCE_CONSUMED = "ALLOWANCE_CONSUMED"  # transferFrom: usa autorização dada antes


class MovementKind(StrEnum):
    TOKEN = "TOKEN"  # noqa: S105 - tipo de movimentação, não credencial
    NATIVE = "NATIVE"


@dataclass(frozen=True)
class Amount:
    raw: int  # unidade mínima
    display: str | None  # só com decimais conhecidos (perfil ou moeda nativa da rede)
    unit: str | None


@dataclass(frozen=True)
class Permission:
    kind: PermissionKind
    owner: bytes  # quem concede (ou cuja autorização é consumida)
    grantee: bytes  # spender ou operador
    contract: bytes
    amount: Amount | None
    unlimited: bool
    confirmed: bool


@dataclass(frozen=True)
class Movement:
    kind: MovementKind
    source: bytes
    destination: bytes
    contract: bytes | None
    amount: Amount
    confirmed: bool


@dataclass(frozen=True)
class Effects:
    permissions: tuple[Permission, ...]
    movements: tuple[Movement, ...]


def _token_amount(profile: ContractProfile | None, raw: int) -> Amount:
    # Símbolo e decimais só do perfil aplicado (40-evm), nunca do contrato.
    if profile is None or profile.decimals is None:
        return Amount(raw, None, None)
    return Amount(raw, format_units(raw, profile.decimals), profile.display_symbol)


def _address(call: DecodedCall, name: str) -> bytes:
    value = call.param(name)
    if not isinstance(value, bytes):
        raise TypeError(f"{name} is not an address")
    return value


def _uint(call: DecodedCall, name: str) -> int:
    value = call.param(name)
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} is not an integer")
    return value


def derive(tx: TransactionInput, call: DecodedCall, network: Network,
           profile: ContractProfile | None = None) -> Effects:
    permissions: list[Permission] = []
    movements: list[Movement] = []
    if tx.value > 0:  # moeda nativa sai sempre que há valor, qualquer que seja a função
        movements.append(Movement(
            MovementKind.NATIVE, tx.sender, tx.to, None,
            Amount(tx.value, format_units(tx.value, network.native_decimals),
                   network.native_symbol), True))
    if call.status is not DecodingStatus.DECODED:
        return Effects(tuple(permissions), tuple(movements))
    confirmed = call.semantics_confirmed
    if call.function_id == "F-01":
        movements.append(Movement(MovementKind.TOKEN, tx.sender, _address(call, "to"), tx.to,
                                  _token_amount(profile, _uint(call, "amount")), confirmed))
    elif call.function_id == "F-02":
        source = _address(call, "from")
        movements.append(Movement(MovementKind.TOKEN, source, _address(call, "to"), tx.to,
                                  _token_amount(profile, _uint(call, "amount")), confirmed))
        permissions.append(Permission(PermissionKind.ALLOWANCE_CONSUMED, source, tx.sender,
                                      tx.to, _token_amount(profile, _uint(call, "amount")), False,
                                      confirmed))
    elif call.function_id == "F-03":
        amount = _uint(call, "amount")
        permissions.append(Permission(PermissionKind.TOKEN_ALLOWANCE, tx.sender,
                                      _address(call, "spender"), tx.to,
                                      _token_amount(profile, amount),
                                      amount >= UNLIMITED_ALLOWANCE_THRESHOLD, confirmed))
    elif call.function_id == "F-06":
        approved = call.param("approved") is True
        kind = PermissionKind.OPERATOR_FOR_ALL if approved else PermissionKind.OPERATOR_REVOKED
        permissions.append(Permission(kind, tx.sender, _address(call, "operator"), tx.to, None,
                                      approved, confirmed))
    return Effects(tuple(permissions), tuple(movements))
