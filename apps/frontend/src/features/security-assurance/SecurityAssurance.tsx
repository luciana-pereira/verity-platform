// Tela "Evidências de segurança" (blueprint §11). Mostra, em texto, os achados reais do
// laboratório isolado (lab/findings/*.md), lidos pela API. Nada aqui calcula severidade, CWE
// ou conformidade: tudo vem do backend, que lê os documentos tal como estão.
import { useEffect, useState } from "react";
import { type Finding, type FindingsResponse, fetchFindings } from "./api";
import { EMPTY_STATE, LAB_INTRO, NO_CERTIFICATION_NOTE, STATUS_LABEL, severityLabel } from "./content";

type State = { kind: "loading" } | { kind: "loaded"; response: FindingsResponse };

function FindingCard({ finding }: { finding: Finding }) {
  return (
    <article className="result-card sa-finding" aria-label={`Achado ${finding.finding_id}`}>
      <header className="result-header">
        <h3>{finding.finding_id}: {finding.title}</h3>
        <span className="state-badge sa-origin">{finding.origin === "LAB" ? "Laboratório isolado" : "Própria VERITY"}</span>
      </header>
      <dl className="result-meta">
        <div>
          <dt>Status</dt>
          <dd>{STATUS_LABEL[finding.status] ?? finding.status}</dd>
        </div>
        <div>
          <dt>Severidade</dt>
          <dd>{severityLabel(finding.severity)} <span className="muted">({finding.severity})</span></dd>
        </div>
        {finding.cwe && (
          <div>
            <dt>CWE</dt>
            <dd><a href={`https://cwe.mitre.org/data/definitions/${finding.cwe.replace("CWE-", "")}.html`} target="_blank" rel="noreferrer">{finding.cwe}</a></dd>
          </div>
        )}
        {finding.asvs_refs.length > 0 && (
          <div>
            <dt>OWASP ASVS 5.0.0</dt>
            <dd>{finding.asvs_refs.join(", ")}</dd>
          </div>
        )}
      </dl>
      {finding.sections.map((section) => (
        <details key={section.heading} className="sa-section">
          <summary>{section.heading}</summary>
          <pre className="sa-section-body">{section.body}</pre>
        </details>
      ))}
    </article>
  );
}

export function SecurityAssurance() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    fetchFindings().then((response) => setState({ kind: "loaded", response }));
  }, []);

  return (
    <section className="verify-card" id="seguranca-lab" aria-labelledby="sa-title">
      <h2 id="sa-title">Evidências de segurança</h2>
      <p>{LAB_INTRO}</p>
      <p className="disclaimer"><span aria-hidden="true">ⓘ</span> {NO_CERTIFICATION_NOTE}</p>

      {state.kind === "loading" && <p>Carregando achados…</p>}
      {state.kind === "loaded" && state.response.findings.length === 0 && (
        <p className="muted">{EMPTY_STATE}</p>
      )}
      {state.kind === "loaded" && state.response.findings.length > 0 && (
        <div className="sa-findings" aria-live="polite">
          {state.response.findings.map((finding) => (
            <FindingCard key={finding.finding_id} finding={finding} />
          ))}
        </div>
      )}
    </section>
  );
}
