// Resumo opcional por IA (ADR-0008, emenda de 2026-12-04). Chamado DEPOIS de exibir o resultado
// determinístico; nunca participa da verificação. Envia só códigos enumerados: estado, motivos,
// sinais e idioma. Nenhum valor digitado ou colado pelo usuário sai daqui.
import { type MessageResponse, type VerificationResponse, type VerificationState, isRecordValue, postJson } from "../../api";

export const SUMMARY_PATH = "/api/v1/lina/evidence-summaries";
const MAX_CODES = 12;
const CODE = /^[A-Z][A-Z_]{1,39}$/;

export interface EvidenceInput {
  status: VerificationState;
  reason_codes: string[];
  signals: string[];
  language: "pt-BR";
}

export interface SummaryPoint {
  code: string;
  text: string;
}

export interface EvidenceSummaryResponse {
  available: boolean;
  outcome: string;
  label: string;
  summary: { overview: string; points: SummaryPoint[] } | null;
}

function unique(values: string[]): string[] {
  return [...new Set(values)].filter((value) => CODE.test(value)).sort();
}

/** Códigos de um resultado já exibido. Sem estado ou com códigos demais: sem resumo. */
export function evidenceFrom(
  status: VerificationState | null,
  reasons: string[],
  analysis: MessageResponse["analysis"] = null,
): EvidenceInput | null {
  if (status === null) return null;
  const signals = analysis
    ? [...analysis.indicators.map((indicator) => indicator.code), ...analysis.links.flatMap((link) => link.signals)]
    : [];
  const input: EvidenceInput = { status, reason_codes: unique(reasons), signals: unique(signals), language: "pt-BR" };
  if (input.reason_codes.length > MAX_CODES || input.signals.length > MAX_CODES) return null;
  return input;
}

export function evidenceFromVerification(result: VerificationResponse): EvidenceInput | null {
  return evidenceFrom(result.state, result.reason_codes);
}

function isText(value: unknown, max: number): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= max;
}

export function isSummaryResponse(value: unknown): value is EvidenceSummaryResponse {
  if (!isRecordValue(value) || typeof value.available !== "boolean" || typeof value.outcome !== "string"
    || value.label !== "GENERATED_BY_AI") return false;
  if (value.summary === null) return !value.available;
  const summary = value.summary;
  return value.available && isRecordValue(summary) && isText(summary.overview, 400)
    && Array.isArray(summary.points) && summary.points.length <= 2 * MAX_CODES
    && summary.points.every((p) => isRecordValue(p) && typeof p.code === "string" && CODE.test(p.code)
      && isText(p.text, 280));
}

export function requestEvidenceSummary(input: EvidenceInput): Promise<EvidenceSummaryResponse> {
  return postJson(SUMMARY_PATH, input, isSummaryResponse);
}
