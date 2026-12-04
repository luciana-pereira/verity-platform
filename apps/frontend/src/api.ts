// Cliente HTTP dos endpoints existentes do backend (apps/backend/src/verity/trust/presentation/api.py).
// Os tipos espelham os modelos de resposta do backend; nenhum campo é inventado.

import { publishAnalysisContext } from "./features/lina-chat/analysisContext";

export type VerificationState = "RECOGNIZED" | "NOT_RECOGNIZED" | "UNABLE_TO_CONFIRM";

export type InputType =
  | "URL_ORIGIN"
  | "DOMAIN"
  | "EMAIL"
  | "PHONE_TEST"
  | "INSTITUTION_REFERENCE_CODE";

export interface RegistryVersion {
  trust_epoch: number;
  sequence: number;
}

export interface BoundChannel {
  channel_type: string;
  value: string;
  display_label: string;
  state: VerificationState;
  reason_code: string;
}

export interface ReferenceCode {
  display_label: string;
  bound_channels: BoundChannel[];
}

export interface VerificationResponse {
  state: VerificationState;
  reason_codes: string[];
  registry_version: RegistryVersion | null;
  checked_at: string;
  next_safe_action: string;
  reference_code: ReferenceCode | null;
}

export interface MessageItem extends VerificationResponse {
  input_type: string;
  value_normalized: string | null;
  start: number;
  end: number;
}

// Análise heurística de phishing (ADR-0023): complementar, não é estado de verificação.
export interface PhishingIndicator {
  code: string;
  level: "ATTENTION" | "INFO";
  occurrences: number;
  spans: number[][];
  justification: string;
}
export interface PhishingLink {
  start: number;
  end: number;
  host: string;
  obfuscated: boolean;
  registry_state: VerificationState | null;
  signals: string[];
  justification: string;
}
export interface PhishingAnalysis {
  rules_version: string;
  brands_version: string;
  heuristic: boolean;
  indicators: PhishingIndicator[];
  links: PhishingLink[];
  correlation: string;
  summary: string;
  limitations: string[];
}
export interface MessageResponse {
  items: MessageItem[];
  notices: string[];
  state: VerificationState | null;
  checked_at: string;
  next_safe_action: string;
  analysis?: PhishingAnalysis | null;
}

export interface RegistryPayload {
  registry_id: string;
  trust_epoch: number;
  sequence: number;
  issued_at: string;
  not_before: string;
  expires_at: string;
}

export type RegistryStatus =
  | { available: true; payload: RegistryPayload }
  | { available: false; reason_codes: string[] };

/** Falha de comunicação ou resposta fora do contrato: tratada como "não foi possível confirmar". */
export class ServiceUnavailableError extends Error {
  constructor(readonly status: number | null) {
    super(status === null ? "service unreachable" : `service answered ${status}`);
    this.name = "ServiceUnavailableError";
  }
}

/** Limite de consultas excedido (HTTP 429): é uma pausa pedida pelo serviço, não uma falha. */
export class RateLimitedError extends Error {
  constructor(readonly retryAfterSeconds: number | null) {
    super("rate limited");
    this.name = "RateLimitedError";
  }
}

// Só aceita segundos inteiros plausíveis; qualquer outro valor vira "alguns segundos".
function parseRetryAfter(response: Response): number | null {
  const raw = response.headers.get("Retry-After");
  if (raw === null || !/^\d{1,4}$/.test(raw)) return null;
  const seconds = Number(raw);
  return seconds >= 1 && seconds <= 3600 ? seconds : null;
}

const TIMEOUT_MS = 10_000;

