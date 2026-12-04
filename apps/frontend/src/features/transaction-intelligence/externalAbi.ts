// Decodificação auxiliar por ABI externa (ADR-0021). Só exibição: a classificação de risco, o
// nível e os motivos continuam vindo da análise determinística (catálogo fechado do ADR-0016).
const ADDRESS = /^0x[0-9a-fA-F]{40}$/;
const CODE = /^[A-Z][A-Z0-9_]{1,63}$/;
const STATUSES = ["DECODED_WITH_EXTERNAL_ABI", "PARTIAL", "INCONCLUSIVE", "NOT_VERIFIED",
  "SOURCE_UNAVAILABLE", "DISABLED", "NOT_APPLICABLE"] as const;
export type ExternalStatus = (typeof STATUSES)[number];
const MATCHES: readonly unknown[] = ["exact_match", "match", null];

export interface ExternalParam { name: string; type: string; value: string | boolean }
export interface ExternalDecoding {
  status: ExternalStatus;
  source: "SOURCIFY";
  label: "EXTERNAL_SOURCE_SOURCIFY";
  auxiliary: true;
  chain_id: number;
  contract: string;
  abi_address: string | null;
  match: "exact_match" | "match" | null;
  runtime_match: "exact_match" | "match" | null;
  creation_match: "exact_match" | "match" | null;
  bytecode_hash: string | null;
  checked_at: string;
  function: { name: string; signature: string; selector: string } | null;
  params: ExternalParam[];
  proxy: { standard: string; implementation: string | null; beacon: string | null; admin: string | null } | null;
  reasons: string[];
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
function isAddressOrNull(value: unknown): boolean {
  return value === null || (typeof value === "string" && ADDRESS.test(value));
}
function isShortText(value: unknown, max = 200): value is string {
  return typeof value === "string" && value.length <= max;
}

/** Contrato estrito: qualquer desvio faz o bloco simplesmente não aparecer. */
export function isExternalDecoding(value: unknown): value is ExternalDecoding {
  if (!isRecord(value) || !STATUSES.includes(value.status as ExternalStatus)) return false;
  if (value.source !== "SOURCIFY" || value.label !== "EXTERNAL_SOURCE_SOURCIFY" || value.auxiliary !== true) return false;
  if (typeof value.chain_id !== "number" || !ADDRESS.test(String(value.contract)) || !isAddressOrNull(value.abi_address)) return false;
  if (![value.match, value.runtime_match, value.creation_match].every((m) => MATCHES.includes(m))) return false;
  if (!isShortText(value.checked_at, 40) || !Array.isArray(value.reasons)
    || !value.reasons.every((r) => typeof r === "string" && CODE.test(r))) return false;
  const fn = value.function;
  if (fn !== null && !(isRecord(fn) && isShortText(fn.name, 64) && isShortText(fn.signature, 2000) && isShortText(fn.selector, 10))) return false;
  if (!Array.isArray(value.params) || value.params.length > 32 || !value.params.every((p) => isRecord(p)
    && isShortText(p.name, 64) && isShortText(p.type, 16) && (typeof p.value === "boolean" || isShortText(p.value, 100)))) return false;
  const proxy = value.proxy;
  return proxy === null || (isRecord(proxy) && proxy.standard === "EIP-1967"
    && isAddressOrNull(proxy.implementation) && isAddressOrNull(proxy.beacon) && isAddressOrNull(proxy.admin));
}

export const MATCH_TEXT: Record<string, string> = {
  exact_match: "correspondência exata (exact_match): o código-fonte e os metadados publicados geram exatamente o bytecode da rede",
  match: "correspondência parcial (match): o código-fonte gera o bytecode, mas os metadados não são idênticos",
};

export const STATUS_TEXT: Record<ExternalStatus, string> = {
  DECODED_WITH_EXTERNAL_ABI: "Parâmetros nomeados com a ABI publicada no Sourcify.",
  PARTIAL: "Decodificação parcial: a ABI externa não descreve esta chamada de forma utilizável.",
  INCONCLUSIVE: "Decodificação inconclusiva: os dados da fonte externa ou da rede não puderam ser confirmados.",
  NOT_VERIFIED: "Contrato não encontrado como verificado no Sourcify. Isso não indica fraude nem segurança; só não há ABI publicada para usar.",
  SOURCE_UNAVAILABLE: "Fonte externa indisponível no momento. A análise acima não depende dela.",
  DISABLED: "",
  NOT_APPLICABLE: "",
};

export const REASON_TEXT: Record<string, string> = {
  SOURCIFY_PARTIAL_MATCH: "A correspondência informada é parcial (match), não exata.",
  SOURCIFY_INSUFFICIENT_MATCH: "Não há correspondência do código em execução (runtime); a ABI não foi usada.",
  CONTRACT_NOT_VERIFIED_ON_SOURCIFY: "O contrato não está verificado no Sourcify.",
  SELECTOR_NOT_IN_EXTERNAL_ABI: "A função chamada não está na ABI publicada; ela continua sem identificação.",
  AMBIGUOUS_SELECTOR_IN_EXTERNAL_ABI: "A ABI publicada tem mais de uma função para este seletor; nada foi escolhido.",
  EXTERNAL_ABI_UNSUPPORTED_PARAMETER_TYPES: "A função usa tipos de parâmetro que esta decodificação ainda não interpreta (dinâmicos ou compostos).",
  CALLDATA_INCOMPATIBLE_WITH_EXTERNAL_ABI: "Os dados da chamada não batem com a ABI publicada; a decodificação foi descartada.",
  EXTERNAL_ABI_DIVERGES_FROM_CATALOG: "A ABI externa diverge do catálogo da VERITY; vale a decodificação do catálogo.",
  EXTERNAL_ABI_INVALID: "A ABI recebida estava fora do formato aceito e foi descartada.",
  SOURCIFY_RESPONSE_INCONSISTENT: "A resposta da fonte não correspondia à rede ou ao endereço consultados e foi descartada.",
  SOURCIFY_BYTECODE_MISMATCH: "O bytecode informado pela fonte difere do que está na rede; a ABI foi descartada.",
  PROXY_EIP1967_IMPLEMENTATION_USED: "O destino é um proxy EIP-1967; foi usada a ABI do contrato de implementação.",
  IMPLEMENTATION_NOT_DETERMINED: "Não foi possível determinar a implementação do proxy (IMPLEMENTATION_NOT_DETERMINED).",
  BEACON_PROXY_NOT_RESOLVED: "Proxy do tipo beacon: a implementação não é resolvida por esta consulta.",
  PROXY_SLOT_MALFORMED: "Um slot de proxy tinha valor fora do formato de endereço.",
  RPC_STATE_UNAVAILABLE: "Não foi possível ler o código ou os slots do contrato pela rede.",
  SOURCE_TIMEOUT: "A fonte externa não respondeu a tempo.",
  SOURCE_RATE_LIMITED: "A fonte externa pediu para esperar antes de novas consultas.",
  SOURCE_UNAVAILABLE: "A fonte externa não respondeu.",
  SOURCE_TEMPORARILY_DISABLED: "Consultas à fonte externa suspensas por alguns instantes depois de falhas.",
  SOURCE_INVALID_RESPONSE: "A fonte externa respondeu fora do formato esperado.",
};
