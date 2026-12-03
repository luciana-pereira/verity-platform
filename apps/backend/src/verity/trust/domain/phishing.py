"""Análise heurística de phishing em texto de mensagem (ADR-0023).
Determinística, local e sem efeito colateral: sem rede, DNS, RDAP, reputação, LLM nem
resolução de encurtadores. Complementa o verificador (ADR-0009): não cria estado, não altera o
estado de nenhum item e nunca afirma fraude. Reutiliza `extract` (links), o normalizador,
`host_of` e o skeleton UTS #39 (confusáveis). O que é novo aqui: links ofuscados, comparação
com marcas, expressões de engenharia social e a correlação com o registro assinado.
Custo limitado: o texto já chega com no máximo 10 000 caracteres, os padrões são listas de
literais (sem quantificadores aninhados) e cada comparação de marca é linear.
"""
import re
import unicodedata
from collections.abc import Iterable, Sequence
from functools import lru_cache
from typing import Final

from verity.trust.domain.model import HOST_TYPES, ChannelType, MessageItem
from verity.trust.domain.normalization import NormalizationError, normalize
from verity.trust.domain.phishing_brands import BRANDS, BRANDS_VERSION, SHORTENER_HOSTS, Brand
from verity.trust.domain.phishing_model import (
    ATTENTION,
    INFO,
    Correlation,
    IndicatorCode,
    LinkAnalysis,
    LinkSignal,
    PhishingAnalysis,
    TextIndicator,
)
from verity.trust.domain.ports import UnicodeSecurityPort, UrlParseError, UrlParserPort
from verity.trust.domain.reason_codes import ReasonCode, VerificationState
from verity.trust.domain.signals import host_of

RULES_VERSION: Final = "phishing-rules-1.0.0"
MAX_SPANS: Final = 3
MAX_OBFUSCATED_LINKS: Final = 10

# ---------------------------------------------------------------- texto ------------------------


@lru_cache(maxsize=4096)
def _fold_char(char: str) -> str:
    """Minúscula sem acento, sempre com o mesmo comprimento: preserva as posições do texto."""
    base = "".join(c for c in unicodedata.normalize("NFKD", char) if not unicodedata.combining(c))
    base = base.lower()
    if len(base) == 1:
        return base
    lowered = char.lower()
    return lowered if len(lowered) == 1 else char


def fold_text(text: str) -> str:
    return "".join(_fold_char(char) for char in text)


def _phrases(*phrases: str) -> re.Pattern[str]:
    """Alternância de literais (já sem acento), com espaço flexível. Linear, sem backtracking."""
    ordered = sorted(phrases, key=len, reverse=True)
    body = "|".join(r"\s+".join(re.escape(word) for word in phrase.split()) for phrase in ordered)
    return re.compile(rf"\b(?:{body})\b")


