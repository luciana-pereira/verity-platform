import { inputTypeOf, type MessageResponse, type RegistryVersion, type VerificationResponse, type VerificationState } from "../api";
import { EMAIL_EVIDENCE_TEXT, EVIDENCE_LIMITATION_TEXT, INPUT_TYPE_LABEL, STATE_LABEL, STATE_TEXT, WARNING_REASONS, reasonText } from "../content";
import { PhishingAnalysisPanel } from "./PhishingAnalysisPanel";
import { IdentificationPanel } from "./IdentificationPanel";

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
    <div className="result-section">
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

export function ResultCard({ result, title }: { result: VerificationResponse; title: string }) {
  const inputType = inputTypeOf(result);
  const isEmail = inputType === "EMAIL";
  return (
    <article className={`result-card result-${result.state.toLowerCase()}`} aria-label={`Resultado: ${STATE_LABEL[result.state]}`}>
      <header className="result-header">
        <h3>{title}</h3>
        <StateBadge state={result.state} />
      </header>
      <p className="state-text">{STATE_TEXT[result.state]}</p>
      <Warnings reasons={result.reason_codes} />
      <div className="next-action">
        <h4>Próxima ação segura</h4>
        <p>{result.next_safe_action}</p>
      </div>
      {result.reference_code && (
        <div className="result-section">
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
        </div>
      )}
      <Reasons reasons={result.reason_codes} />
      {isEmail && result.reason_codes.includes("NO_MATCH") && (
        <p className="muted" role="note" data-email-no-match="">{EMAIL_EVIDENCE_TEXT.noMatch}</p>
      )}
      {result.identification && <IdentificationPanel identification={result.identification} inputType={inputType} />}
      <Meta version={result.registry_version} checkedAt={result.checked_at} />
    </article>
  );
}

export function MessageResult({ result }: { result: MessageResponse }) {
  return (
    <article className="result-card" aria-label="Resultado da verificação da mensagem">
      <header className="result-header">
        <h3>Identificadores encontrados na mensagem: {result.items.length}</h3>
        {result.state && <StateBadge state={result.state} />}
      </header>
      {result.notices.length > 0 && (
        <ul className="reason-list">
          {result.notices.map((notice) => (
            <li key={notice} data-reason={notice}>
              {reasonText(notice)} <code>{notice}</code>
            </li>
          ))}
        </ul>
      )}
      {result.state && <p className="state-text">{STATE_TEXT[result.state]}</p>}
      <div className="next-action">
        <h4>Próxima ação segura</h4>
        <p>{result.next_safe_action}</p>
      </div>
      <ol className="message-items">
        {result.items.map((item) => (
          <li key={`${item.start}-${item.end}`}>
            <ResultCard
              result={item}
              title={`${INPUT_TYPE_LABEL[item.input_type] ?? item.input_type}: ${item.value_normalized ?? "valor não normalizado"}`}
            />
            {item.evidence_limitation && EVIDENCE_LIMITATION_TEXT[item.evidence_limitation] && (
              <p className="muted" role="note" data-limitation={item.evidence_limitation}>{EVIDENCE_LIMITATION_TEXT[item.evidence_limitation]}</p>
            )}
          </li>
        ))}
      </ol>
      {result.analysis && <PhishingAnalysisPanel analysis={result.analysis} />}
      <p className="muted">Verificado em <time dateTime={result.checked_at}>{formatTime(result.checked_at)}</time>.</p>
    </article>
  );
}
