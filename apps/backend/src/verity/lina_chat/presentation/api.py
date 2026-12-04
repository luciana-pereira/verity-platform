"""Rota pública do chat da Lina (D-10; ADR-0027).

Sem IA configurada (padrão), a resposta é a do catálogo determinístico do MVP (ADR-0007), igual
para a mesma mensagem. Com `LINA_CHAT_AI_ENABLED=true` e o Gemini configurado, a conversa é
gerada pelo modelo, com histórico curto em memória por `conversation_id`, e cada resposta diz se
veio da IA (`mode`) ou do catálogo. Nada aqui altera verificação, risco ou evidência.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from verity.lina_chat.application.conversation import ConverseWithLina, ReplyMode

router = APIRouter(prefix="/api/v1/lina-chat", tags=["lina-chat"])

MAX_MESSAGE_LENGTH = 2000
AI_LABEL = "Resposta gerada por IA (Gemini). Pode conter erros e não é verificação."


@dataclass(frozen=True)
class LinaChatApi:
    converse: ConverseWithLina


def _api(request: Request) -> LinaChatApi:
    api: LinaChatApi = request.app.state.lina_chat
    return api


LinaChatDep = Annotated[LinaChatApi, Depends(_api)]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(max_length=MAX_MESSAGE_LENGTH)
    # Opaco e aleatório, emitido pelo servidor; formato fixo para não aceitar texto arbitrário.
    conversation_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{16,64}$")
    # Fase 4: identificador emitido pelo VERITY na resposta de uma análise. Só referencia o
    # contexto guardado no servidor; nenhum dado de análise vem do navegador.
    analysis_context_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{16,64}$")


class ChatResponse(BaseModel):
    topic: str
    text: str
    sources: list[str]
    mode: str  # AI ou CATALOG
    generated_by_ai: bool
    ai_status: str
    label: str | None
    conversation_id: str | None
    conversation_reset: bool
    redacted: list[str]  # categorias removidas antes do envio ao modelo (nunca os valores)
    clarifying_question: bool
    context_status: str  # NONE, ATTACHED, UNAVAILABLE ou DISABLED
    context_kind: str | None


@router.post("/messages")
def send_message(body: ChatRequest, api: LinaChatDep, response: Response) -> ChatResponse:
    response.headers["Cache-Control"] = "no-store"
    answer = api.converse.execute(body.message, body.conversation_id, body.analysis_context_id)
    ai = answer.mode is ReplyMode.AI
    return ChatResponse(topic=answer.topic.value, text=answer.text, sources=list(answer.sources),
                        mode=answer.mode.value, generated_by_ai=ai, ai_status=answer.ai_status,
                        label=AI_LABEL if ai else None, conversation_id=answer.conversation_id,
                        conversation_reset=answer.conversation_reset,
                        redacted=list(answer.redacted),
                        clarifying_question=answer.clarifying_question,
                        context_status=answer.context_status, context_kind=answer.context_kind)
