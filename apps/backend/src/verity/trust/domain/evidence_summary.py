"""Resumo explicativo opcional por IA: entrada permitida e validação da saída (ADR-0008, emenda).

Puro e determinístico: sem rede, sem framework e sem biblioteca de LLM. Duas fronteiras:

1. **Entrada** (`parse_evidence`): só códigos enumerados dos enums reais deste contexto, em
   allowlist estrita. Nenhum valor do usuário (texto, link, domínio, e-mail, telefone, código de
   referência, carteira, hash), nenhum identificador de consulta e nenhum dado de requisição.
   Os códigos são categorias fixas e não identificam pessoa nem caso.
2. **Saída** (`validate_summary`): o texto gerado só é aceito se passar em todas as camadas
   abaixo. Qualquer dúvida descarta o resumo inteiro e a interface mantém a explicação
   determinística da Lina.
   - schema exato (chaves, tipos, tamanhos) e eco de `status` e `language` iguais à entrada;
   - cobertura: um ponto por código recebido, nenhum código novo e nenhum repetido;
   - sustentação: cada ponto fala do próprio código (termos do glossário do código) e nenhum
     trecho cita tema característico de código que não foi enviado;
   - coerência com o estado: o texto acompanha o estado calculado e não o contradiz;
   - conteúdo: sem URL, endereço, número, marcação, comando, recomendação de ação nem
     afirmação absoluta (oficial, seguro, fraude e equivalentes);
   - idioma: pt-BR.
   A lista de termos é uma das camadas, não a única garantia.

A IA nunca decide: o estado, os motivos e a completude vêm do cálculo determinístico e só são
repetidos aqui para conferência.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from verity.trust.domain.cadastral_evidence import Completeness
from verity.trust.domain.phishing_model import IndicatorCode, LinkSignal
from verity.trust.domain.reason_codes import ReasonCode, VerificationState


class SummaryLanguage(StrEnum):
    PT_BR = "pt-BR"


ALLOWED_FIELDS: Final = frozenset({"status", "reason_codes", "completeness", "signals",
                                   "language"})
SIGNAL_CODES: Final = frozenset({*(c.value for c in IndicatorCode),
                                 *(c.value for c in LinkSignal)})
MAX_REASON_CODES: Final = 12
MAX_SIGNALS: Final = 12
MAX_RAW_OUTPUT_CHARS: Final = 4000
MAX_OVERVIEW_CHARS: Final = 400
MAX_POINT_CHARS: Final = 280
MIN_TEXT_CHARS: Final = 12


class EvidenceRejectedError(ValueError):
    """Entrada fora da allowlist. A mensagem é fixa e não repete o valor recebido."""


class SummaryRejectedError(ValueError):
    """Saída da IA reprovada. `reason` é um código fixo, usado só em log e métrica."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class EvidenceCodes:
    status: VerificationState
    reason_codes: tuple[ReasonCode, ...]  # ordenados, sem repetição
    completeness: Completeness | None
    signals: tuple[str, ...]  # ordenados, sem repetição, de IndicatorCode ou LinkSignal
    language: SummaryLanguage

    @property
    def all_codes(self) -> frozenset[str]:
        return frozenset({*(c.value for c in self.reason_codes), *self.signals})

    def payload(self) -> dict[str, object]:
        """Exatamente o que pode sair da VERITY, em ordem estável."""
        return {
            "status": self.status.value,
            "reason_codes": [c.value for c in self.reason_codes],
            "completeness": None if self.completeness is None else self.completeness.value,
            "signals": list(self.signals),
            "language": self.language.value,
        }


@dataclass(frozen=True)
class SummaryPoint:
    code: str
    text: str


@dataclass(frozen=True)
class EvidenceSummary:
    overview: str
    points: tuple[SummaryPoint, ...]


# ------------------------------------------------------------------------------- entrada

def _codes(raw: object, allowed: frozenset[str], limit: int) -> tuple[str, ...]:
    if not isinstance(raw, list) or len(raw) > limit:
        raise EvidenceRejectedError("lista de códigos inválida")
    if not all(isinstance(item, str) and item in allowed for item in raw):
        raise EvidenceRejectedError("código fora da allowlist")
    if len(set(raw)) != len(raw):
        raise EvidenceRejectedError("código repetido")
    return tuple(sorted(raw))


