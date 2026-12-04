// Cliente de POST /api/v1/lina-chat/messages
// (apps/backend/src/verity/lina_chat/presentation/api.py). Sem IA configurada, a resposta é do
// catálogo determinístico; com a IA ligada (ADR-0027), pode ser gerada pelo Gemini e vem marcada.
import { isRecordValue as isRecord, postJson } from "../../api";

export interface ChatResponse {
  topic: string;
  text: string;
  sources: string[];
  // ADR-0027. Opcionais para respostas de versões anteriores do backend.
  mode?: "AI" | "CATALOG";
  generated_by_ai?: boolean;
  ai_status?: string;
  label?: string | null;
  conversation_id?: string | null;
  conversation_reset?: boolean;
  redacted?: string[];
  clarifying_question?: boolean;
  // Fase 4: NONE, ATTACHED, UNAVAILABLE ou DISABLED.
  context_status?: string;
  context_kind?: string | null;
}

const CONVERSATION_ID = /^[A-Za-z0-9_-]{16,64}$/;

// Conferência do contrato: uma resposta fora dele vira ServiceUnavailableError (api.ts),
// nunca uma fala inventada da Lina. "Gerada por IA" só vale com mode e generated_by_ai coerentes.
function isChatResponse(value: unknown): value is ChatResponse {
  if (!isRecord(value) || typeof value.topic !== "string" || typeof value.text !== "string"
    || !Array.isArray(value.sources) || !value.sources.every((s) => typeof s === "string")) return false;
  if (value.mode !== undefined && value.mode !== "AI" && value.mode !== "CATALOG") return false;
  if (value.generated_by_ai !== undefined && value.generated_by_ai !== (value.mode === "AI")) return false;
  if (value.conversation_id !== undefined && value.conversation_id !== null
    && !(typeof value.conversation_id === "string" && CONVERSATION_ID.test(value.conversation_id))) return false;
  return value.redacted === undefined || (Array.isArray(value.redacted) && value.redacted.every((r) => typeof r === "string"));
}

export function sendChatMessage(message: string, conversationId?: string | null,
  analysisContextId?: string | null): Promise<ChatResponse> {
  const body: Record<string, string> = { message };
  if (conversationId) body.conversation_id = conversationId;
  if (analysisContextId) body.analysis_context_id = analysisContextId;
  return postJson("/api/v1/lina-chat/messages", body, isChatResponse);
}
