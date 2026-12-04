"""Perfis de assinatura do Offline Signer (ADR-0013, emenda de 2026-12-04).

Cada operação declara o perfil e o prefixo de domínio que vai assinar. `authorize` roda ANTES de
qualquer acesso à chave e recusa:
- prefixo fora do perfil (por exemplo, o perfil de auditoria tentando assinar um registro);
- operação sem custodiante (`unattended`) num perfil que exige cerimônia;
- perfil de custódia raiz (transição e revogação de chave), que exige a aprovação dupla do
  ADR-0014 e não tem implementação no signer.

Não existe "assinar qualquer coisa": cada comando da CLI usa um único perfil fixo.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from trust_core import AUDIT_CHECKPOINT_PREFIX, REGISTRY_PREFIX

# Reservados para as declarações de custódia raiz (docs/domain/trust-identity.md). Nenhum
# comando do signer os assina; estão aqui para que o perfil possa recusá-los explicitamente.
KEY_TRANSITION_PREFIX: Final = "VERITY-KEY-TRANSITION-v1"
KEY_REVOCATION_PREFIX: Final = "VERITY-KEY-REVOCATION-v1"


class Profile(StrEnum):
    REGISTRY_RENEWAL = "REGISTRY_RENEWAL"  # renovação operacional: só validade e sequência
    REGISTRY_PUBLICATION = "REGISTRY_PUBLICATION"  # conteúdo novo: cerimônia do custodiante
    AUDIT_CHECKPOINT = "AUDIT_CHECKPOINT"  # checkpoint da auditoria, chave própria
    ROOT_CUSTODY = "ROOT_CUSTODY"  # transição, rotação e revogação de chave (ADR-0014)


@dataclass(frozen=True)
class ProfilePolicy:
    prefixes: frozenset[str]
    unattended_allowed: bool
    implemented: bool


POLICIES: Final[dict[Profile, ProfilePolicy]] = {
    Profile.REGISTRY_RENEWAL: ProfilePolicy(frozenset({REGISTRY_PREFIX}), True, True),
    Profile.REGISTRY_PUBLICATION: ProfilePolicy(frozenset({REGISTRY_PREFIX}), False, True),
    Profile.AUDIT_CHECKPOINT: ProfilePolicy(frozenset({AUDIT_CHECKPOINT_PREFIX}), True, True),
    Profile.ROOT_CUSTODY: ProfilePolicy(
        frozenset({KEY_TRANSITION_PREFIX, KEY_REVOCATION_PREFIX}), False, False),
}


class ProfileError(Exception):
    """Operação fora do escopo autorizado do perfil. Nunca contém material de chave."""


def authorize(profile: Profile, prefix: str, *, unattended: bool) -> None:
    policy = POLICIES[profile]
    if prefix not in policy.prefixes:
        raise ProfileError(f"o perfil {profile.value} não pode assinar o prefixo {prefix}")
    if unattended and not policy.unattended_allowed:
        raise ProfileError(f"o perfil {profile.value} exige a cerimônia do custodiante; "
                           "a credencial de operação automática não o autoriza")
    if not policy.implemented:
        raise ProfileError(f"o perfil {profile.value} exige a aprovação dupla do ADR-0014 e "
                           "não é executado por este signer")
