// Cliente de POST /api/v1/lina-chat/messages
// (apps/backend/src/verity/lina_chat/presentation/api.py). Resposta determinística, sem LLM.
import { isRecordValue as isRecord, postJson } from "../../api";

export interface ChatResponse {
  topic: string;
  text: string;
  sources: string[];
}

// Conferência do contrato: uma resposta fora dele vira ServiceUnavailableError (api.ts),
// nunca uma fala inventada da Lina.
function isChatResponse(value: unknown): value is ChatResponse {
  return isRecord(value) && typeof value.topic === "string" && typeof value.text === "string"
    && Array.isArray(value.sources) && value.sources.every((s) => typeof s === "string");
}

export function sendChatMessage(message: string): Promise<ChatResponse> {
  return postJson("/api/v1/lina-chat/messages", { message }, isChatResponse);
}
