// Cliente dos endpoints administrativos /api/v1/admin/incidents
// (apps/backend/src/verity/incident_response/presentation/api.py). A API não tem autenticação e só
// existe quando o backend a liga de propósito; fora disso, as rotas respondem 404. Os tipos espelham os modelos
// de resposta do backend; a interface não calcula transições nem totais: usa o que a API devolve.
import { RateLimitedError, ServiceUnavailableError, isRecordValue as isRecord } from "../../api";

export type Severity = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type Priority = "P1" | "P2" | "P3" | "P4";
export type IncidentStatus = "OPEN" | "INVESTIGATING" | "CONTAINMENT" | "RESOLVED" | "CLOSED";
export type EventType = "CREATED" | "STATUS_CHANGED";

export const SEVERITIES: readonly Severity[] = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];
export const PRIORITIES: readonly Priority[] = ["P1", "P2", "P3", "P4"];
export const STATUSES: readonly IncidentStatus[] = ["OPEN", "INVESTIGATING", "CONTAINMENT", "RESOLVED", "CLOSED"];
const EVENT_TYPES: readonly EventType[] = ["CREATED", "STATUS_CHANGED"];

export interface Incident {
  id: string;
  title: string;
  description: string;
  severity: Severity;
  priority: Priority;
  status: IncidentStatus;
  category: string;
  source: string;
  created_at: string;
  updated_at: string;
  closed_at: string | null;
  version: number;
  allowed_transitions: IncidentStatus[];
}

export interface IncidentPage {
  items: Incident[];
  total: number;
  limit: number;
  offset: number;
}

export interface TimelineEvent {
  id: string;
  event_type: EventType;
  occurred_at: string;
  previous_status: IncidentStatus | null;
  new_status: IncidentStatus | null;
  description: string | null;
}

export interface Timeline {
  incident_id: string;
  events: TimelineEvent[];
}

export interface Summary {
  total: number;
  open: number;
  investigating: number;
  containment: number;
  resolved: number;
  closed: number;
  critical_active: number;
}

export interface ListFilters {
  status: IncidentStatus | "";
  severity: Severity | "";
  priority: Priority | "";
  q: string;
  limit: number;
  offset: number;
}

export interface CreateInput {
  title: string;
  description: string;
  severity: Severity;
  priority: Priority;
  category: string;
  source: string;
}

/** Resposta de erro do módulo (404, 409, 422): o serviço respondeu, mas recusou a operação. */
export class IncidentApiError extends Error {
  constructor(readonly status: number, readonly code: string | null) {
    super(`incident api answered ${status}`);
    this.name = "IncidentApiError";
  }
}

const TIMEOUT_MS = 10_000;

function isOneOf<T extends string>(options: readonly T[], value: unknown): value is T {
  return typeof value === "string" && (options as readonly string[]).includes(value);
}

function isCount(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 0;
}

function isIncident(value: unknown): value is Incident {
  return isRecord(value)
    && typeof value.id === "string"
    && typeof value.title === "string"
    && typeof value.description === "string"
    && isOneOf(SEVERITIES, value.severity)
    && isOneOf(PRIORITIES, value.priority)
    && isOneOf(STATUSES, value.status)
    && typeof value.category === "string"
    && typeof value.source === "string"
    && typeof value.created_at === "string"
    && typeof value.updated_at === "string"
    && (value.closed_at === null || typeof value.closed_at === "string")
    && typeof value.version === "number" && Number.isInteger(value.version) && value.version >= 1
    && Array.isArray(value.allowed_transitions)
    && value.allowed_transitions.every((status) => isOneOf(STATUSES, status));
}

function isPage(value: unknown): value is IncidentPage {
  return isRecord(value)
    && Array.isArray(value.items) && value.items.every(isIncident)
    && isCount(value.total) && isCount(value.limit) && isCount(value.offset);
}

function isTimelineEvent(value: unknown): value is TimelineEvent {
  return isRecord(value)
    && typeof value.id === "string"
    && isOneOf(EVENT_TYPES, value.event_type)
    && typeof value.occurred_at === "string"
    && (value.previous_status === null || isOneOf(STATUSES, value.previous_status))
    && (value.new_status === null || isOneOf(STATUSES, value.new_status))
    && (value.description === null || typeof value.description === "string");
}

function isTimeline(value: unknown): value is Timeline {
  return isRecord(value) && typeof value.incident_id === "string"
    && Array.isArray(value.events) && value.events.every(isTimelineEvent);
}

function isSummary(value: unknown): value is Summary {
  return isRecord(value)
    && isCount(value.total) && isCount(value.open) && isCount(value.investigating)
    && isCount(value.containment) && isCount(value.resolved) && isCount(value.closed)
    && isCount(value.critical_active);
}

function retryAfter(response: Response): number | null {
  const raw = response.headers.get("Retry-After");
  if (raw === null || !/^\d{1,4}$/.test(raw)) return null;
  const seconds = Number(raw);
  return seconds >= 1 && seconds <= 3600 ? seconds : null;
}

async function errorCode(response: Response): Promise<string | null> {
  try {
    const body: unknown = await response.json();
    return isRecord(body) && typeof body.code === "string" ? body.code : null;
  } catch {
    return null;
  }
}

async function call<T>(path: string, guard: (value: unknown) => value is T, init?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  let response: Response;
  try {
    response = await fetch(path, {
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
  if (response.status === 429) throw new RateLimitedError(retryAfter(response));
  if (response.status === 503) {
    // ADR-0025: escrita desligada nesta publicação (sem credencial configurada no backend).
    const code = await errorCode(response);
    if (code === "ADMIN_WRITE_DISABLED") throw new IncidentApiError(503, code);
    throw new ServiceUnavailableError(response.status);
  }
  if (response.status >= 500) throw new ServiceUnavailableError(response.status);
  if (!response.ok) throw new IncidentApiError(response.status, await errorCode(response));
  let parsed: unknown;
  try {
    parsed = await response.json();
  } catch {
    throw new ServiceUnavailableError(response.status);
  }
  if (!guard(parsed)) throw new ServiceUnavailableError(response.status);
  return parsed;
}

const BASE = "/api/v1/admin/incidents";

export function fetchSummary(): Promise<Summary> {
  return call(`${BASE}/summary`, isSummary);
}

export function fetchIncidents(filters: ListFilters): Promise<IncidentPage> {
  const params = new URLSearchParams({ limit: String(filters.limit), offset: String(filters.offset) });
  if (filters.status) params.set("status", filters.status);
  if (filters.severity) params.set("severity", filters.severity);
  if (filters.priority) params.set("priority", filters.priority);
  const query = filters.q.trim();
  if (query) params.set("q", query);
  return call(`${BASE}?${params.toString()}`, isPage);
}

export function fetchIncident(id: string): Promise<Incident> {
  return call(`${BASE}/${encodeURIComponent(id)}`, isIncident);
}

export function fetchTimeline(id: string): Promise<Timeline> {
  return call(`${BASE}/${encodeURIComponent(id)}/timeline`, isTimeline);
}

export function createIncident(input: CreateInput): Promise<Incident> {
  return call(BASE, isIncident, { method: "POST", body: JSON.stringify(input) });
}

export function transitionIncident(
  id: string,
  newStatus: IncidentStatus,
  expectedVersion: number,
  reason: string,
): Promise<Incident> {
  const body: Record<string, unknown> = { new_status: newStatus, expected_version: expectedVersion };
  if (reason.trim()) body.reason = reason.trim();
  return call(`${BASE}/${encodeURIComponent(id)}/transitions`, isIncident, {
    method: "POST",
    body: JSON.stringify(body),
  });
}