_URGENCY: Final = _phrases(
    "urgente", "urgentemente", "imediatamente", "o quanto antes", "ultimo aviso",
    "ultima chance", "ultimo dia", "prazo final", "em ate 24 horas", "nas proximas horas",
    "sua conta sera bloqueada", "conta bloqueada", "bloqueio da conta", "bloqueio do cartao",
    "sera bloqueado", "sera bloqueada", "sera cancelado", "sera cancelada", "sera suspenso",
    "sera suspensa", "suspensao da conta", "sera encerrada", "cancelamento imediato",
    "evite o bloqueio", "evitar o bloqueio", "evite a suspensao", "acesso suspenso",
    "atividade suspeita", "perdera o acesso", "perca o acesso",
)
_CREDENTIAL_NOUN: Final = _phrases(
    "senha", "token", "codigo de verificacao", "codigo de autenticacao", "codigo de seguranca",
    "codigo de acesso", "codigo sms", "codigo recebido", "cvv", "numero do cartao",
    "dados do cartao", "dados bancarios", "senha do cartao", "chave de seguranca",
    "frase de recuperacao", "palavras de recuperacao", "frase secreta",
)
_CREDENTIAL_VERB: Final = _phrases(
    "informe", "informar", "envie", "enviar", "digite", "digitar", "confirme", "confirmar",
    "forneca", "fornecer", "responda com", "passe", "compartilhe", "compartilhar",
)
_CREDENTIAL_UPDATE: Final = _phrases(
    "atualize seus dados", "atualizar seus dados", "atualize o cadastro", "atualizar o cadastro",
    "confirme seus dados", "validar seus dados", "validar seu cadastro", "recadastramento",
)
_NEGATION: Final = re.compile(r"\b(?:nunca|jamais|nao|evite|ninguem|desconfie)\b")
_SENTENCE: Final = re.compile(r"[^.!?\n;]+")
_PAYMENT: Final = _phrases(
    "regularize", "regularizar", "regularizacao", "pendencia financeira", "pendencias",
    "debito em aberto", "debito pendente", "fatura em atraso", "fatura vencida",
    "parcela em atraso", "boleto em atraso", "pague agora", "pagamento imediato",
    "pagamento pendente", "multa", "negativado", "negativacao", "divida",
    "taxa de liberacao", "taxa para liberar", "pix para liberar", "efetue o pagamento",
    "realize o pagamento",
)
_PRIZE: Final = _phrases(
    "voce ganhou", "voce foi sorteado", "voce foi selecionado", "voce foi contemplado",
    "parabens", "premio", "sorteio", "ganhador", "resgate", "resgatar", "beneficio liberado",
    "valores a receber", "saque liberado", "credito liberado", "credito pre-aprovado",
    "oferta exclusiva", "brinde", "cashback", "dinheiro esquecido", "restituicao disponivel",
)
_ACTION: Final = _phrases(
    "clique", "clicando", "clique aqui", "clique no link", "acesse", "acesse o link",
    "acesse o site", "acesse agora", "toque no link", "toque aqui", "abra o link",
    "entre no link", "baixe o aplicativo", "baixe o app", "instale o aplicativo",
    "escaneie o qr", "responda esta mensagem",
)

_INDICATOR_TEXT: Final = {
    IndicatorCode.URGENCY_THREAT:
        "Pressão de tempo ou ameaça de bloqueio, suspensão ou cancelamento. Instituições "
        "legítimas também avisam prazos; isto é só um indício.",
    IndicatorCode.CREDENTIAL_REQUEST:
        "Pede senha, token, código ou dados pessoais. Nunca informe senhas ou códigos "
        "recebidos por mensagem; confirme por um canal oficial que você encontrou por conta "
        "própria.",
    IndicatorCode.PAYMENT_DEMAND:
        "Cobrança, regularização ou pagamento com urgência. Confirme a cobrança pelo canal "
        "oficial antes de pagar.",
    IndicatorCode.PRIZE_OR_BENEFIT:
        "Prêmio, benefício ou valor a receber. Ofertas inesperadas merecem confirmação "
        "independente.",
    IndicatorCode.CALL_TO_ACTION:
        "Instrução para clicar, acessar ou instalar algo. Sozinha, esta expressão é comum em "
        "mensagens legítimas.",
}

# ---------------------------------------------------------------- links ofuscados --------------

_DOT: Final = r"(?:\[\.\]|\(\.\)|\{\.\}|\[dot\]|\(dot\)|\{dot\}|\[ponto\]|\(ponto\))"
_LABEL: Final = r"[A-Za-z0-9][A-Za-z0-9-]{0,62}"
_SEP: Final = rf"(?:{_DOT}|\.)"
# Só vira candidato o que traz um marcador explícito de ofuscação: ponto entre colchetes sem
# espaços, ou o esquema `hxxp(s)://`. Texto comum com "." não é tratado como link.
_OBFUSCATED_DOTS: Final = re.compile(
    rf"(?i)(?<![\w.@/-])({_LABEL}(?:{_SEP}{_LABEL}){{0,8}}{_DOT}{_LABEL}(?:{_SEP}{_LABEL}){{0,8}})")
