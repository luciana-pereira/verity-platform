"""Domínio registrável (ADR-0010, emenda de 2026-12-04; ADR-0032; D-06).

Deriva, de um host já normalizado (A-label, minúsculas, sem ponto final), o domínio que um
titular registra: `www.google.com.br` -> `google.com.br`. É um valor derivado; a normalização
de ADR-0010 e a correspondência exata com o registro não mudam.

Fonte: cópia estática e versionada da Public Suffix List oficial (MPL-2.0), em
`data/public_suffix_list.dat`, sem nenhum download em execução. O arquivo é guardado sem
alteração, e o SHA-256 dele é conferido na carga: arquivo diferente do fixado impede a
importação (`PslIntegrityError`). A atualização é feita por procedimento do operador
(`docs/operations/entity-identification.md`, seção "Sufixos públicos").

Algoritmo da publicsuffix.org: vale a regra mais longa que casa; exceção (`!`) vence; curinga
(`*.`) casa um rótulo qualquer; sem regra, o último rótulo é o sufixo. As seções ICANN e PRIVATE
são usadas; `private_suffix` indica que o sufixo veio da seção PRIVATE (por exemplo `github.io`),
caso em que o titular do registro de domínio não é o titular do endereço.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Final

PSL_PATH: Final = Path(__file__).with_name("data") / "public_suffix_list.dat"
PSL_SOURCE_URL: Final = "https://publicsuffix.org/list/public_suffix_list.dat"
PSL_VERSION: Final = "2026-12-04_14-00-15_UTC"
PSL_COMMIT: Final = "ac5bc7fb4ad642a1911190bed1d4d059e7db1ed0"
PSL_SHA256: Final = "e9de58df2a953240db833fd0a7d7c173ac75e5b3c09a69e93cd85ca0b76eeb2c"
SUFFIXES_VERSION: Final = f"psl-{PSL_VERSION}"

# Categorias do .br com registro restrito a um tipo de titular (regras do Registro.br). Só
# geram um sinal informativo de categoria; nunca reconhecimento. Valem para o sufixo e para
# sufixos abaixo dele (ex.: `sp.gov.br`).
RESTRICTED_BR_CATEGORIES: Final[dict[str, str]] = {
    "gov.br": "GOVERNMENT", "mil.br": "MILITARY", "jus.br": "JUDICIARY",
    "leg.br": "LEGISLATIVE", "mp.br": "PUBLIC_PROSECUTION", "def.br": "PUBLIC_DEFENDER",
    "b.br": "BANK", "edu.br": "EDUCATION", "coop.br": "COOPERATIVE",
}


class PslIntegrityError(RuntimeError):
    """A cópia da PSL não corresponde à versão fixada."""


@dataclass(frozen=True)
class RegistrableParts:
    host: str
    registrable: str  # domínio registrável
    suffix: str  # sufixo público reconhecido
    tld: str
    restricted_category: str | None  # categoria restrita do .br, se houver
    private_suffix: bool = False  # sufixo da seção PRIVATE da PSL


@dataclass(frozen=True)
class SuffixRules:
    """Regras em A-label. Chave: regra como na lista (`x`, `*.x`, `!x`); valor: é PRIVATE."""

    rules: dict[str, bool]
    version: str | None
    commit: str | None


def _alabel(label: str) -> str:
    if label.isascii():
        return label.lower()
    return "xn--" + label.lower().encode("punycode").decode("ascii")


def parse_rules(text: str) -> SuffixRules:
    """Lê o formato da PSL: uma regra por linha; `//` comenta; seções ICANN e PRIVATE."""
    rules: dict[str, bool] = {}
    private = False
    version = commit = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("//"):
            if "===BEGIN PRIVATE DOMAINS===" in line:
                private = True
            elif "===BEGIN ICANN DOMAINS===" in line:
                private = False
            elif line.startswith("// VERSION:"):
                version = line.split(":", 1)[1].strip()
            elif line.startswith("// COMMIT:"):
                commit = line.split(":", 1)[1].strip()
            continue
        if not line:
            continue
        rule = line.split()[0]
        prefix = "!" if rule.startswith("!") else "*." if rule.startswith("*.") else ""
        body = rule[len(prefix):]
        rules[prefix + ".".join(_alabel(part) for part in body.split("."))] = private
    return SuffixRules(rules, version, commit)


def _load() -> SuffixRules:
    data = PSL_PATH.read_bytes()
    if hashlib.sha256(data).hexdigest() != PSL_SHA256:
        raise PslIntegrityError("public_suffix_list.dat difere da versão fixada")
    parsed = parse_rules(data.decode("utf-8"))
    if (parsed.version, parsed.commit) != (PSL_VERSION, PSL_COMMIT):
        raise PslIntegrityError("cabeçalho da PSL difere da versão fixada")
    return parsed


RULES: Final = _load()


def split_suffix(labels: list[str], rules: SuffixRules) -> tuple[int, bool]:
    """Número de rótulos do sufixo público e se ele veio da seção PRIVATE."""
    table = rules.rules
    for i in range(len(labels)):
        candidate = ".".join(labels[i:])
        if ("!" + candidate) in table:
            return len(labels) - i - 1, table["!" + candidate]
        if candidate in table:
            return len(labels) - i, table[candidate]
        parent = ".".join(labels[i + 1:])
        if parent and ("*." + parent) in table:
            return len(labels) - i, table["*." + parent]
    return 1, False  # regra implícita "*": o último rótulo é o sufixo


def _restricted(suffix: str) -> str | None:
    for category_suffix, category in RESTRICTED_BR_CATEGORIES.items():
        if suffix == category_suffix or suffix.endswith("." + category_suffix):
            return category
    return None


def registrable_domain(host: str, rules: SuffixRules = RULES) -> RegistrableParts | None:
    """None quando o host não tem rótulos suficientes para um domínio registrável."""
    labels = host.lower().rstrip(".").split(".")
    if len(labels) < 2 or any(not label for label in labels):
        return None
    size, private = split_suffix(labels, rules)
    if len(labels) <= size:
        return None  # o próprio sufixo (ex.: "com.br", "github.io") não é registrável
    suffix = ".".join(labels[-size:])
    return RegistrableParts(host, ".".join(labels[-(size + 1):]), suffix, labels[-1],
                            _restricted(suffix), private)
