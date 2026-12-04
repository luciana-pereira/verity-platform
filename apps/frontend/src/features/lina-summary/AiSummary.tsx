// Bloco do resumo opcional por IA. A fala determinística da Lina já está na tela e não muda:
// este bloco só aparece se o servidor devolver um resumo validado. Desligado, lento, com erro
// ou reprovado: nada é exibido e nenhuma mensagem de erro substitui a explicação da Lina.
import { useEffect, useState } from "react";
import { type EvidenceInput, type EvidenceSummaryResponse, requestEvidenceSummary } from "./api";

export const AI_LABEL = "Resumo gerado por IA (experimental)";
export const AI_NOTICE =
  "Texto escrito por um modelo de IA a partir dos motivos acima. Não é o resultado da verificação, " +
  "que vem do registro assinado e das regras da VERITY. Em caso de diferença, vale o resultado acima.";

type Summary = NonNullable<EvidenceSummaryResponse["summary"]>;

export function AiSummary({ evidence }: { evidence: EvidenceInput | null }) {
  const [summary, setSummary] = useState<Summary | null>(null);
  const key = evidence ? JSON.stringify(evidence) : "";

  useEffect(() => {
    setSummary(null);
    if (!evidence) return;
    let active = true;
    requestEvidenceSummary(evidence)
      .then((response) => {
        if (active && response.available && response.summary) setSummary(response.summary);
      })
      .catch(() => {
        // Falha do resumo nunca afeta o resultado nem a fala determinística.
      });
    return () => {
      active = false;
    };
    // `key` resume a entrada; evita refazer o pedido a cada renderização.
  }, [key]);

  if (!summary) return null;
  return (
    <aside className="ai-summary" aria-label={AI_LABEL} data-generated-by="ai">
      <p className="ai-summary-label"><span className="ai-badge">IA</span> {AI_LABEL}</p>
      <p className="ai-summary-notice">{AI_NOTICE}</p>
      <p>{summary.overview}</p>
      {summary.points.length > 0 && (
        <ul>
          {summary.points.map((point) => (
            <li key={point.code} data-reason={point.code}>{point.text}</li>
          ))}
        </ul>
      )}
    </aside>
  );
}
