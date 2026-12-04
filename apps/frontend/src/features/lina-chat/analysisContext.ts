// Análise atual disponível como contexto da Lina (ADR-0027, Fase 4). Guarda só o identificador
// opaco emitido pelo servidor e um rótulo montado com valores que a própria resposta trouxe; os
// dados da análise ficam no servidor e nunca são reenviados pelo navegador.
import { useSyncExternalStore } from "react";

export type AnalysisContextKind = "VERIFICATION" | "MESSAGE_VERIFICATION" | "TRANSACTION_ANALYSIS" | "TRANSACTION_LOOKUP";

export interface AnalysisContextRef {
  id: string;
  kind: AnalysisContextKind;
  label: string;
}

const CONTEXT_ID = /^[A-Za-z0-9_-]{16,64}$/;
const KIND_LABEL: Record<AnalysisContextKind, string> = {
  VERIFICATION: "Verificação de canal",
  MESSAGE_VERIFICATION: "Verificação de mensagem",
  TRANSACTION_ANALYSIS: "Análise de transação",
  TRANSACTION_LOOKUP: "Consulta de transação publicada",
};

let current: AnalysisContextRef | null = null;
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((listener) => listener());
}

/** Chamado pelos clientes das análises. Sem identificador válido, nada muda. */
export function publishAnalysisContext(value: unknown, kind: AnalysisContextKind, detail?: string | null) {
  if (typeof value !== "object" || value === null) return;
  const id = (value as Record<string, unknown>).analysis_context_id;
  if (typeof id !== "string" || !CONTEXT_ID.test(id)) return;
  current = { id, kind, label: detail ? `${KIND_LABEL[kind]} (${detail})` : KIND_LABEL[kind] };
  emit();
}

export function clearAnalysisContext() {
  current = null;
  emit();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function useAnalysisContext(): AnalysisContextRef | null {
  return useSyncExternalStore(subscribe, () => current, () => null);
}
