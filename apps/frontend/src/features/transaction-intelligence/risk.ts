// Classificação de risco exibida ao usuário (BAIXO, ATENÇÃO ou PERIGO), derivada só do resultado
// determinístico do backend (RuleSet 1.2.0; 1.1.0 sem simulador e 1.0.0 sem reconhecimento). O cliente não cria regra nem decide sozinho.
// "Baixo" nunca quer dizer "seguro"; regra não avaliada nunca conta a favor (40-evm).
import type { AnalysisResult } from "./api";
import { RULE_TEXT } from "./content";

export type RiskLevel = "BAIXO" | "ATENÇÃO" | "PERIGO";

export interface RiskClassification {
  level: RiskLevel;
  reasons: string[];
}

export function classifyRisk(result: AnalysisResult): RiskClassification {
  const triggered = result.findings.filter((f) => f.outcome === "TRIGGERED");
  const reasons = triggered.map((f) => `${RULE_TEXT[f.reason_code] ?? f.reason_code} (${f.rule_id})`);
  if (triggered.some((f) => f.level === "HIGH")) return { level: "PERIGO", reasons };
  if (triggered.some((f) => f.level === "CAUTION")) return { level: "ATENÇÃO", reasons };
  if (result.summary.undetermined) {
    return {
      level: "ATENÇÃO",
      reasons: [...reasons, `${result.summary.not_evaluated.length} regras não puderam ser avaliadas; o que não foi avaliado não conta a favor da transação.`],
    };
  }
  return {
    level: "BAIXO",
    reasons: [...reasons, "Nenhuma regra de atenção foi acionada. Isso não quer dizer que a transação é segura."],
  };
}
