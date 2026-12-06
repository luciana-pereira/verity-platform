// Cliente do simulador EVM isolado (apps/evm-simulator, ADR-0024). URL própria, separada da API
// principal: VITE_EVM_SIMULATOR_API_URL, definida no build. Sem ela, nada é executado e a tela diz
// isso. Nunca há resultado inferido quando o simulador falha, demora ou responde fora do contrato.
import { isRecordValue as isRecord } from "../../api";

export const SIMULATOR_TIMEOUT_MS = 20_000;

export interface SimTx { chain_id: number; from: string; to: string; value: string; data: string }
export interface SimScenario { scenario_id: string; title: string; description: string; transaction: SimTx }
export interface SimParticipant { address: string; label: string }
export interface SimToken { address: string; symbol: string; decimals: number }
export interface ScenarioList {
  environment: { network: string; chain_id: number; public_blockchain: boolean };
  token: SimToken;
  participants: SimParticipant[];
  scenarios: SimScenario[];
}
export interface SimAccount { address: string; label: string; native_wei: string; token_units: string }
export interface SimAllowance { owner: string; spender: string; token_units: string; unlimited: string }
export interface SimState { accounts: SimAccount[]; allowances: SimAllowance[] }
export interface SimChange { kind: "TOKEN_BALANCE" | "NATIVE_BALANCE" | "ALLOWANCE"; account: string; spender?: string; before: string; after: string }
export interface SimLog { event: "Transfer" | "Approval"; value: string; [role: string]: string }
export interface SimulationResult {
  environment: { network: string; chain_id: number; public_blockchain: false; state_restored: true };
  transaction: { hash: string; from: string; to: string; value: string; data: string; function: string; executed_on: "ANVIL_LOCAL" };
  receipt: { status: "SUCCESS" | "REVERTED"; block_number: string; gas_used: string; logs: SimLog[] };
  token: SimToken;
  before: SimState;
  after: SimState;
  changes: SimChange[];
  limitations: string[];
}

export type SimOutcome<T> =
  | { kind: "ok"; data: T }
  | { kind: "rejected"; code: string }
  | { kind: "unavailable"; reason: "NOT_CONFIGURED" | "STARTING" | "UNAVAILABLE" | "BUSY" | "RATE_LIMITED" | "TIMEOUT" | "INVALID_RESPONSE" };

const DIGITS = /^(0|[1-9][0-9]*)$/;
const HASH = /^0x[0-9a-fA-F]{64}$/;
const ADDRESS = /^0x[0-9a-fA-F]{40}$/;

/** Remove `char` repetido no fim, em tempo linear (sem regex sujeita a backtracking). */
function trimTrailing(value: string, char: string): string {
  let end = value.length;
  while (end > 0 && value[end - 1] === char) end -= 1;
  return value.slice(0, end);
}

/** Separa milhares com "." numa sequência só de dígitos, da direita para a esquerda. */
function groupThousands(digits: string): string {
  const head = digits.length % 3 || 3;
  const groups = [digits.slice(0, head)];
  for (let i = head; i < digits.length; i += 3) groups.push(digits.slice(i, i + 3));
  return groups.join(".");
}

/** URL base validada: https, ou http só para localhost/127.0.0.1 (desenvolvimento). */
export function simulatorBaseUrl(raw: string | undefined = import.meta.env.VITE_EVM_SIMULATOR_API_URL): string | null {
  if (!raw) return null;
  try {
    const url = new URL(raw);
    const local = url.hostname === "localhost" || url.hostname === "127.0.0.1";
    if (url.protocol !== "https:" && !(url.protocol === "http:" && local)) return null;
    if (url.username || url.password || url.search || url.hash) return null;
    return url.origin + trimTrailing(url.pathname, "/");
  } catch {
    return null;
  }
}

function isState(value: unknown): value is SimState {
  return isRecord(value) && Array.isArray(value.accounts) && Array.isArray(value.allowances)
    && value.accounts.every((a) => isRecord(a) && typeof a.address === "string" && ADDRESS.test(a.address)
      && typeof a.label === "string" && typeof a.native_wei === "string" && DIGITS.test(a.native_wei)
      && typeof a.token_units === "string" && DIGITS.test(a.token_units))
    && value.allowances.every((a) => isRecord(a) && typeof a.owner === "string" && typeof a.spender === "string"
      && typeof a.token_units === "string" && DIGITS.test(a.token_units));
}

