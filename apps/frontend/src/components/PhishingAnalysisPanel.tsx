import type { PhishingAnalysis } from "../api";

// Rótulos curtos dos códigos da análise heurística (ADR-0023). O texto longo (justificativa,
// resumo e limitações) vem do backend; nada aqui é um estado de verificação nem um veredito.
const INDICATOR_LABEL: Record<string, string> = {
  URGENCY_THREAT: "Urgência ou ameaça de bloqueio",
  CREDENTIAL_REQUEST: "Pedido de senha, código ou dados",
  PAYMENT_DEMAND: "Cobrança ou regularização",
  PRIZE_OR_BENEFIT: "Prêmio ou benefício",
  CALL_TO_ACTION: "Instrução para clicar ou acessar",
};

// Relevância em texto (a cor só reforça).
const LEVEL_LABEL: Record<string, string> = {
  ATTENTION: "Atenção",
  INFO: "Informativo",
};

const SIGNAL_LABEL: Record<string, string> = {
  LOOKALIKE_SUSPECTED: "parecido com um canal do registro",
  MIXED_SCRIPT: "mistura de alfabetos",
  BRAND_IN_DOMAIN: "contém nome de marca",
  BRAND_LOOKALIKE: "imita nome de marca",
  OBFUSCATED_LINK: "link disfarçado",
  SHORTENED_LINK: "link encurtado",
  INSECURE_SCHEME: "sem criptografia (http)",
};

const REGISTRY_LABEL: Record<string, string> = {
  RECOGNIZED: "Consta do registro",
  NOT_RECOGNIZED: "Não consta do registro",
  UNABLE_TO_CONFIRM: "Não foi possível confirmar",
};

// Os endereços são exibidos como texto e nunca viram link clicável.
export function PhishingAnalysisPanel({ analysis }: { analysis: PhishingAnalysis }) {
  return (
    <section className="result-section phishing-panel" aria-label="Análise heurística de phishing">
      <h4>Sinais identificados na mensagem</h4>
      <p className="muted">Análise heurística do texto e dos links: complementa a verificação e não muda o resultado do registro.</p>
      <p className="phishing-summary">{analysis.summary}</p>
      {analysis.indicators.length > 0 && (
        <ul className="signal-list">
          {analysis.indicators.map((indicator) => (
            <li key={indicator.code} className="signal-card" data-indicator={indicator.code}>
              <div className="signal-head">
                <strong>{INDICATOR_LABEL[indicator.code] ?? indicator.code}</strong>
                <span className={`signal-level signal-level-${indicator.level.toLowerCase()}`}>{LEVEL_LABEL[indicator.level] ?? indicator.level}</span>
              </div>
              {indicator.occurrences > 1 && <span className="signal-count">({indicator.occurrences} vezes)</span>}
              <p className="muted">{indicator.justification}</p>
            </li>
          ))}
        </ul>
      )}
      {analysis.links.length > 0 && (
        <>
          <h5>Links na mensagem</h5>
          <ul className="signal-list">
            {analysis.links.map((link) => (
              <li key={`${link.start}-${link.end}`} className="signal-card" data-link-host={link.host}>
                <div className="signal-head">
                  <code className="signal-host">{link.host}</code>
                  <span className="signal-registry">{link.registry_state ? `— ${REGISTRY_LABEL[link.registry_state] ?? link.registry_state}` : "— não conferido no registro"}</span>
                </div>
                {link.signals.length > 0 && (
                  <span className="muted">({link.signals.map((signal) => SIGNAL_LABEL[signal] ?? signal).join(", ")})</span>
                )}
                <p className="muted">{link.justification}</p>
              </li>
            ))}
          </ul>
        </>
      )}
      <details className="result-details">
        <summary>Limitações desta análise</summary>
        <ul>
          {analysis.limitations.map((limitation) => (
            <li key={limitation}>{limitation}</li>
          ))}
        </ul>
      </details>
    </section>
  );
}
