// Textos fixos da tela de evidências de segurança (pt-BR). O conteúdo de cada achado (CWE,
// ASVS, descrição, evidências) vem da API, lido de lab/findings/*.md; nada aqui o substitui.

export const SEVERITY_LABEL: Record<string, string> = {
  CRITICAL: "Crítica",
  HIGH: "Alta",
  MEDIUM: "Média",
  LOW: "Baixa",
  INFORMATIONAL: "Informativa",
};

export const STATUS_LABEL: Record<string, string> = {
  VERIFIED: "Verificado: corrigido ou com defesa equivalente comprovada",
  DRAFT: "Rascunho",
  REPRODUCED: "Reproduzido",
  REMEDIATION_PROPOSED: "Correção proposta",
  FIXED: "Corrigido",
  NOT_REPRODUCIBLE: "Não reproduzível",
  REJECTED: "Rejeitado",
};

export function severityLabel(severity: string): string {
  // O campo vem como "CRITICAL (qualitativa; impacto: ...)"; usamos só a primeira palavra
  // para o rótulo e mostramos o texto completo como está, sem reescrever.
  const code = severity.split(/[\s(]/, 1)[0]?.toUpperCase() ?? severity;
  return SEVERITY_LABEL[code] ?? code;
}

export const LAB_INTRO =
  "Estes achados vêm do laboratório isolado do Desafio 10 (lab/, OWASP Juice Shop, " +
  "imagem oficial fixada por digest). O alvo nunca é a Glina, a plataforma do hackathon ou " +
  "qualquer terceiro, e o laboratório não tem porta publicada nem acesso à internet.";

export const NO_CERTIFICATION_NOTE =
  "O OWASP ASVS 5.0.0 é usado aqui como catálogo de referência para localizar os requisitos " +
  "relacionados a cada achado. Isso não é uma certificação nem uma declaração de conformidade " +
  "integral com o ASVS.";

export const EMPTY_STATE =
  "Nenhum achado disponível nesta instância. Os documentos completos, quando existirem, " +
  "ficam em lab/findings/ no repositório.";