export function isSimulationResult(value: unknown): value is SimulationResult {
  if (!isRecord(value)) return false;
  const { environment: env, transaction: tx, receipt } = value;
  return isRecord(env) && env.chain_id === 31337 && env.public_blockchain === false && env.state_restored === true
    && isRecord(tx) && typeof tx.hash === "string" && HASH.test(tx.hash) && tx.executed_on === "ANVIL_LOCAL"
    && typeof tx.function === "string"
    && isRecord(receipt) && (receipt.status === "SUCCESS" || receipt.status === "REVERTED")
    && typeof receipt.block_number === "string" && DIGITS.test(receipt.block_number)
    && typeof receipt.gas_used === "string" && Array.isArray(receipt.logs)
    && isRecord(value.token) && typeof value.token.decimals === "number"
    && isState(value.before) && isState(value.after)
    && Array.isArray(value.changes) && value.changes.every((c) => isRecord(c)
      && ["TOKEN_BALANCE", "NATIVE_BALANCE", "ALLOWANCE"].includes(c.kind as string)
      && typeof c.before === "string" && DIGITS.test(c.before) && typeof c.after === "string" && DIGITS.test(c.after))
    && Array.isArray(value.limitations);
}

export function isScenarioList(value: unknown): value is ScenarioList {
  return isRecord(value) && isRecord(value.environment) && value.environment.chain_id === 31337
    && value.environment.public_blockchain === false
    && isRecord(value.token) && typeof value.token.decimals === "number"
    && Array.isArray(value.participants) && Array.isArray(value.scenarios)
    && value.scenarios.every((s) => isRecord(s) && typeof s.scenario_id === "string" && typeof s.title === "string"
      && isRecord(s.transaction) && s.transaction.chain_id === 31337 && typeof s.transaction.data === "string");
}

async function request<T>(path: string, init: RequestInit, guard: (v: unknown) => v is T,
  baseUrl: string | null, fetcher: typeof fetch, timeoutMs = SIMULATOR_TIMEOUT_MS): Promise<SimOutcome<T>> {
  if (!baseUrl) return { kind: "unavailable", reason: "NOT_CONFIGURED" };
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetcher(baseUrl + path, { ...init, signal: controller.signal, credentials: "omit", cache: "no-store" });
    let body: unknown = null;
    try { body = await response.json(); } catch { body = null; }
    if (response.ok) return guard(body) ? { kind: "ok", data: body } : { kind: "unavailable", reason: "INVALID_RESPONSE" };
    const code = isRecord(body) && typeof body.error === "string" ? body.error : "";
    if (response.status === 422 && code) return { kind: "rejected", code };
    if (response.status === 429) return { kind: "unavailable", reason: "RATE_LIMITED" };
    if (code === "SIMULATOR_BUSY") return { kind: "unavailable", reason: "BUSY" };
    if (isRecord(body) && body.status === "STARTING") return { kind: "unavailable", reason: "STARTING" };
    return { kind: "unavailable", reason: "UNAVAILABLE" };
  } catch (error) {
    const aborted = error instanceof DOMException && error.name === "AbortError";
    return { kind: "unavailable", reason: aborted ? "TIMEOUT" : "UNAVAILABLE" };
  } finally {
    clearTimeout(timer);
  }
}

export interface SimHealth { status: "OK"; anvil: "OK"; chain_id: 31337 }
export function isHealthy(value: unknown): value is SimHealth {
  return isRecord(value) && value.status === "OK" && value.anvil === "OK" && value.chain_id === 31337;
}
/** GET /health. Página HTML ou corpo fora do contrato (spin-up do provedor) vira `INVALID_RESPONSE`. */
export function checkHealth(baseUrl = simulatorBaseUrl(), fetcher: typeof fetch = fetch,
  timeoutMs = HEALTH_TIMEOUT_MS): Promise<SimOutcome<SimHealth>> {
  return request("/health", { method: "GET" }, isHealthy, baseUrl, fetcher, timeoutMs);
}

