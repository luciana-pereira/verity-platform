// Cliente de POST /api/v1/transactions/analyses
// (apps/backend/src/verity/transaction_intelligence/presentation/api.py). Inteiros chegam como texto.
import { getJson, isRecordValue as isRecord, postJson } from "../../api";
import { publishAnalysisContext } from "../lina-chat/analysisContext";

export type Outcome = "TRIGGERED" | "NOT_TRIGGERED" | "NOT_EVALUATED";
export type Level = "INFO" | "CAUTION" | "HIGH" | "UNDETERMINED";

export interface Finding {
  rule_id: string;
  rule_version: string;
  outcome: Outcome;
  level: Level;
  reason_code: string;
  evidence: { source: string; fields: Record<string, string> }[];
}

export interface DecodedCall {
  decoding_status: string;
  function_id: string | null;
  signature: string | null;
  selector: string | null;
  semantic_type: string | null;
  semantics_confirmed: boolean;
  profile_required: boolean;
  params: { name: string; type: string; value: string }[];
}

// Quantidade: `raw` em unidade mínima (texto, sem perda de precisão); `display` só quando os
// decimais são conhecidos (perfil do contrato ou moeda nativa da rede).
export interface AmountView {
  raw: string;
  display: string | null;
  unit: string | null;
}
export interface PermissionView {
  kind: "TOKEN_ALLOWANCE" | "OPERATOR_FOR_ALL" | "OPERATOR_REVOKED" | "ALLOWANCE_CONSUMED";
  owner: string;
  grantee: string;
  contract: string;
  amount: AmountView | null;
  unlimited: boolean;
  confirmed: boolean;
}
export interface MovementView {
  kind: "TOKEN" | "NATIVE";
  from: string;
  to: string;
  contract: string | null;
  amount: AmountView;
  confirmed: boolean;
}
export interface NetworkView {
  chain_id: number;
  name: string;
  native_symbol: string;
  native_decimals: number;
  environment: string;
}
export interface AnalysisResult {
  result: "ANALYZED";
  mode: "STATIC" | "SIMULATED";
  abi_catalog_version: string;
  ruleset_version: string;
  transaction: {
    chain_id: number; from: string; to: string; value: string; calldata_bytes: number;
    value_display?: string | null; value_unit?: string | null;
  };
  network?: NetworkView | null;
  contract?: { address: string; profile: { standard: string; symbol: string; decimals: number | null } | null };
  permissions?: PermissionView[];
  movements?: MovementView[];
  call: DecodedCall;
  findings: Finding[];
  summary: { highest_level: string; undetermined: boolean; not_evaluated: string[] };
  simulation: string;
  limitations: string[];
  checked_at: string;
}

export interface RejectedResult {
  result: "REJECTED";
  reason_codes: string[];
  field: string;
  checked_at: string;
}

export type AnalysisResponse = AnalysisResult | RejectedResult;

export interface AnalysisRequest {
  chain_id: number;
  from: string;
  to: string;
  value: string;
  data: string;
  simulate: boolean;
}

const OUTCOMES: readonly unknown[] = ["TRIGGERED", "NOT_TRIGGERED", "NOT_EVALUATED"];
const LEVELS: readonly unknown[] = ["INFO", "CAUTION", "HIGH", "UNDETERMINED"];
const SUMMARY_LEVELS: readonly unknown[] = ["INFO", "CAUTION", "HIGH", "NONE_TRIGGERED"];

function isFinding(value: unknown): value is Finding {
  return isRecord(value) && typeof value.rule_id === "string" && OUTCOMES.includes(value.outcome)
    && LEVELS.includes(value.level) && typeof value.reason_code === "string"
    && Array.isArray(value.evidence);
}

// Conferência do contrato: uma resposta fora dele vira "não foi possível analisar", nunca um resultado.
export function isAnalysisResponse(value: unknown): value is AnalysisResponse {
  if (!isRecord(value)) return false;
  if (value.result === "REJECTED") {
    return Array.isArray(value.reason_codes) && typeof value.field === "string";
  }
  return value.result === "ANALYZED"
    && (value.mode === "STATIC" || value.mode === "SIMULATED")
    && isRecord(value.call) && Array.isArray(value.call.params)
    && Array.isArray(value.findings) && value.findings.length > 0 && value.findings.every(isFinding)
    && isRecord(value.summary) && SUMMARY_LEVELS.includes(value.summary.highest_level)
    && typeof value.summary.undetermined === "boolean"
    && isRecord(value.transaction) && typeof value.transaction.value === "string"
    && Array.isArray(value.limitations) && typeof value.simulation === "string"
    // Campos novos são opcionais, mas, se vierem, precisam estar no formato esperado.
    && (value.permissions === undefined || Array.isArray(value.permissions))
    && (value.movements === undefined || Array.isArray(value.movements));
}