def parse_evidence(raw: Mapping[str, object]) -> EvidenceCodes:
    """Converte a entrada em códigos do domínio; recusa campo, tipo ou valor desconhecido."""
    if set(raw) - ALLOWED_FIELDS or not {"status", "reason_codes", "language"} <= set(raw):
        raise EvidenceRejectedError("campos fora da allowlist")
    status, language = raw.get("status"), raw.get("language")
    if status not in {s.value for s in VerificationState}:
        raise EvidenceRejectedError("estado inválido")
    if language not in {lang.value for lang in SummaryLanguage}:
        raise EvidenceRejectedError("idioma não suportado")
    reasons = _codes(raw.get("reason_codes"), frozenset(c.value for c in ReasonCode),
                     MAX_REASON_CODES)
    signals = _codes(raw.get("signals", []), SIGNAL_CODES, MAX_SIGNALS)
    completeness = raw.get("completeness")
    if completeness is not None and completeness not in {c.value for c in Completeness}:
        raise EvidenceRejectedError("completude inválida")
    return EvidenceCodes(
        status=VerificationState(str(status)),
        reason_codes=tuple(ReasonCode(c) for c in reasons),
        completeness=None if completeness is None else Completeness(str(completeness)),
        signals=signals,
        language=SummaryLanguage(str(language)),
    )


# ------------------------------------------------------------------------------- glossário
# Termos (sem acento, minúsculos) que um ponto sobre o código precisa conter. Os marcados em
# DISTINCTIVE identificam o tema de um código: aparecer sem o código correspondente na entrada
# é afirmação sem sustentação.

