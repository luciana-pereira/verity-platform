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
  // origin (D-TX-5): STATIC_ANALYSIS, TRUST_REGISTRY ou SIMULATION. Ausente em respostas antigas.
  evidence: { source: string; origin?: string; fields: Record<string, string> }[];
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
// Reconhecimento de contrapartes (design §7): só pelas entradas WALLET do registro assinado. O
// rótulo só existe com KNOWN e é o texto assinado pela instituição; nada é inferido no cliente.
export type RecognitionStatus = "KNOWN" | "UNKNOWN" | "REVOKED" | "UNAVAILABLE";
export interface CounterpartyView {
  role: string;
  address: string;
  recognition: RecognitionStatus;
  label: string | null;
  registry_version: { trust_epoch: number; sequence: number } | null;
}
const RECOGNITIONS: readonly unknown[] = ["KNOWN", "UNKNOWN", "REVOKED", "UNAVAILABLE"];
function isCounterparty(value: unknown): value is CounterpartyView {
  return isRecord(value) && typeof value.role === "string" && typeof value.address === "string"
    && RECOGNITIONS.includes(value.recognition)
    && (value.label === null || (typeof value.label === "string" && value.recognition === "KNOWN"));
}
export type ProfileStatus = "PROFILE_MATCHED" | "PROFILE_NOT_CHECKED" | "PROFILE_CODE_MISMATCH" | "PROFILE_STALE" | "NO_PROFILE";
// Campos além de padrão, símbolo e decimais são opcionais para aceitar respostas anteriores.
export interface ContractProfileView {
  standard: string;
  symbol: string;
  decimals: number | null;
  profile_id?: string;
  profile_version?: string;
  chain_id?: number;
  origin?: string;
  source?: string;
  reviewed_at?: string;
  review_valid_until?: string;
  legitimacy?: string;
  code_checked?: boolean;
}
// Evidência da simulação obtida pelo backend no simulador isolado (D-TX-5). Sempre simulação
// local: nunca execução real nem dado de rede pública. O cliente não envia nem altera isso.
export interface SimulationChange { account: string; role: string; before: string; after: string; delta: string }
export interface SimulationEvidenceView {
  origin: "SIMULATION";
  executed_on: string;
  chain_id: number;
  real_execution: false;
  on_chain_observation: false;
  state_restored: true;
  evidence_version: string;
  local_tx_hash: string;
  receipt: { status: "SUCCESS" | "REVERTED"; block_number: string; gas_used: string; effective_gas_price: string; fee_wei: string };
  native_breakdown: { value_wei: string; fee_wei: string };
  target: { address: string; has_code: boolean; code_hash: string | null };
  state_contract: { address: string; symbol: string; decimals: number };
  token_changes: SimulationChange[];
  native_changes: SimulationChange[];
  allowance_changes: { owner: string; spender: string; owner_role: string; spender_role: string; before: string; after: string }[];
  events: { kind: "TRANSFER" | "APPROVAL"; first: string; second: string; value: string }[];
}
function isSimulationEvidence(value: unknown): value is SimulationEvidenceView {
  return isRecord(value) && value.origin === "SIMULATION" && value.real_execution === false
    && value.on_chain_observation === false && value.state_restored === true
    && isRecord(value.receipt) && (value.receipt.status === "SUCCESS" || value.receipt.status === "REVERTED")
    && typeof value.receipt.fee_wei === "string" && isRecord(value.target) && isRecord(value.state_contract)
    && Array.isArray(value.token_changes) && Array.isArray(value.native_changes)
    && Array.isArray(value.allowance_changes) && Array.isArray(value.events);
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
  // Perfil técnico (ADR-0016): só vem quando aplicado (PROFILE_MATCHED). Não atesta legitimidade.
  contract?: { address: string; profile_status?: ProfileStatus; profile: ContractProfileView | null };
  permissions?: PermissionView[];
  movements?: MovementView[];
  call: DecodedCall;
  findings: Finding[];
  summary: { highest_level: string; undetermined: boolean; not_evaluated: string[] };
  simulation: string;
  limitations: string[];
  // null ou ausente: consulta de reconhecimento não ligada no servidor (RuleSet 1.0.0).
  counterparties?: CounterpartyView[] | null;
  simulation_reason?: string | null;
  simulation_evidence?: SimulationEvidenceView | null;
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
    && (value.movements === undefined || Array.isArray(value.movements))
    && (value.counterparties === undefined || value.counterparties === null
      || (Array.isArray(value.counterparties) && value.counterparties.every(isCounterparty)))
    // Modo simulado só com evidência válida do backend; evidência só com modo simulado.
    && (value.simulation_evidence === undefined || value.simulation_evidence === null
      ? value.mode === "STATIC"
      : isSimulationEvidence(value.simulation_evidence) && value.mode === "SIMULATED");
}

// Com simulação, o backend espera o simulador isolado (até 15 s por padrão); a tela espera mais.
export const SIMULATED_ANALYSIS_TIMEOUT_MS = 25_000;
export async function analyzeTransaction(request: AnalysisRequest): Promise<AnalysisResponse> {
  const result = await postJson("/api/v1/transactions/analyses", request, isAnalysisResponse,
    request.simulate ? SIMULATED_ANALYSIS_TIMEOUT_MS : undefined);
  // ADR-0027, Fase 4: só existe com a Lina conversacional ligada no servidor.
  publishAnalysisContext(result, "TRANSACTION_ANALYSIS");
  return result;
}

