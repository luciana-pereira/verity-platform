// Situação do registro assinado em linguagem simples, a partir da resposta real da API.
// Nada é presumido: sem resposta válida, a situação nunca é "vigente". Os códigos técnicos
// (`reason_codes`) ficam disponíveis para diagnóstico, mas não são o texto principal.
import type { RegistryStatus } from "./api";

export type RegistryView = RegistryStatus | "loading" | "error";

export type RegistryKind = "LOADING" | "VALID" | "EXPIRED" | "INTEGRITY" | "NOT_YET_VALID" | "UNAVAILABLE" | "CONNECTION";

export interface RegistryDescription {
  kind: RegistryKind;
  tone: "ok" | "warn" | "wait";
  /** Texto curto do indicador. */
  short: string;
  /** Explicação para a tela do registro. */
  detail: string;
  /** Códigos técnicos devolvidos pela API (só diagnóstico). */
  codes: string[];
}

const INTEGRITY = new Set([
  "SIGNATURE_INVALID", "KEY_UNKNOWN", "KEY_REVOKED", "SCHEMA_INVALID", "ROLLBACK_DETECTED",
  "SEQUENCE_CONFLICT", "VALIDITY_TOO_LONG", "REVOCATION_STATE_INCONSISTENT",
]);
const NOT_YET_VALID = new Set(["REGISTRY_NOT_YET_VALID", "CLOCK_SKEW_DETECTED"]);

const UNCONFIRMED = "Enquanto isso, toda verificação responde “não foi possível confirmar”. Isso não indica que algum canal seja falso.";

export function formatRegistryDate(iso: string): string {
  return new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

export function describeRegistry(view: RegistryView): RegistryDescription {
  if (view === "loading") {
    return { kind: "LOADING", tone: "wait", short: "Consultando o registro…", detail: "Consultando o registro…", codes: [] };
  }
  if (view === "error") {
    return {
      kind: "CONNECTION", tone: "warn", short: "Sem conexão com a verificação",
      detail: "Não foi possível falar com o serviço de verificação, ou a resposta veio fora do esperado. Nenhuma verificação deve ser tratada como confirmada.",
      codes: [],
    };
  }
  if (view.available) {
    return {
      kind: "VALID", tone: "ok", short: "Registro vigente",
      detail: `Registro assinado vigente, sequência ${view.payload.sequence}, válido até ${formatRegistryDate(view.payload.expires_at)}.`,
      codes: [],
    };
  }
  const codes = view.reason_codes;
  if (codes.includes("REGISTRY_EXPIRED")) {
    return {
      kind: "EXPIRED", tone: "warn", short: "Registro vencido",
      detail: `O registro assinado venceu e ainda não foi renovado pela instituição. ${UNCONFIRMED}`,
      codes,
    };
  }
  if (codes.some((code) => INTEGRITY.has(code))) {
    return {
      kind: "INTEGRITY", tone: "warn", short: "Registro recusado",
      detail: `O registro recebido não passou na conferência de assinatura ou de sequência e foi recusado. ${UNCONFIRMED}`,
      codes,
    };
  }
  if (codes.some((code) => NOT_YET_VALID.has(code))) {
    return {
      kind: "NOT_YET_VALID", tone: "warn", short: "Registro ainda não vigente",
      detail: `O registro ainda não começou a valer, ou o relógio do servidor diverge do registro. ${UNCONFIRMED}`,
      codes,
    };
  }
  return {
    kind: "UNAVAILABLE", tone: "warn", short: "Verificação indisponível",
    detail: `O serviço não conseguiu carregar o registro assinado agora. ${UNCONFIRMED}`,
    codes,
  };
}
