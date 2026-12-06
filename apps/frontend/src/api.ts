// Cliente HTTP dos endpoints existentes do backend (apps/backend/src/verity/trust/presentation/api.py).
// Os tipos espelham os modelos de resposta do backend; nenhum campo é inventado.

import { publishAnalysisContext } from "./features/lina-chat/analysisContext";

export type VerificationState = "RECOGNIZED" | "NOT_RECOGNIZED" | "UNABLE_TO_CONFIRM";

export type InputType =
  | "URL_ORIGIN"
  | "DOMAIN"
  | "EMAIL"
  | "PHONE_TEST"
  | "INSTITUTION_REFERENCE_CODE"
  | "WALLET"; // sem veredito no registro; só evidências públicas de leitura (ADR-0028)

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
  // ADR-0028: evidências dinâmicas, à parte do veredito. Só com o recurso ligado no servidor.
  identification?: Identification;
}
// Fatos do DNS sobre HTTPS (ADR-0030), sempre do domínio registrável. Só existem quando a
// consulta respondeu; malformados são descartados (ver `withIdentification`).
export interface DnsFacts {
  resolves: boolean;
  nameserver_count: number;
  has_mx: boolean;
  has_spf: boolean;
  has_dmarc: boolean;
  dnssec_resolver_ad?: boolean | null;
  dnssec_scope?: string;
}

export interface IdentificationEvidence {
  source: string;
  source_name: string;
  queried_at: string | null;
  duration_ms: number;
  outcome: string;
  cache_age_s?: number | null;
  dns?: DnsFacts;
}
export interface Identification {
  ruleset_version: string;
  notice: string;
  findings: string[];
  domain_identification: string;
  institution: string;
  holder: { kind: string; name: string | null; cnpj: string | null } | null;
  signals: { code: string; rule: string; source: string | null; detail: string | null }[];
  completeness: "COMPLETE" | "PARTIAL";
  unavailable_sources: string[];
  evidence: IdentificationEvidence[];
  domain?: { host: string; registrable: string; subdomain: boolean; suffix: string; restricted_category: string | null };
  evm?: { value: string };
  official_matches?: OfficialMatch[];
}

// Correspondência na base CVM/BCB (ODbL 1.0): a atribuição acompanha o resultado (cláusula 4.3).
export interface OfficialMatch {
  dataset: string;
  legal_name: string;
  institution_type: string;
  provenance?: { publisher: string; title: string; url: string; license: string; license_url: string; attribution: string };
  // Base derivada da VERITY (ODbL 1.0) e endereço público do pacote, à parte da fonte original.
  derived_database?: { name: string; license: string; license_url: string; manifest_url: string; package_url: string; notice: string };
}

export interface MessageItem extends VerificationResponse {
  input_type: string;
  value_normalized: string | null;
  start: number;
  end: number;
  // Motivo de não haver evidência dinâmica para o item (ex.: WALLET_NETWORK_NOT_SELECTED).
  evidence_limitation?: string | null;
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

async function request(path: string, init?: RequestInit, timeoutMs = TIMEOUT_MS): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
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

export async function postJson<T>(path: string, body: unknown, isValid: (value: unknown) => value is T,
  timeoutMs = TIMEOUT_MS): Promise<T> {
  const response = await request(path, { method: "POST", body: JSON.stringify(body) }, timeoutMs);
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

const strings = (value: unknown) => Array.isArray(value) && value.every((v) => typeof v === "string");

// O bloco é complementar: fora do contrato, é descartado e o veredito continua valendo.
export function isIdentification(value: unknown): value is Identification {
  return isRecord(value) && typeof value.notice === "string" && value.notice.length > 0
    && strings(value.findings) && typeof value.domain_identification === "string"
    && typeof value.institution === "string" && (value.completeness === "COMPLETE" || value.completeness === "PARTIAL")
    && strings(value.unavailable_sources)
    && Array.isArray(value.signals) && value.signals.every((s) => isRecord(s) && typeof s.code === "string")
    && Array.isArray(value.evidence) && value.evidence.every((e) => isRecord(e) && typeof e.source === "string"
      && typeof e.source_name === "string" && typeof e.outcome === "string")
    && (value.holder === null || (isRecord(value.holder) && typeof value.holder.kind === "string"));
}

function isDnsFacts(value: unknown): value is DnsFacts {
  return isRecord(value) && typeof value.resolves === "boolean" && typeof value.has_mx === "boolean"
    && typeof value.has_spf === "boolean" && typeof value.has_dmarc === "boolean"
    && typeof value.nameserver_count === "number";
}

// `dns` fora do contrato sai da evidência; o resto do bloco continua valendo.
function cleanEvidence(item: IdentificationEvidence): IdentificationEvidence {
  if (item.dns === undefined || isDnsFacts(item.dns)) return item;
  const rest = { ...item };
  delete rest.dns;
  return rest;
}

function withIdentification<T extends VerificationResponse>(item: T): T {
  const { identification, ...rest } = item;
  return isIdentification(identification)
    ? { ...rest, identification: { ...identification, evidence: identification.evidence.map(cleanEvidence) } } as T
    : rest as T;
}

// Tipo de entrada de cada resultado de `verifyIdentifier`, sem mudar o objeto devolvido pela API.
// Itens de mensagem já trazem `input_type`.
const INPUT_TYPE_OF = new WeakMap<object, string>();

export function inputTypeOf(result: VerificationResponse): string | undefined {
  const own = (result as Partial<MessageItem>).input_type;
  return typeof own === "string" ? own : INPUT_TYPE_OF.get(result);
}

export async function verifyIdentifier(inputType: InputType, value: string, chainId?: number | null): Promise<VerificationResponse> {
  const body = inputType === "WALLET" && chainId ? { input_type: inputType, value, chain_id: chainId } : { input_type: inputType, value };
  const result = withIdentification(await postJson("/api/v1/verifications", body, isVerification));
  // ADR-0027, Fase 4: só existe com a Lina conversacional ligada no servidor.
  publishAnalysisContext(result, "VERIFICATION", `estado ${result.state}`);
  INPUT_TYPE_OF.set(result, inputType);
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
// Carteiras da mensagem só são consultadas na rede escolhida; sem rede, nenhuma rede é consultada.
export async function verifyMessage(text: string, chainId?: number | null): Promise<MessageResponse> {
  const body = chainId ? { text, chain_id: chainId } : { text };
  const result = await postJson("/api/v1/verifications/message", body, isMessage);
  publishAnalysisContext(result, "MESSAGE_VERIFICATION", result.state ? `estado ${result.state}` : null);
  const { analysis, ...rest } = { ...result, items: result.items.map(withIdentification) };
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
