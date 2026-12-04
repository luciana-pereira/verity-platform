"""Domínio registrável (ADR-0010, emenda de 2026-12-04; ADR-0032).

Deriva, de um host já normalizado (A-label, minúsculas, sem ponto final), o domínio que um
titular registra: `www.google.com.br` -> `google.com.br`. É um valor derivado; a normalização
de ADR-0010 e a correspondência exata com o registro não mudam.

Tabela de sufixos própria e reduzida (`SUFFIXES_VERSION`), não a Public Suffix List completa:
- todos os sufixos de segundo nível do `.br` publicados pelo Registro.br que são usados como
  categoria de registro (genéricos, profissionais e restritos);
- poucos sufixos de segundo nível frequentes de outros ccTLDs.
Fora dela, vale a regra "último rótulo é o TLD". Isso é uma limitação declarada: um sufixo
privado ou de terceiro nível desconhecido gera um domínio registrável curto demais, e por isso
nada aqui decide confiança; só agrupa evidências.
"""

from dataclasses import dataclass
from typing import Final

SUFFIXES_VERSION: Final = "suffixes-2026-12-04"

# Categorias do .br com registro restrito a um tipo de titular (regras do Registro.br). Só
# geram um sinal informativo de categoria; nunca reconhecimento.
RESTRICTED_BR_CATEGORIES: Final[dict[str, str]] = {
    "gov.br": "GOVERNMENT", "mil.br": "MILITARY", "jus.br": "JUDICIARY",
    "leg.br": "LEGISLATIVE", "mp.br": "PUBLIC_PROSECUTION", "def.br": "PUBLIC_DEFENDER",
    "b.br": "BANK", "edu.br": "EDUCATION", "coop.br": "COOPERATIVE",
}

_BR_SECOND_LEVEL: Final = frozenset({
    *RESTRICTED_BR_CATEGORIES,
    "com.br", "net.br", "org.br", "art.br", "blog.br", "eco.br", "emp.br", "esp.br", "etc.br",
    "far.br", "flog.br", "ind.br", "inf.br", "jor.br", "log.br", "radio.br", "rec.br",
    "srv.br", "tmp.br", "tur.br", "tv.br", "vlog.br", "wiki.br", "app.br", "dev.br", "seg.br",
    "agr.br", "am.br", "fm.br", "imb.br", "psi.br", "ong.br", "nom.br", "adv.br", "arq.br",
    "eng.br", "med.br", "odo.br", "vet.br", "cnt.br", "eti.br", "ppg.br", "pro.br", "ecn.br",
    "bio.br", "fot.br", "fst.br", "ggf.br", "jab.br", "lel.br", "mat.br", "not.br", "ntr.br",
    "qsl.br", "slg.br", "taxi.br", "teo.br", "trd.br", "zlg.br", "bmd.br", "cim.br", "enf.br",
    "fnd.br", "geo.br", "mus.br", "rep.br", "aju.br", "bhz.br", "poa.br", "rio.br", "sjc.br",
    "sp.br", "rj.br", "mg.br",
})
_OTHER_SECOND_LEVEL: Final = frozenset({
    "co.uk", "org.uk", "gov.uk", "ac.uk", "com.ar", "gob.ar", "com.mx", "gob.mx", "com.pt",
    "gov.pt", "com.au", "gov.au", "co.jp", "com.cn",
})
_SECOND_LEVEL: Final = _BR_SECOND_LEVEL | _OTHER_SECOND_LEVEL


@dataclass(frozen=True)
class RegistrableParts:
    host: str
    registrable: str  # domínio registrável
    suffix: str  # sufixo público reconhecido
    tld: str
    restricted_category: str | None  # categoria restrita do .br, se houver


def registrable_domain(host: str) -> RegistrableParts | None:
    """None quando o host não tem rótulos suficientes para um domínio registrável."""
    labels = host.lower().rstrip(".").split(".")
    if len(labels) < 2 or any(not label for label in labels):
        return None
    two = ".".join(labels[-2:])
    if two in _SECOND_LEVEL:
        if len(labels) < 3:
            return None  # o próprio sufixo (ex.: "com.br") não é registrável
        registrable, suffix = ".".join(labels[-3:]), two
    else:
        registrable, suffix = two, labels[-1]
    return RegistrableParts(host, registrable, suffix, labels[-1],
                            RESTRICTED_BR_CATEGORIES.get(suffix))