export async function analyzeTransaction(request: AnalysisRequest): Promise<AnalysisResponse> {
  const result = await postJson("/api/v1/transactions/analyses", request, isAnalysisResponse);
  // ADR-0027, Fase 4: só existe com a Lina conversacional ligada no servidor.
  publishAnalysisContext(result, "TRANSACTION_ANALYSIS");
  return result;
}

// ---- Redes e consulta on-chain somente leitura (ADR-0005 emenda D3, ADR-0020) ----

export type ReadAvailability = "AVAILABLE" | "NOT_CONFIGURED" | "TEMPORARILY_UNAVAILABLE" | "LOCAL_ONLY";
export interface NetworkInfo extends NetworkView { read: ReadAvailability }
export interface NetworkList { networks: NetworkInfo[] }

const READS: readonly unknown[] = ["AVAILABLE", "NOT_CONFIGURED", "TEMPORARILY_UNAVAILABLE", "LOCAL_ONLY"];

export function isNetworkList(value: unknown): value is NetworkList {
  return isRecord(value) && Array.isArray(value.networks) && value.networks.length > 0
    && value.networks.every((n) => isRecord(n) && Number.isInteger(n.chain_id) && typeof n.name === "string"
      && typeof n.native_symbol === "string" && Number.isInteger(n.native_decimals)
      && (n.environment === "LOCAL_TEST" || n.environment === "PUBLIC_MAINNET") && READS.includes(n.read));
}

export function fetchNetworks(): Promise<NetworkList> {
  return getJson("/api/v1/transactions/networks", isNetworkList);
}

export interface OnChainEvent {
  kind: "TRANSFER" | "APPROVAL" | "APPROVAL_FOR_ALL";
  contract: string;
  amount: string | null;
  token_id: string | null;
  approved: boolean | null;
  [role: string]: string | boolean | null;
}
export interface OnChainFacts {
  status: "SUCCESS" | "REVERTED" | "PENDING";
  block_number: string | null;
  latest_block: string;
  confirmations: string | null;
  from: string;
  to: string | null;
  value: string;
  value_display: string;
  value_unit: string;
  nonce: string;
  gas_used: string | null;
  destination_has_code: boolean | null;
  rpc_role: "PRIMARY" | "SECONDARY";
  attempts: number;
  duration_ms: number;
}
interface LookupBase {
  source: "PUBLIC_NETWORK_READ";
  network: NetworkView;
  tx_hash: string;
  limitations: string[];
  checked_at: string;
}
export interface LookupFound extends LookupBase {
  result: "FOUND";
  on_chain: OnChainFacts;
  events: OnChainEvent[];
  unknown_logs: number;
  analysis: AnalysisResult | null;
  // ADR-0021: decodificação auxiliar; validada à parte por `isExternalDecoding`.
  external_decoding?: unknown;
}
export interface LookupNotFound extends LookupBase { result: "NOT_FOUND" }
export interface LookupUnavailable extends LookupBase { result: "UNAVAILABLE"; reason_codes: string[] }
export type LookupResponse = LookupFound | LookupNotFound | LookupUnavailable | RejectedResult;

const DIGITS = /^(0|[1-9][0-9]*)$/;

export function isLookupResponse(value: unknown): value is LookupResponse {
  if (!isRecord(value)) return false;
  if (value.result === "REJECTED") return Array.isArray(value.reason_codes) && typeof value.field === "string";
  const base = value.source === "PUBLIC_NETWORK_READ" && isRecord(value.network)
    && typeof value.tx_hash === "string" && Array.isArray(value.limitations);
  if (!base) return false;
  if (value.result === "NOT_FOUND") return true;
  if (value.result === "UNAVAILABLE") return Array.isArray(value.reason_codes);
  if (value.result !== "FOUND") return false;
  const chain = value.on_chain;
  return isRecord(chain) && ["SUCCESS", "REVERTED", "PENDING"].includes(chain.status as string)
    && typeof chain.from === "string" && typeof chain.value === "string" && DIGITS.test(chain.value)
    && typeof chain.latest_block === "string" && (chain.rpc_role === "PRIMARY" || chain.rpc_role === "SECONDARY")
    && Array.isArray(value.events) && typeof value.unknown_logs === "number"
    && (value.analysis === null || isAnalysisResponse(value.analysis));
}

export async function lookupTransaction(chainId: number, txHash: string): Promise<LookupResponse> {
  const result = await postJson("/api/v1/transactions/lookups", { chain_id: chainId, tx_hash: txHash }, isLookupResponse);
  publishAnalysisContext(result, "TRANSACTION_LOOKUP");
  return result;
}