// ---- Redes e consulta on-chain somente leitura (ADR-0005 emenda D3, ADR-0020) ----

// DISABLED (ADR-0026): rede fora de EVM_RPC_ENABLED_CHAINS; não recebe consultas.
export type ReadAvailability = "AVAILABLE" | "NOT_CONFIGURED" | "TEMPORARILY_UNAVAILABLE" | "DISABLED" | "LOCAL_ONLY";
// `enabled` e `configured` (ADR-0026) são null na rede local e opcionais para versões anteriores.
export interface NetworkInfo extends NetworkView { read: ReadAvailability; enabled?: boolean | null; configured?: boolean | null }
export interface NetworkList { networks: NetworkInfo[] }

const READS: readonly unknown[] = ["AVAILABLE", "NOT_CONFIGURED", "TEMPORARILY_UNAVAILABLE", "DISABLED", "LOCAL_ONLY"];
const optionalFlag = (value: unknown) => value === undefined || value === null || typeof value === "boolean";

export function isNetworkList(value: unknown): value is NetworkList {
  return isRecord(value) && Array.isArray(value.networks) && value.networks.length > 0
    && value.networks.every((n) => isRecord(n) && Number.isInteger(n.chain_id) && typeof n.name === "string"
      && typeof n.native_symbol === "string" && Number.isInteger(n.native_decimals)
      && (n.environment === "LOCAL_TEST" || n.environment === "PUBLIC_MAINNET") && READS.includes(n.read)
      && optionalFlag(n.enabled) && optionalFlag(n.configured));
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
export const ON_CHAIN_STATUSES = ["SUCCESS", "REVERTED", "PENDING", "RECEIPT_UNAVAILABLE", "STATUS_NOT_REPORTED"] as const;
export type OnChainStatus = (typeof ON_CHAIN_STATUSES)[number];
export interface OnChainFacts {
  // RECEIPT_UNAVAILABLE: incluída num bloco, sem receipt fornecido pelo provedor.
  // STATUS_NOT_REPORTED: receipt sem `status` (anterior à atualização Byzantium, 2017).
  status: OnChainStatus;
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
  // ADR-0026: gás e taxas em wei (texto decimal) e cabeçalho do bloco. Opcionais para versões
  // anteriores do backend; null quando a rede não informou o campo.
  tx_type?: number | null;
  gas_limit?: string | null;
  gas_price?: string | null;
  max_fee_per_gas?: string | null;
  max_priority_fee_per_gas?: string | null;
  effective_gas_price?: string | null;
  execution_fee?: string | null;
  execution_fee_display?: string | null;
  l1_fee?: string | null;
  fee_unit?: string;
  block?: OnChainBlock | null;
}
export interface OnChainBlock {
  number: string;
  hash: string;
  timestamp: string;
  time: string;
  gas_used: string;
  gas_limit: string;
  transaction_count: number;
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
  // false: sem receipt, os eventos são desconhecidos (a lista vazia não quer dizer "nenhum").
  // Ausente em versões anteriores do backend.
  events_available?: boolean;
  analysis: AnalysisResult | null;
  // ADR-0021: decodificação auxiliar; validada à parte por `isExternalDecoding`.
  external_decoding?: unknown;
}
export interface LookupNotFound extends LookupBase { result: "NOT_FOUND" }
export interface LookupUnavailable extends LookupBase { result: "UNAVAILABLE"; reason_codes: string[] }
export type LookupResponse = LookupFound | LookupNotFound | LookupUnavailable | RejectedResult;

const DIGITS = /^(0|[1-9][0-9]*)$/;
const BLOCK_HASH = /^0x[0-9a-f]{64}$/;
const WEI_FIELDS = ["gas_limit", "gas_price", "max_fee_per_gas", "max_priority_fee_per_gas",
  "effective_gas_price", "execution_fee", "l1_fee"] as const;

function optionalDigits(value: unknown): boolean {
  return value === undefined || value === null || (typeof value === "string" && DIGITS.test(value));
}

function isBlock(value: unknown): boolean {
  if (value === undefined || value === null) return true;
  return isRecord(value) && typeof value.number === "string" && DIGITS.test(value.number)
    && typeof value.hash === "string" && BLOCK_HASH.test(value.hash) && typeof value.time === "string"
    && typeof value.gas_used === "string" && DIGITS.test(value.gas_used)
    && typeof value.gas_limit === "string" && DIGITS.test(value.gas_limit)
    && Number.isInteger(value.transaction_count);
}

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
  return isRecord(chain) && (ON_CHAIN_STATUSES as readonly unknown[]).includes(chain.status)
    && (value.events_available === undefined || typeof value.events_available === "boolean")
    && typeof chain.from === "string" && typeof chain.value === "string" && DIGITS.test(chain.value)
    && typeof chain.latest_block === "string" && (chain.rpc_role === "PRIMARY" || chain.rpc_role === "SECONDARY")
    && WEI_FIELDS.every((key) => optionalDigits(chain[key])) && isBlock(chain.block)
    && Array.isArray(value.events) && typeof value.unknown_logs === "number"
    && (value.analysis === null || isAnalysisResponse(value.analysis));
}

export async function lookupTransaction(chainId: number, txHash: string): Promise<LookupResponse> {
  const result = await postJson("/api/v1/transactions/lookups", { chain_id: chainId, tx_hash: txHash }, isLookupResponse);
  publishAnalysisContext(result, "TRANSACTION_LOOKUP");
  return result;
}
