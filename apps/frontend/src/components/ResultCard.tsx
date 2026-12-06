import type { ReactNode } from "react";
import { inputTypeOf, type MessageResponse, type RegistryVersion, type VerificationResponse, type VerificationState } from "../api";
import { EMAIL_EVIDENCE_TEXT, EVIDENCE_LIMITATION_TEXT, INPUT_TYPE_LABEL, STATE_LABEL, STATE_TEXT, WARNING_REASONS, reasonText } from "../content";
import { PhishingAnalysisPanel } from "./PhishingAnalysisPanel";
import { IdentificationPanel, IdentificationSources } from "./IdentificationPanel";

// Organização do resultado: cabeçalho (tipo, identificador e estado), conclusão (texto do
// estado, motivos, avisos e próxima ação), evidências e, recolhidos, os detalhes técnicos. Só
// apresentação: estados, motivos e evidências vêm da API sem alteração.

const STATE_ICON: Record<VerificationState, string> = {
  RECOGNIZED: "✓",
  NOT_RECOGNIZED: "✕",
  UNABLE_TO_CONFIRM: "!",
};

function formatTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "medium" });
}

function versionText(version: RegistryVersion | null): string {
  return version ? `época ${version.trust_epoch} · sequência ${version.sequence}` : "nenhum registro válido";
}

export function StateBadge({ state }: { state: VerificationState }) {
  return (
    <span className={`state-badge state-${state.toLowerCase()}`}>
      <span className="state-icon" aria-hidden="true">{STATE_ICON[state]}</span>
      {STATE_LABEL[state]}
    </span>
  );
}

function Warnings({ reasons }: { reasons: string[] }) {
  const warnings = reasons.filter((reason) => WARNING_REASONS.has(reason));
  if (warnings.length === 0) return null;
  return (
    <div className="warning-box" role="note">
      <strong>Atenção</strong>
      <ul>
        {warnings.map((reason) => (
          <li key={reason} data-reason={reason}>{reasonText(reason)}</li>
        ))}
      </ul>
    </div>
  );
}

function Reasons({ reasons }: { reasons: string[] }) {
  const plain = reasons.filter((reason) => !WARNING_REASONS.has(reason));
  if (plain.length === 0) return null;
  return (
    <div className="result-reasons">
      <h4>Motivos</h4>
      <ul className="reason-list">
        {plain.map((reason) => (
          <li key={reason} data-reason={reason}>
            {reasonText(reason)} <code>{reason}</code>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Meta({ version, checkedAt }: { version: RegistryVersion | null; checkedAt: string }) {
  return (
    <dl className="result-meta">
      <div>
        <dt>Versão do registro</dt>
        <dd>{versionText(version)}</dd>
      </div>
      <div>
        <dt>Verificado em</dt>
        <dd><time dateTime={checkedAt}>{formatTime(checkedAt)}</time></dd>
      </div>
    </dl>
  );
}

function ResultHeading({ kind, title, children }: { kind?: string | undefined; title: string; children?: ReactNode }) {
  return (
    <header className="result-header">
      <div className="result-heading">
        <p className="result-eyebrow">
          <span>Resultado da verificação</span>
          {kind && <span className="result-kind">{kind}</span>}
        </p>
        <h3 className="result-identifier">{title}</h3>
      </div>
      {children}
    </header>
  );
}

function NextAction({ text }: { text: string }) {
  return (
    <div className="next-action">
      <h4>Próxima ação segura</h4>
      <p>{text}</p>
    </div>
  );
}

// `kind` é o tipo de identificador (ex.: "Domínio"); `title` é o identificador analisado.
export function ResultCard({ result, title, kind }: { result: VerificationResponse; title: string; kind?: string | undefined }) {
  const inputType = inputTypeOf(result);
  const isEmail = inputType === "EMAIL";
  return (
    <article className={`result-card verification-result result-${result.state.toLowerCase()}`} aria-label={`Resultado: ${STATE_LABEL[result.state]}`}>
      <ResultHeading kind={kind} title={title}>
        <StateBadge state={result.state} />
      </ResultHeading>
      <section className="result-conclusion" aria-label="Conclusão">
        <p className="state-text">{STATE_TEXT[result.state]}</p>
        <Reasons reasons={result.reason_codes} />
        {isEmail && result.reason_codes.includes("NO_MATCH") && (
          <p className="muted" role="note" data-email-no-match="">{EMAIL_EVIDENCE_TEXT.noMatch}</p>
        )}
        <Warnings reasons={result.reason_codes} />
        <NextAction text={result.next_safe_action} />
      </section>
      {result.reference_code && (
        <section className="result-section" aria-label="Canais vinculados ao código">
          <h4>Código de referência: {result.reference_code.display_label}</h4>
          <p className="muted">Canais vinculados a este código no registro:</p>
          <ul className="bound-list">
            {result.reference_code.bound_channels.map((channel) => (
              <li key={`${channel.channel_type}:${channel.value}`}>
                <div>
                  <span className="bound-type">{INPUT_TYPE_LABEL[channel.channel_type] ?? channel.channel_type}</span>
                  <span className="bound-value">{channel.value}</span>
                  <span className="muted">{channel.display_label}</span>
                </div>
                <StateBadge state={channel.state} />
              </li>
            ))}
          </ul>
        </section>
      )}
      {result.identification && <IdentificationPanel identification={result.identification} inputType={inputType} />}
      <details className="result-details">
        <summary>Detalhes técnicos</summary>
        <Meta version={result.registry_version} checkedAt={result.checked_at} />
        {result.identification && <IdentificationSources identification={result.identification} />}
      </details>
    </article>
  );
}

export function MessageResult({ result }: { result: MessageResponse }) {
  return (
    <article className="result-card verification-result result-message" aria-label="Resultado da verificação da mensagem">
      <ResultHeading kind="Mensagem" title={`Identificadores encontrados na mensagem: ${result.items.length}`}>
        {result.state && <StateBadge state={result.state} />}
      </ResultHeading>
      <section className="result-conclusion" aria-label="Conclusão">
        {result.state && <p className="state-text">{STATE_TEXT[result.state]}</p>}
        {result.notices.length > 0 && (
          <ul className="reason-list">
            {result.notices.map((notice) => (
              <li key={notice} data-reason={notice}>
                {reasonText(notice)} <code>{notice}</code>
              </li>
            ))}
          </ul>
        )}
        <NextAction text={result.next_safe_action} />
      </section>
      {result.items.length > 0 && (
        <section className="result-section message-identifiers" aria-label="Identificadores da mensagem">
          <h4>Identificadores</h4>
          <ol className="message-items">
            {result.items.map((item) => (
              <li key={`${item.start}-${item.end}`}>
                <ResultCard
                  result={item}
                  kind={INPUT_TYPE_LABEL[item.input_type] ?? item.input_type}
                  title={item.value_normalized ?? "valor não normalizado"}
                />
                {item.evidence_limitation && EVIDENCE_LIMITATION_TEXT[item.evidence_limitation] && (
                  <p className="muted" role="note" data-limitation={item.evidence_limitation}>{EVIDENCE_LIMITATION_TEXT[item.evidence_limitation]}</p>
                )}
              </li>
            ))}
          </ol>
        </section>
      )}
      {result.analysis && <PhishingAnalysisPanel analysis={result.analysis} />}
      <details className="result-details">
        <summary>Detalhes técnicos</summary>
        <p className="muted">Verificado em <time dateTime={result.checked_at}>{formatTime(result.checked_at)}</time>.</p>
      </details>
    </article>
  );
}