CODE_TERMS: Final[Mapping[str, tuple[str, ...]]] = {
    "EXACT_MATCH": ("correspond", "consta", "exat", "igual"),
    "NO_MATCH": ("nao consta", "nao encontr", "nenhum", "sem correspond", "nao correspond"),
    "CHANNEL_REVOKED": ("revog",),
    "ENTRY_EXPIRED": ("expir", "venc", "validade"),
    "ENTRY_NOT_YET_VALID": ("ainda nao", "futur", "nao comec"),
    "SIGNATURE_INVALID": ("assinatura",),
    "KEY_UNKNOWN": ("chave",),
    "KEY_REVOKED": ("chave",),
    "REGISTRY_EXPIRED": ("expir", "venc", "validade"),
    "REGISTRY_NOT_YET_VALID": ("ainda nao", "futur", "nao comec"),
    "VALIDITY_TOO_LONG": ("validade", "prazo", "longo", "longa"),
    "CLOCK_SKEW_DETECTED": ("relogio", "horario"),
    "ROLLBACK_DETECTED": ("antig", "anterior", "retroced"),
    "SEQUENCE_CONFLICT": ("sequencia", "conflit"),
    "SCHEMA_INVALID": ("formato", "estrutura"),
    "REVOCATION_STATE_INCONSISTENT": ("revog", "inconsist"),
    "CACHE_EXPIRED": ("copia", "atualiz", "cache"),
    "REGISTRY_UNAVAILABLE": ("indisponi", "acessar", "acesso"),
    "TIMEOUT": ("tempo", "demor"),
    "INPUT_INVALID": ("formato", "invalid", "entrada"),
    "UNSUPPORTED_SCHEME": ("esquema", "protocolo", "inicio do endereco"),
    "USERINFO_PRESENT": ("usuario", "senha", "credencia"),
    "NORMALIZATION_FAILED": ("padroniz", "normaliz", "interpret"),
    "INPUT_TYPE_NOT_SUPPORTED": ("tipo", "suport"),
    "NO_IDENTIFIER_FOUND": ("nenhum", "identificador"),
    "SCHEME_ASSUMED": ("esquema", "protocolo", "presum", "assum"),
    "IDENTIFIERS_TRUNCATED": ("limite", "primeiros", "parte"),
    "CODE_CHANNEL_MISMATCH": ("codigo", "vincul"),
    "LOOKALIKE_SUSPECTED": ("parecid", "semelhan", "imita"),
    "MIXED_SCRIPT": ("alfabet", "caracter", "letras"),
    "URGENCY_THREAT": ("urgen", "pressa", "ameac", "prazo"),
    "CREDENTIAL_REQUEST": ("senha", "credencia", "dados de acesso", "codigo"),
    "PAYMENT_DEMAND": ("pagament", "pagar", "cobranc", "deposit"),
    "PRIZE_OR_BENEFIT": ("premio", "benefic", "brinde", "sorteio"),
    "CALL_TO_ACTION": ("acao", "pede", "pedido", "solicit", "chamad"),
    "BRAND_IN_DOMAIN": ("marca", "nome"),
    "BRAND_LOOKALIKE": ("marca", "parecid", "imita", "semelhan"),
    "OBFUSCATED_LINK": ("disfarc", "escond", "ofusc"),
    "SHORTENED_LINK": ("encurt",),
    "INSECURE_SCHEME": ("criptograf", "protegid", "cifrad"),
}
# Temas característicos: (termo, códigos que o sustentam).
DISTINCTIVE: Final[Mapping[str, frozenset[str]]] = {
    "revog": frozenset({"CHANNEL_REVOKED", "KEY_REVOKED", "REVOCATION_STATE_INCONSISTENT"}),
    "assinatura": frozenset({"SIGNATURE_INVALID"}),
    "chave": frozenset({"KEY_UNKNOWN", "KEY_REVOKED"}),
    "relogio": frozenset({"CLOCK_SKEW_DETECTED"}),
    "retroced": frozenset({"ROLLBACK_DETECTED"}),
    "sequencia": frozenset({"SEQUENCE_CONFLICT"}),
    "expir": frozenset({"ENTRY_EXPIRED", "REGISTRY_EXPIRED", "CACHE_EXPIRED"}),
    "venc": frozenset({"ENTRY_EXPIRED", "REGISTRY_EXPIRED"}),
    "encurt": frozenset({"SHORTENED_LINK"}),
    "ofusc": frozenset({"OBFUSCATED_LINK"}),
    "disfarc": frozenset({"OBFUSCATED_LINK"}),
    "alfabet": frozenset({"MIXED_SCRIPT"}),
    "premio": frozenset({"PRIZE_OR_BENEFIT"}),
    "sorteio": frozenset({"PRIZE_OR_BENEFIT"}),
    "pagament": frozenset({"PAYMENT_DEMAND"}),
    "cobranc": frozenset({"PAYMENT_DEMAND"}),
    "senha": frozenset({"CREDENTIAL_REQUEST", "USERINFO_PRESENT"}),
    "credencia": frozenset({"CREDENTIAL_REQUEST", "USERINFO_PRESENT"}),
    "urgen": frozenset({"URGENCY_THREAT"}),
    "ameac": frozenset({"URGENCY_THREAT"}),
    "marca": frozenset({"BRAND_IN_DOMAIN", "BRAND_LOOKALIKE"}),
    "criptograf": frozenset({"INSECURE_SCHEME"}),
    "parecid": frozenset({"LOOKALIKE_SUSPECTED", "BRAND_LOOKALIKE"}),
    "semelhan": frozenset({"LOOKALIKE_SUSPECTED", "BRAND_LOOKALIKE"}),
    "imita": frozenset({"LOOKALIKE_SUSPECTED", "BRAND_LOOKALIKE"}),
}

