"""Rota pública do chat da Lina (D-10): mensagem de texto, resposta determinística.

Sem autenticação e sem persistência (ADR-0007, ADR-0008): a mesma mensagem sempre produz a
mesma resposta, por tópico; nenhuma chamada de rede, LLM ou provedor pago.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from verity.lina_chat.application.chat import AnswerChatMessage

router = APIRouter(prefix="/api/v1/lina-chat", tags=["lina-chat"])

# Limite de payload (defesa em profundidade); o roteador de tópicos não tem limite de domínio
# próprio porque não decodifica nada: mensagens mais longas apenas não casam palavra-chave.
MAX_MESSAGE_LENGTH = 2000


@dataclass(frozen=True)
class LinaChatApi:
    answer: AnswerChatMessage


def _api(request: Request) -> LinaChatApi:
    api: LinaChatApi = request.app.state.lina_chat
    return api


LinaChatDep = Annotated[LinaChatApi, Depends(_api)]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(max_length=MAX_MESSAGE_LENGTH)


class ChatResponse(BaseModel):
    topic: str
    text: str
    sources: list[str]


@router.post("/messages")
def send_message(body: ChatRequest, api: LinaChatDep, response: Response) -> ChatResponse:
    response.headers["Cache-Control"] = "no-store"
    reply = api.answer.execute(body.message)
    return ChatResponse(topic=reply.topic.value, text=reply.text, sources=list(reply.sources))