_OBFUSCATED_SCHEME: Final = re.compile(
    rf"(?i)(?<![\w])hxxps?://({_LABEL}(?:{_SEP}{_LABEL}){{1,8}})")
_DOT_ONLY: Final = re.compile(_DOT, re.IGNORECASE)
_TLD: Final = re.compile(r"(?:[a-z]{2,24}|xn--[a-z0-9-]{2,59})")
# Sem o esquema `hxxp(s)://`, só TLDs comuns (ou de duas letras) contam: "valor(.)total" não é link.
_COMMON_TLDS: Final = frozenset({
    "com", "net", "org", "gov", "edu", "info", "biz", "app", "dev", "pro", "xyz", "top", "site",
    "online", "club", "shop", "store", "link", "click", "live", "cloud", "tech", "vip", "bank",
    "website", "space", "fun", "icu", "example", "test",
})

# ---------------------------------------------------------------- marcas -----------------------

_LEET: Final = str.maketrans({"0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "7": "t",
                              "@": "a", "$": "s"})
_MIN_FUZZY_LENGTH: Final = 4  # "bb" e "b3" só por igualdade

_LINK_TEXT: Final = {
    LinkSignal.LOOKALIKE_SUSPECTED:
        "é visualmente parecido com um canal do registro, sem ser igual a ele",
    LinkSignal.MIXED_SCRIPT: "mistura alfabetos diferentes numa mesma parte do endereço",
    LinkSignal.OBFUSCATED_LINK:
        "foi escrito de forma disfarçada ([.] ou hxxp), então o endereço visível pode não ser "
        "o real",
    LinkSignal.SHORTENED_LINK:
        "é um link encurtado: o destino não aparece e não foi consultado",
    LinkSignal.INSECURE_SCHEME: "usa http, sem criptografia",
}

_SUMMARY: Final = {
    Correlation.NO_INDICATORS:
        "Não encontramos indícios conhecidos nesta análise. Isso não indica que a mensagem "
        "seja confiável.",
    Correlation.WEAK_INDICATORS:
        "Encontramos poucos indícios, e eles também aparecem em mensagens legítimas.",
    Correlation.INDICATORS_WITHOUT_LINK:
        "A mensagem tem expressões comuns em tentativas de engano, mas não traz link para "
        "verificar.",
    Correlation.LINK_INDICATORS_ONLY:
        "Um link da mensagem tem características de imitação ou disfarce, sem outros "
        "indícios no texto.",
    Correlation.INDICATORS_WITH_UNCONFIRMED_LINK:
        "A mensagem tem expressões comuns em tentativas de engano e um link que não foi "
        "confirmado pelo registro assinado.",
    Correlation.CONVERGING_INDICATORS:
        "Vários indícios aparecem juntos e há link não confirmado pelo registro. Isso não "
        "prova que seja phishing, mas pede cautela redobrada: não clique nem responda.",
    Correlation.INDICATORS_WITH_REGISTERED_CHANNEL:
        "Os links constam do registro assinado, mas o texto tem indícios. O registro confirma "
        "o canal, não a mensagem: confirme por um canal oficial obtido de forma independente.",
    Correlation.REGISTRY_NOT_AVAILABLE:
        "O registro assinado não estava disponível, então os links não foram conferidos. Os "
        "indícios abaixo valem só como leitura do texto.",
}

LIMITATIONS: Final = (
    "Análise heurística por regras fixas sobre o texto recebido. Não substitui a "
    "confirmação por um canal oficial obtido de forma independente nem a avaliação de uma "
    "pessoa.",
    "Os indícios também aparecem em mensagens legítimas e podem faltar em mensagens "
    "enganosas: ausência de indício não indica segurança.",
    "Só o registro assinado confirma um canal. Parecer com uma marca é apenas um indício, e "
    "a lista de marcas é pequena e controlada.",
    "Nenhum link é aberto nem resolvido: links encurtados não são expandidos e links "
    "escondidos em botões ou imagens não aparecem no texto.",
    "Não são lidos remetente, cabeçalhos, anexos nem imagens.",
)

