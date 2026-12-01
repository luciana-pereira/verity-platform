"""Seleção determinística de tópico por palavra-chave (sem LLM, ADR-0008).

Ordem de prioridade: 1) pedidos para a Lina decidir autenticidade/risco são sempre recusados,
mesmo que a mensagem também cite um tema do catálogo; 2) correspondência por tema; 3) saudação;
4) fora do escopo. A ordem é fixa e testável; não há pontuação nem modelo estatístico.
"""

import re
import unicodedata

from verity.lina_chat.domain.model import TopicId

_GREETING_WORDS = ("oi", "ola", "ei", "bom dia", "boa tarde", "boa noite", "hey", "hi", "hello")
# Saudação seguida de vírgula e outra saudação (ex.: "Olá, boa tarde"): compara pela primeira
# palavra, até a primeira vírgula ou espaço duplo, sem exigir prefixo exato da frase inteira.
_GREETING_PREFIX = re.compile(r"^[a-z]+")

# Pedir para a Lina decidir é sempre recusado, mesmo junto com uma palavra de outro tema
# (ex.: "esse link de phishing é seguro?" ainda é um pedido de decisão).
_AUTHENTICITY_WORDS = (
    "e seguro", "eh seguro", "e segura", "eh segura",
    "e autentico", "eh autentico", "e autentica", "eh autentica",
    "e legitimo", "eh legitimo", "e legitima", "eh legitima",
    "e real", "eh real", "e verdadeiro", "eh verdadeiro", "e verdadeira", "eh verdadeira",
    "posso confiar", "pode confiar",
)

_TOPIC_WORDS: tuple[tuple[TopicId, tuple[str, ...]], ...] = (
    (TopicId.PHISHING, ("phishing", "link suspeito", "e-mail falso", "email falso",
                        "clonaram meu email", "site falso")),
    (TopicId.FINANCIAL_SCAM, ("golpe financeiro", "golpe do pix", "pix golpe", "boleto falso",
                              "investimento garantido", "emprestimo falso", "golpe do emprestimo",
                              "falso suporte", "me pediram pix", "taxa para liberar")),
    (TopicId.IDENTITY_THEFT, ("roubo de identidade", "clonaram meu cpf",
                              "abriram conta no meu nome", "usaram meus dados",
                              "roubaram minha identidade")),
    (TopicId.COMPROMISED_ACCOUNT, ("conta comprometida", "conta invadida", "conta foi invadida",
                                   "hackearam minha conta", "invadiram minha conta",
                                   "perdi acesso a minha conta", "roubaram minha senha")),
    (TopicId.DATA_BREACH, ("vazamento de dados", "meus dados vazaram", "vazou meus dados",
                           "data breach", "meu cpf vazou")),
    (TopicId.SUSPICIOUS_MESSAGE, ("mensagem suspeita", "recebi uma mensagem estranha",
                                  "esse link e suspeito", "essa mensagem e suspeita",
                                  "golpe", "suspeito")),
)


def _normalize(text: str) -> str:
    """Minúsculas, sem acento, espaços colapsados; só para comparação de palavras-chave."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", without_accents).strip()


def select_topic(message: str) -> TopicId:
    normalized = _normalize(message)
    if not normalized:
        return TopicId.OUT_OF_SCOPE
    if any(phrase in normalized for phrase in _AUTHENTICITY_WORDS):
        return TopicId.AUTHENTICITY_REFUSED
    for topic, words in _TOPIC_WORDS:
        if any(word in normalized for word in words):
            return topic
    stripped = normalized.replace(",", " ")
    first_word_match = _GREETING_PREFIX.match(stripped)
    first_word = first_word_match.group(0) if first_word_match else ""
    greeting_prefixes = tuple(f"{w} " for w in _GREETING_WORDS)
    is_greeting = (normalized in _GREETING_WORDS or stripped.startswith(greeting_prefixes)
                   or first_word in _GREETING_WORDS)
    if is_greeting:
        return TopicId.GREETING
    return TopicId.OUT_OF_SCOPE
