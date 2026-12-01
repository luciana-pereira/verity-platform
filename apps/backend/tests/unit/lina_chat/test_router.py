"""Seleção determinística de tópico (sem LLM, ADR-0008): mesma entrada, mesma saída, sempre."""

import pytest

from verity.lina_chat.domain.catalog import REPLIES
from verity.lina_chat.domain.model import TopicId
from verity.lina_chat.domain.router import select_topic


@pytest.mark.parametrize(("message", "topic"), [
    ("Recebi um phishing por e-mail", TopicId.PHISHING),
    ("Caí num golpe do PIX", TopicId.FINANCIAL_SCAM),
    ("Roubaram minha identidade", TopicId.IDENTITY_THEFT),
    ("Minha conta foi invadida", TopicId.COMPROMISED_ACCOUNT),
    ("Meus dados vazaram de um site", TopicId.DATA_BREACH),
    ("Recebi uma mensagem suspeita agora", TopicId.SUSPICIOUS_MESSAGE),
    ("Oi", TopicId.GREETING),
    ("Olá, boa tarde", TopicId.GREETING),
    ("", TopicId.OUT_OF_SCOPE),
    ("Qual é a capital da França?", TopicId.OUT_OF_SCOPE),
])
def test_known_topics_are_selected_deterministically(message: str, topic: TopicId) -> None:
    assert select_topic(message) is topic
    # Determinismo: a mesma entrada produz sempre a mesma saída (sem aleatoriedade nem modelo).
    assert select_topic(message) is select_topic(message)


@pytest.mark.parametrize("message", [
    "Esse link é seguro?",
    "Essa transação é segura?",
    "Você acha que esse e-mail é autêntico?",
    "Na sua opinião, posso confiar nesse site de phishing?",  # mistura com tema do catálogo
    "Essa transação eh legitima?",
])
def test_requests_for_lina_to_decide_authenticity_or_safety_are_always_refused(
    message: str,
) -> None:
    assert select_topic(message) is TopicId.AUTHENTICITY_REFUSED


def test_accents_and_case_do_not_change_the_result() -> None:
    assert select_topic("PHISHING") is TopicId.PHISHING
    assert select_topic("phíshing") is TopicId.PHISHING
    assert select_topic("GOLPE financeiro") is TopicId.FINANCIAL_SCAM


def test_every_topic_in_the_enum_has_a_reply_with_text_and_well_formed_sources() -> None:
    for topic in TopicId:
        reply = REPLIES[topic]
        assert reply.text.strip() != ""
        for source in reply.sources:
            assert source.startswith("https://cartilha.cert.br/")


def test_the_catalog_never_asserts_that_something_is_authentic_or_safe() -> None:
    # Frases que afirmam autenticidade/segurança como fato positivo, não negações nem recusas
    # ("não decido se X é autêntico" é permitido; "X é autêntico" não é).
    forbidden = ("isso é seguro", "isso é autêntico", "isso é legítimo", "é seguro confiar",
                "pode confiar", "essa transação é segura", "esse canal é autêntico")
    for reply in REPLIES.values():
        lowered = reply.text.lower()
        assert not any(phrase in lowered for phrase in forbidden), reply.topic