async function request(path: string, init?: RequestInit): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    return await fetch(path, {
      ...init,
      signal: controller.signal,
      headers: { Accept: "application/json", ...(init?.body ? { "Content-Type": "application/json" } : {}) },
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch {
    throw new ServiceUnavailableError(null);
  } finally {
    clearTimeout(timer);
  }
}

const STATES: readonly unknown[] = ["RECOGNIZED", "NOT_RECOGNIZED", "UNABLE_TO_CONFIRM"];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

// Conferência mínima do contrato: o estado exibido só vem de um campo com um dos três valores oficiais.
function isVerification(value: unknown): value is VerificationResponse {
  return isRecord(value) && STATES.includes(value.state) && Array.isArray(value.reason_codes)
    && typeof value.next_safe_action === "string";
}

function isMessage(value: unknown): value is MessageResponse {
  return isRecord(value) && Array.isArray(value.items) && value.items.every(isVerification)
    && Array.isArray(value.notices) && typeof value.next_safe_action === "string";
}

export function isRecordValue(value: unknown): value is Record<string, unknown> {
  return isRecord(value);
}

export async function postJson<T>(path: string, body: unknown, isValid: (value: unknown) => value is T): Promise<T> {
  const response = await request(path, { method: "POST", body: JSON.stringify(body) });
  if (response.status === 429) {
    throw new RateLimitedError(parseRetryAfter(response));
  }
  if (!response.ok) {
    throw new ServiceUnavailableError(response.status);
  }
  let parsed: unknown;
  try {
    parsed = await response.json();
  } catch {
    throw new ServiceUnavailableError(response.status);
  }
  if (!isValid(parsed)) {
    throw new ServiceUnavailableError(response.status);
  }
  return parsed;
}

export async function getJson<T>(path: string, isValid: (value: unknown) => value is T): Promise<T> {
  const response = await request(path);
  if (response.status === 429) {
    throw new RateLimitedError(parseRetryAfter(response));
  }
  if (!response.ok) {
    throw new ServiceUnavailableError(response.status);
  }
  const parsed = await readJson(response);
  if (!isValid(parsed)) {
    throw new ServiceUnavailableError(response.status);
  }
  return parsed;
}

export async function verifyIdentifier(inputType: InputType, value: string): Promise<VerificationResponse> {
  const result = await postJson("/api/v1/verifications", { input_type: inputType, value }, isVerification);
  // ADR-0027, Fase 4: só existe com a Lina conversacional ligada no servidor.
  publishAnalysisContext(result, "VERIFICATION", `estado ${result.state}`);
  return result;
}

// A análise é um complemento: se vier fora do contrato, é descartada e a verificação continua valendo.
function isAnalysis(value: unknown): value is PhishingAnalysis {
  return isRecord(value) && value.heuristic === true && typeof value.summary === "string"
    && Array.isArray(value.indicators) && Array.isArray(value.links)
    && Array.isArray(value.limitations) && typeof value.correlation === "string"
    && value.indicators.every((i) => isRecord(i) && typeof i.code === "string" && typeof i.justification === "string")
    && value.links.every((l) => isRecord(l) && typeof l.host === "string" && Array.isArray(l.signals) && typeof l.justification === "string");
}
export async function verifyMessage(text: string): Promise<MessageResponse> {
  const result = await postJson("/api/v1/verifications/message", { text }, isMessage);
  publishAnalysisContext(result, "MESSAGE_VERIFICATION", result.state ? `estado ${result.state}` : null);
  const { analysis, ...rest } = result;
  return isAnalysis(analysis) ? { ...rest, analysis } : rest;
}

// O payload só é usado para exibir a vigência; precisa ter todos os campos do contrato e uma data válida.
function isRegistryPayload(value: unknown): value is RegistryPayload {
  return isRecord(value)
    && typeof value.registry_id === "string"
    && Number.isInteger(value.trust_epoch)
    && Number.isInteger(value.sequence)
    && typeof value.issued_at === "string"
    && typeof value.not_before === "string"
    && typeof value.expires_at === "string"
    && !Number.isNaN(Date.parse(value.expires_at));
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    throw new ServiceUnavailableError(response.status);
  }
}

/** Qualquer resposta fora do contrato lança ServiceUnavailableError: a interface mostra "não foi possível confirmar". */
export async function fetchRegistryStatus(): Promise<RegistryStatus> {
  const response = await request("/api/v1/registry/current");
  if (response.status === 503) {
    const body = await readJson(response);
    const codes = isRecord(body) && Array.isArray(body.reason_codes)
      ? body.reason_codes.filter((code): code is string => typeof code === "string")
      : [];
    return { available: false, reason_codes: codes };
  }
  if (!response.ok) {
    throw new ServiceUnavailableError(response.status);
  }
  const body = await readJson(response);
  if (!isRecord(body) || !isRegistryPayload(body.payload)) {
    throw new ServiceUnavailableError(response.status);
  }
  return { available: true, payload: body.payload };
}
