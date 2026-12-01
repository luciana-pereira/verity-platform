// Cliente de POST /api/v1/transactions/analyses
// (apps/backend/src/verity/transaction_intelligence/presentation/api.py). Inteiros chegam como texto.
import { isRecordValue as isRecord, postJson } from "../../api";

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

export interface AnalysisResult {
  result: "ANALYZED";
  mode: "STATIC" | "SIMULATED";
  abi_catalog_version: string;
  ruleset_version: string;
  transaction: { chain_id: number; from: string; to: string; value: string; calldata_bytes: number };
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
    && Array.isArray(value.limitations) && typeof value.simulation === "string";
}

export function analyzeTransaction(request: AnalysisRequest): Promise<AnalysisResponse> {
  return postJson("/api/v1/transactions/analyses", request, isAnalysisResponse);
}