/** Espera total, em ms, para o simulador acordar (o Render free leva cerca de um minuto). */
export const WAKE_BUDGET_MS = 90_000;
/** Tempo máximo de cada consulta a /health durante a espera. */
export const HEALTH_TIMEOUT_MS = 15_000;
/** Pausas entre consultas a /health: progressivas, sem passar do orçamento total. */
export const WAKE_DELAYS_MS = [2_000, 4_000, 8_000, 15_000] as const;
// Durante a espera, estas respostas podem ser o serviço acordando: tenta de novo.
const RETRIABLE = new Set(["STARTING", "UNAVAILABLE", "TIMEOUT", "INVALID_RESPONSE", "BUSY"]);

export interface ConnectOptions {
  fetcher?: typeof fetch;
  sleep?: (ms: number) => Promise<void>;
  now?: () => number;
  budgetMs?: number;
  /** Chamado quando a primeira consulta falha e começa a espera ("inicializando"). */
  onStarting?: () => void;
  isCancelled?: () => boolean;
}

const defaultSleep = (ms: number) => new Promise<void>((resolve) => { setTimeout(resolve, ms); });

/**
 * Conecta ao simulador: consulta /health com espera progressiva (até `budgetMs`) e, quando ele
 * responde, carrega o catálogo de cenários. Só faz GET: nunca envia nem repete uma execução.
 * Esgotado o prazo ainda inicializando, o resultado é `TIMEOUT`.
 */
export async function connectSimulator(baseUrl = simulatorBaseUrl(), options: ConnectOptions = {}): Promise<SimOutcome<ScenarioList>> {
  if (!baseUrl) return { kind: "unavailable", reason: "NOT_CONFIGURED" };
  const fetcher = options.fetcher ?? fetch;
  const sleep = options.sleep ?? defaultSleep;
  const now = options.now ?? (() => Date.now());
  const budget = options.budgetMs ?? WAKE_BUDGET_MS;
  const started = now();
  for (let attempt = 0; ; attempt += 1) {
    // Cada consulta cabe no que resta do orçamento (mínimo de 1 s).
    const remaining = budget - (now() - started);
    const health = await checkHealth(baseUrl, fetcher, Math.max(1_000, Math.min(HEALTH_TIMEOUT_MS, remaining)));
    if (options.isCancelled?.()) return { kind: "unavailable", reason: "UNAVAILABLE" };
    if (health.kind === "ok") return fetchScenarios(baseUrl, fetcher);
    if (health.kind === "rejected") return { kind: "unavailable", reason: "INVALID_RESPONSE" };
    if (!RETRIABLE.has(health.reason)) return health;
    const delay = WAKE_DELAYS_MS[Math.min(attempt, WAKE_DELAYS_MS.length - 1)]!;
    if (now() - started + delay > budget) {
      // Ainda acordando ao fim do prazo (inicializando, sem resposta ou página do provedor): TIMEOUT.
      const waking = health.reason === "STARTING" || health.reason === "TIMEOUT" || health.reason === "INVALID_RESPONSE";
      return { kind: "unavailable", reason: waking ? "TIMEOUT" : health.reason };
    }
    if (attempt === 0) options.onStarting?.();
    await sleep(delay);
    if (options.isCancelled?.()) return { kind: "unavailable", reason: "UNAVAILABLE" };
  }
}

export function fetchScenarios(baseUrl = simulatorBaseUrl(), fetcher: typeof fetch = fetch): Promise<SimOutcome<ScenarioList>> {
  return request("/api/v1/scenarios", { method: "GET" }, isScenarioList, baseUrl, fetcher);
}

export function runSimulation(tx: SimTx, baseUrl = simulatorBaseUrl(), fetcher: typeof fetch = fetch): Promise<SimOutcome<SimulationResult>> {
  return request("/api/v1/simulations", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(tx),
  }, isSimulationResult, baseUrl, fetcher);
}

/** Inteiro em unidade mínima para texto com casas decimais, sem `float`. */
export function formatUnits(raw: string, decimals: number, unit: string): string {
  if (raw === "115792089237316195423570985008687907853269984665640564039457584007913129639935") {
    return `ilimitado (${unit})`;
  }
  const value = BigInt(raw);
  const base = 10n ** BigInt(decimals);
  const whole = groupThousands((value / base).toString());
  const fraction = trimTrailing((value % base).toString().padStart(decimals, "0"), "0").slice(0, 6);
  return `${whole}${fraction ? "," + fraction : ""} ${unit}`;
}