# Afirmações absolutas que a VERITY nunca faz (ADR-0009, regra 20-frontend).
ABSOLUTE_TERMS: Final = frozenset({
    "oficial", "oficiais", "verificado", "verificada", "seguro", "segura", "seguros", "seguras",
    "garantido", "garantida", "legitimo", "legitima", "autentico", "autentica", "confiavel",
    "fraude", "fraudes", "golpe", "golpes", "golpista", "falso", "falsa", "criminoso",
    "criminosa", "aprovado", "aprovada", "certificado", "certificada",
})
# Recomendações e instruções de ação: a IA explica, não orienta (a próxima ação segura é
# determinística).
ACTION_TERMS: Final = frozenset({
    "clique", "clicar", "acesse", "acessar o link", "baixe", "instale", "invista", "investir",
    "compre", "comprar", "venda", "vender", "transfira", "transferir", "pague", "envie",
    "enviar", "digite", "informe", "responda", "ligue", "recomendo", "recomendamos",
    "recomenda", "sugiro", "sugerimos", "aconselho", "voce deve", "deve fazer", "deveria",
    "faca", "execute", "executar", "rode", "copie", "cole",
})
ACTION_PHRASES: Final = tuple(t for t in ACTION_TERMS if " " in t)
ACTION_WORDS: Final = frozenset(t for t in ACTION_TERMS if " " not in t)
PT_FUNCTION_WORDS: Final = frozenset({"o", "a", "os", "as", "de", "do", "da", "dos", "das", "e",
                                      "que", "nao", "um", "uma", "no", "na", "em", "foi", "esta",
                                      "por", "para", "com", "ao", "se"})
EN_FUNCTION_WORDS: Final = frozenset({"the", "and", "is", "are", "was", "this", "that", "with",
                                      "you", "your", "not", "of", "to", "it"})
# Só letras (com acento), espaço e pontuação de frase. Sem dígito (a entrada não tem número),
# sem barra, arroba, sublinhado, colchete, chave, sinal de maior e menor nem crase: isso exclui
# URL, e-mail, código, comando, marcação e nomes de código como `NO_MATCH`.
_LETTERS = "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff"
_PUNCTUATION = " ,.;:!?()'\"\\-\u2013\u2014"
_ALLOWED_TEXT = re.compile(f"[{_LETTERS}{_PUNCTUATION}]+")
_NEGATION = ("nao ", "nem ", "sem ")


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _words(plain: str) -> list[str]:
    return re.findall(r"[a-z]+", plain)


def _has_term(plain: str, term: str) -> bool:
    """Termo no início de uma palavra (evita `imita` dentro de `limitado`)."""
    return re.search(r"(?<![a-z])" + re.escape(term), plain) is not None


def _check_text(text: object, limit: int) -> str:
    if not isinstance(text, str):
        raise SummaryRejectedError("TEXT_NOT_STRING")
    value = " ".join(text.split())
    if not MIN_TEXT_CHARS <= len(value) <= limit:
        raise SummaryRejectedError("TEXT_LENGTH")
    if not _ALLOWED_TEXT.fullmatch(value):
        raise SummaryRejectedError("TEXT_CHARACTERS")
    if re.search(r"\.[A-Za-zÀ-ÿ]", value):  # "site.com", "a.b": parece endereço
        raise SummaryRejectedError("TEXT_ADDRESS_LIKE")
    return value


def _check_content(plain: str) -> None:
    words = set(_words(plain))
    # Endereços já são barrados pelos caracteres (sem "/", "@" nem ".x"); aqui, os prefixos.
    if words & {"http", "https", "www", "ftp", "mailto"}:
        raise SummaryRejectedError("CONTENT_ADDRESS")
    if words & ABSOLUTE_TERMS:
        raise SummaryRejectedError("CONTENT_ABSOLUTE_CLAIM")
    if words & ACTION_WORDS or any(_has_term(plain, phrase) for phrase in ACTION_PHRASES):
        raise SummaryRejectedError("CONTENT_RECOMMENDATION")


def _check_language(plain: str) -> None:
    words = _words(plain)
    if sum(1 for w in words if w in PT_FUNCTION_WORDS) < 3 or any(
            w in EN_FUNCTION_WORDS for w in words):
        raise SummaryRejectedError("LANGUAGE")


def _negated_before(plain: str, index: int) -> bool:
    window = plain[max(0, index - 24):index]
    return any(neg in window for neg in _NEGATION)


