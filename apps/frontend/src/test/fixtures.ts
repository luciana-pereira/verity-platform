// Respostas no formato exato dos modelos do backend (VerificationResponse, MessageResponse).
import type { MessageResponse, VerificationResponse } from "../api";

export const recognized: VerificationResponse = {
  state: "RECOGNIZED",
  reason_codes: ["EXACT_MATCH"],
  registry_version: { trust_epoch: 1, sequence: 2 },
  checked_at: "2026-11-30T15:00:00Z",
  next_safe_action: "Ação segura vinda do backend (reconhecido).",
  reference_code: null,
};

export const lookalike: VerificationResponse = {
  state: "NOT_RECOGNIZED",
  reason_codes: ["NO_MATCH", "LOOKALIKE_SUSPECTED", "MIXED_SCRIPT"],
  registry_version: { trust_epoch: 1, sequence: 2 },
  checked_at: "2026-11-30T15:00:00Z",
  next_safe_action: "Ação segura vinda do backend (não reconhecido).",
  reference_code: null,
};

export const unable: VerificationResponse = {
  state: "UNABLE_TO_CONFIRM",
  reason_codes: ["REGISTRY_UNAVAILABLE"],
  registry_version: null,
  checked_at: "2026-11-30T15:00:00Z",
  next_safe_action: "Ação segura vinda do backend (indisponível).",
  reference_code: null,
};

export const codeRecognized: VerificationResponse = {
  ...recognized,
  next_safe_action: "Ação segura vinda do backend (código).",
  reference_code: {
    display_label: "Atualização cadastral",
    bound_channels: [
      { channel_type: "URL_ORIGIN", value: "https://glina.example", display_label: "Portal", state: "RECOGNIZED", reason_code: "EXACT_MATCH" },
      { channel_type: "EMAIL", value: "antigo@glina.example", display_label: "E-mail antigo", state: "NOT_RECOGNIZED", reason_code: "CHANNEL_REVOKED" },
    ],
  },
};

export const message: MessageResponse = {
  items: [
    { ...recognized, input_type: "URL_ORIGIN", value_normalized: "https://glina.example", start: 10, end: 31 },
    { ...lookalike, input_type: "URL_ORIGIN", value_normalized: "https://xn--gln-tdd.example", start: 40, end: 60 },
  ],
  notices: [],
  state: null,
  checked_at: "2026-11-30T15:00:00Z",
  next_safe_action: "Ação segura vinda do backend (mensagem).",
};

export const emptyMessage: MessageResponse = {
  items: [],
  notices: ["NO_IDENTIFIER_FOUND"],
  state: "UNABLE_TO_CONFIRM",
  checked_at: "2026-11-30T15:00:00Z",
  next_safe_action: "Ação segura vinda do backend (sem identificador).",
};

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

// GET /api/v1/transactions/networks: a tela de transações carrega a lista de redes ao abrir.
export const LOCAL_NETWORKS = {
  networks: [{ chain_id: 31337, name: "Anvil (rede local de teste)", native_symbol: "ETH", native_decimals: 18,
    environment: "LOCAL_TEST", read: "LOCAL_ONLY" }],
};

/** fetch que responde a lista de redes e entrega `other` às demais chamadas. */
export function transactionsFetch(other: () => Promise<Response>): typeof fetch {
  return ((input: RequestInfo | URL) => String(input).endsWith("/api/v1/transactions/networks")
    ? Promise.resolve(jsonResponse(LOCAL_NETWORKS))
    : other()) as typeof fetch;
}