_LINK_RISK: Final = frozenset({
    LinkSignal.LOOKALIKE_SUSPECTED, LinkSignal.MIXED_SCRIPT, LinkSignal.BRAND_IN_DOMAIN,
    LinkSignal.BRAND_LOOKALIKE, LinkSignal.OBFUSCATED_LINK,
})


def _within_one_edit(left: str, right: str) -> bool:
    """Distância de edição no máximo 1 (inserção, remoção ou troca). Linear."""
    if left == right:
        return True
    if abs(len(left) - len(right)) > 1:
        return False
    i = 0
    while i < min(len(left), len(right)) and left[i] == right[i]:
        i += 1
    if len(left) == len(right):
        return left[i + 1:] == right[i + 1:]
    if len(left) > len(right):
        return left[i + 1:] == right[i:]
    return left[i:] == right[i + 1:]


class PhishingAnalyzer:
    def __init__(self, parser: UrlParserPort, unicode: UnicodeSecurityPort,
                 brands: Sequence[Brand] = BRANDS) -> None:
        self._parser = parser
        self._unicode = unicode
        self._brands = tuple(brands)
        self._folded: dict[str, str] = {}

    # ------------------------------------------------------------------ API ----------------
    def analyze(self, text: str, items: Sequence[MessageItem],
                registry_available: bool) -> PhishingAnalysis:
        indicators = self._indicators(text)
        links = [link for item in items
                 if (link := self._item_link(text, item)) is not None]
        links.extend(self._obfuscated_links(text, [(i.start, i.end) for i in items]))
        links.sort(key=lambda link: link.start)
        correlation = _correlate(indicators, links, registry_available)
        return PhishingAnalysis(RULES_VERSION, BRANDS_VERSION, True, tuple(indicators),
                                tuple(links), correlation, _SUMMARY[correlation], LIMITATIONS)

    # ------------------------------------------------------------------ texto -------------
    def _indicators(self, text: str) -> list[TextIndicator]:
        folded = fold_text(text)
        found: list[TextIndicator] = []
        for code, level, spans in (
            (IndicatorCode.URGENCY_THREAT, ATTENTION, _spans(_URGENCY, folded)),
            (IndicatorCode.CREDENTIAL_REQUEST, ATTENTION, _credential_spans(folded)),
            (IndicatorCode.PAYMENT_DEMAND, ATTENTION, _spans(_PAYMENT, folded)),
            (IndicatorCode.PRIZE_OR_BENEFIT, ATTENTION, _spans(_PRIZE, folded)),
            (IndicatorCode.CALL_TO_ACTION, INFO, _spans(_ACTION, folded)),
        ):
            if spans:
                found.append(TextIndicator(code, level, len(spans), tuple(spans[:MAX_SPANS]),
                                           _INDICATOR_TEXT[code]))
        return found

    # ------------------------------------------------------------------ links -------------
    def _item_link(self, text: str, item: MessageItem) -> LinkAnalysis | None:
        if item.input_type not in HOST_TYPES:
            return None
        host = self._host(text, item)
        if host is None:
            return None
        state = item.result.state
        signals: list[LinkSignal] = []
        brand_names: dict[LinkSignal, list[str]] = {}
        if state is not VerificationState.RECOGNIZED:
            for reason, signal in ((ReasonCode.LOOKALIKE_SUSPECTED, LinkSignal.LOOKALIKE_SUSPECTED),
                                   (ReasonCode.MIXED_SCRIPT, LinkSignal.MIXED_SCRIPT)):
                if reason in item.result.reason_codes:
                    signals.append(signal)
            if text[item.start:item.end].lower().startswith("http://"):
                signals.append(LinkSignal.INSECURE_SCHEME)
            self._host_signals(host, signals, brand_names)
        return LinkAnalysis(item.start, item.end, self._parser.to_unicode(host), False, state,
                            tuple(signals), _link_justification(signals, brand_names, state))

    def _host(self, text: str, item: MessageItem) -> str | None:
        if item.value_normalized is not None:
            return host_of(item.input_type, item.value_normalized)
        if item.input_type is not ChannelType.URL_ORIGIN:
            return None
        raw = text[item.start:item.end]
        try:
            parsed = self._parser.parse(f"https://{raw}" if raw.lower().startswith("www.") else raw)
        except UrlParseError:
            return None
        host = parsed.hostname.rstrip(".")
        return None if parsed.is_ip or not host else host

    def _obfuscated_links(self, text: str, taken: list[tuple[int, int]]) -> list[LinkAnalysis]:
        links: list[LinkAnalysis] = []
        seen: set[str] = set()
        matches = [*_OBFUSCATED_SCHEME.finditer(text), *_OBFUSCATED_DOTS.finditer(text)]
        for match in sorted(matches, key=lambda m: m.start()):
            if len(links) == MAX_OBFUSCATED_LINKS:
                break
            if any(start < match.end() and match.start() < end for start, end in taken):
                continue
            host = self._deobfuscate(match.group(1), strict_tld=not match.group().lower()
                                     .startswith("hxxp"))
            if host is None or host in seen:
                continue
            seen.add(host)
            taken.append(match.span())
            signals = [LinkSignal.OBFUSCATED_LINK]
            brand_names: dict[LinkSignal, list[str]] = {}
            self._host_signals(host, signals, brand_names)
            links.append(LinkAnalysis(match.start(), match.end(), self._parser.to_unicode(host),
                                      True, None, tuple(signals),
                                      _link_justification(signals, brand_names, None)))
        return links

    def _deobfuscate(self, candidate: str, strict_tld: bool) -> str | None:
        host = _DOT_ONLY.sub(".", candidate).lower()
        labels = host.split(".")
        tld = labels[-1]
        if len(labels) < 2 or not _TLD.fullmatch(tld):
            return None
        if strict_tld and len(tld) != 2 and tld not in _COMMON_TLDS:
            return None
        try:
            return normalize(ChannelType.DOMAIN, host, self._parser).value
        except NormalizationError:
            return None

    # ------------------------------------------------------------------ marcas ------------
    def _host_signals(self, host: str, signals: list[LinkSignal],
                      brand_names: dict[LinkSignal, list[str]]) -> None:
        if host in SHORTENER_HOSTS:
            signals.append(LinkSignal.SHORTENED_LINK)
        display = self._parser.to_unicode(host).lower()
        labels = display.split(".")[:-1]  # o último rótulo (TLD) não é comparado
        for brand in self._brands:
            if any(host == domain or host.endswith(f".{domain}")
                   for domain in brand.official_domains):
                continue
            signal = self._brand_signal(labels, brand)
            if signal is not None:
                brand_names.setdefault(signal, []).append(brand.name)
        for signal in (LinkSignal.BRAND_LOOKALIKE, LinkSignal.BRAND_IN_DOMAIN):
            if signal in brand_names:
                signals.append(signal)

    def _brand_signal(self, labels: Iterable[str], brand: Brand) -> LinkSignal | None:
        result: LinkSignal | None = None
        for label in labels:
            for token in {label, label.replace("-", ""), *label.split("-")} - {""}:
                for name in brand.tokens:
                    signal = self._compare(token, name)
                    if signal is LinkSignal.BRAND_LOOKALIKE:
                        return signal
                    result = signal or result
        return result

    def _compare(self, token: str, name: str) -> LinkSignal | None:
        if token == name:
            return LinkSignal.BRAND_IN_DOMAIN
        if len(name) < _MIN_FUZZY_LENGTH:  # nomes curtos: só igualdade (evita falso positivo)
            return None
        folded_token, folded_name = self._fold(token), self._fold(name)
        # Edição de 1 caractere só vale com a mesma letra inicial (evita finance x binance).
        if folded_token == folded_name or (folded_token[:1] == folded_name[:1]
                                           and _within_one_edit(folded_token, folded_name)):
            return LinkSignal.BRAND_LOOKALIKE
        if token.startswith(name) or token.endswith(name):
            return LinkSignal.BRAND_IN_DOMAIN
        if folded_token.startswith(folded_name) or folded_token.endswith(folded_name):
            return LinkSignal.BRAND_LOOKALIKE
        return None

    def _fold(self, text: str) -> str:
        cached = self._folded.get(text)
        if cached is None:
            if len(self._folded) > 8192:
                self._folded.clear()
            cached = self._unicode.skeleton(text.translate(_LEET)).lower().replace("l", "i")
            self._folded[text] = cached
        return cached