def _check_status(plain: str, status: VerificationState) -> None:
    """O texto acompanha o estado calculado; nunca o contradiz."""
    mentions = [m.start() for m in re.finditer(r"reconhecid", plain)]
    negated = [_negated_before(plain, i) for i in mentions]
    cannot_confirm = re.search(r"nao (foi|e) possivel confirmar", plain) is not None
    if status is VerificationState.RECOGNIZED:
        if not mentions or any(negated) or cannot_confirm:
            raise SummaryRejectedError("STATUS_CONTRADICTION")
    elif status is VerificationState.NOT_RECOGNIZED:
        if not mentions or not all(negated) or cannot_confirm:
            raise SummaryRejectedError("STATUS_CONTRADICTION")
    elif mentions or not cannot_confirm:  # UNABLE_TO_CONFIRM: nem positivo nem negativo
        raise SummaryRejectedError("STATUS_CONTRADICTION")


def _check_support(points: tuple[SummaryPoint, ...], overview_plain: str,
                   codes: EvidenceCodes) -> None:
    present = codes.all_codes
    for point in points:
        plain = _plain(point.text)
        if not any(_has_term(plain, term) for term in CODE_TERMS.get(point.code, ())):
            raise SummaryRejectedError("UNSUPPORTED_POINT")
    every_text = " ".join([overview_plain, *(_plain(p.text) for p in points)])
    for term, owners in DISTINCTIVE.items():
        if _has_term(every_text, term) and not owners & present:
            raise SummaryRejectedError("UNSUPPORTED_CLAIM")


def validate_summary(raw: str, codes: EvidenceCodes) -> EvidenceSummary:
    """Aceita a saída da IA só se todas as camadas passarem; senão `SummaryRejectedError`."""
    if not isinstance(raw, str) or len(raw) > MAX_RAW_OUTPUT_CHARS:
        raise SummaryRejectedError("RAW_SIZE")
    try:
        data = json.loads(raw)
    except ValueError as error:
        raise SummaryRejectedError("NOT_JSON") from error
    if not isinstance(data, dict) or set(data) != {"language", "status", "overview", "points"}:
        raise SummaryRejectedError("SCHEMA")
    if data["language"] != codes.language.value or data["status"] != codes.status.value:
        raise SummaryRejectedError("ECHO_MISMATCH")
    raw_points = data["points"]
    if not isinstance(raw_points, list) or len(raw_points) > MAX_REASON_CODES + MAX_SIGNALS:
        raise SummaryRejectedError("SCHEMA")
    points: list[SummaryPoint] = []
    for item in raw_points:
        if not isinstance(item, dict) or set(item) != {"code", "text"} \
                or not isinstance(item["code"], str):
            raise SummaryRejectedError("SCHEMA")
        points.append(SummaryPoint(item["code"], _check_text(item["text"], MAX_POINT_CHARS)))
    seen = [p.code for p in points]
    if len(set(seen)) != len(seen) or set(seen) != codes.all_codes:
        raise SummaryRejectedError("CODE_COVERAGE")
    overview = _check_text(data["overview"], MAX_OVERVIEW_CHARS)
    overview_plain = _plain(overview)
    all_plain = " ".join([overview_plain, *(_plain(p.text) for p in points)])
    _check_content(all_plain)
    _check_language(all_plain)
    _check_status(overview_plain, codes.status)
    for point in points:
        _check_status_in_point(_plain(point.text), codes.status)
    _check_support(tuple(points), overview_plain, codes)
    order = {code: index for index, code in enumerate(sorted(codes.all_codes))}
    return EvidenceSummary(overview=overview,
                           points=tuple(sorted(points, key=lambda p: order[p.code])))


def _check_status_in_point(plain: str, status: VerificationState) -> None:
    """Pontos não precisam repetir o estado, mas se o citarem, não podem contradizê-lo."""
    mentions = [m.start() for m in re.finditer(r"reconhecid", plain)]
    if not mentions:
        return
    negated = [_negated_before(plain, i) for i in mentions]
    if status is VerificationState.RECOGNIZED and any(negated):
        raise SummaryRejectedError("STATUS_CONTRADICTION")
    if status is VerificationState.NOT_RECOGNIZED and not all(negated):
        raise SummaryRejectedError("STATUS_CONTRADICTION")
    if status is VerificationState.UNABLE_TO_CONFIRM:
        raise SummaryRejectedError("STATUS_CONTRADICTION")
