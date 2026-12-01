// Cliente de GET /api/v1/security-assurance/findings
// (apps/backend/src/verity/security_assurance/presentation/api.py). Só leitura.
import { isRecordValue as isRecord } from "../../api";

export interface FindingSection {
  heading: string;
  body: string;
}

export interface Finding {
  finding_id: string;
  title: string;
  origin: string;
  status: string;
  severity: string;
  cwe: string | null;
  asvs_refs: string[];
  sections: FindingSection[];
}

export interface FindingsResponse {
  lab_status: string;
  findings: Finding[];
}

function isSection(value: unknown): value is FindingSection {
  return isRecord(value) && typeof value.heading === "string" && typeof value.body === "string";
}

function isFinding(value: unknown): value is Finding {
  return isRecord(value)
    && typeof value.finding_id === "string"
    && typeof value.title === "string"
    && typeof value.status === "string"
    && typeof value.severity === "string"
    && (value.cwe === null || typeof value.cwe === "string")
    && Array.isArray(value.asvs_refs) && value.asvs_refs.every((r) => typeof r === "string")
    && Array.isArray(value.sections) && value.sections.every(isSection);
}

// Conferência mínima do contrato: resposta fora dele vira lista vazia, nunca um achado inventado.
function isFindingsResponse(value: unknown): value is FindingsResponse {
  return isRecord(value) && typeof value.lab_status === "string"
    && Array.isArray(value.findings) && value.findings.every(isFinding);
}

const UNKNOWN: FindingsResponse = { lab_status: "UNKNOWN", findings: [] };

// Esta tela nunca bloqueia nem quebra o resto da página: qualquer falha (rede, status, contrato)
// resulta em lista vazia, nunca num achado inventado e nunca numa exceção não tratada.
export async function fetchFindings(): Promise<FindingsResponse> {
  let response: Response;
  try {
    response = await fetch("/api/v1/security-assurance/findings", {
      headers: { Accept: "application/json" },
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch {
    return UNKNOWN;
  }
  if (!response.ok) return UNKNOWN;
  let parsed: unknown;
  try {
    parsed = await response.json();
  } catch {
    return UNKNOWN;
  }
  return isFindingsResponse(parsed) ? parsed : UNKNOWN;
}
