"""Caso de uso: responder uma mensagem do chat da Lina (determinístico, sem estado no servidor).

Sem persistência: o histórico de conversa é só da sessão do navegador (requisito desta
entrega); o backend recebe e devolve uma resposta por mensagem, sem gravar nada.
"""

from verity.lina_chat.domain.catalog import REPLIES
from verity.lina_chat.domain.model import ChatReply
from verity.lina_chat.domain.router import select_topic


class AnswerChatMessage:
    def execute(self, message: str) -> ChatReply:
        topic = select_topic(message)
        return REPLIES[topic]