def _spans(pattern: re.Pattern[str], folded: str) -> list[tuple[int, int]]:
    return [match.span() for match in pattern.finditer(folded)]


def _credential_spans(folded: str) -> list[tuple[int, int]]:
    """Pedido de credencial: substantivo e verbo de pedido na mesma frase, ou pedido de
    atualização de dados. Frase com negação ("nunca informe sua senha") é o aviso legítimo e
    não conta."""
    spans: list[tuple[int, int]] = []
    for sentence in _SENTENCE.finditer(folded):
        part = sentence.group()
        if _NEGATION.search(part):
            continue
        noun = _CREDENTIAL_NOUN.search(part)
        if noun is not None and _CREDENTIAL_VERB.search(part) is not None:
            spans.append((sentence.start() + noun.start(), sentence.start() + noun.end()))
            continue
        update = _CREDENTIAL_UPDATE.search(part)
        if update is not None:
            spans.append((sentence.start() + update.start(), sentence.start() + update.end()))
    return spans


def _link_justification(signals: list[LinkSignal], brands: dict[LinkSignal, list[str]],
                        state: VerificationState | None) -> str:
    parts: list[str] = []
    for signal in signals:
        if signal is LinkSignal.BRAND_IN_DOMAIN:
            parts.append(f"contém o nome {', '.join(brands[signal])}, mas não é um endereço "
                         "conhecido dessa marca")
        elif signal is LinkSignal.BRAND_LOOKALIKE:
            parts.append(f"parece uma grafia alterada de {', '.join(brands[signal])}")
        else:
            parts.append(_LINK_TEXT[signal])
    if state is VerificationState.RECOGNIZED:
        return "Consta do registro assinado vigente. Isso confirma o canal, não a mensagem."
    if not parts:
        return ("Nenhuma característica suspeita encontrada neste link. Isso não o confirma: "
                "só o registro assinado confirma um canal.")
    return "Este link " + "; ".join(parts) + ". É um indício, não uma conclusão."


def _correlate(indicators: Sequence[TextIndicator], links: Sequence[LinkAnalysis],
               registry_available: bool) -> Correlation:
    attention = {i.code for i in indicators if i.level == ATTENTION}
    link_flag = any(set(link.signals) & _LINK_RISK for link in links)
    unconfirmed = any(link.registry_state is not VerificationState.RECOGNIZED for link in links)
    if links and not registry_available:
        return Correlation.REGISTRY_NOT_AVAILABLE
    if not indicators and not link_flag:
        return Correlation.NO_INDICATORS
    if (len(attention) >= 2 and unconfirmed) or (link_flag and attention):
        return Correlation.CONVERGING_INDICATORS
    if attention and links and not unconfirmed:
        return Correlation.INDICATORS_WITH_REGISTERED_CHANNEL
    if attention and unconfirmed:
        return Correlation.INDICATORS_WITH_UNCONFIRMED_LINK
    if link_flag:
        return Correlation.LINK_INDICATORS_ONLY
    if attention and not links:
        return Correlation.INDICATORS_WITHOUT_LINK
    return Correlation.WEAK_INDICATORS
