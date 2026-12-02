// Peças de apresentação da tela de incidentes. Nenhuma regra de negócio: transições permitidas,
// totais e ordem da timeline vêm da API. O estado nunca é comunicado só por cor (sempre há texto).
import { type FormEvent, useState } from "react";
import {
  type CreateInput,
  type Incident,
  type IncidentPage,
  type IncidentStatus,
  type Priority,
  type Severity,
  type Summary,
  type TimelineEvent,
  PRIORITIES,
  SEVERITIES,
} from "./api";
import {
  CATEGORY_OPTIONS,
  CLOSED_TERMINAL_TEXT,
  CLOSE_WARNING,
  EVENT_LABEL,
  LIMITS,
  PRIORITY_LABEL,
  SEVERITY_LABEL,
  SOURCE_OPTIONS,
  STATUS_LABEL,
  optionLabel,
  textProblem,
} from "./content";

export function formatDate(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

export function SeverityBadge({ value }: { value: Severity }) {
  return <span className={`ir-badge ir-sev-${value.toLowerCase()}`}>{SEVERITY_LABEL[value]}</span>;
}

export function StatusBadge({ value }: { value: IncidentStatus }) {
  return <span className={`ir-badge ir-status-${value.toLowerCase()}`}>{STATUS_LABEL[value]}</span>;
}

export function SummaryCards({ summary }: { summary: Summary | "loading" | "error" }) {
  if (summary === "loading") return <p className="muted">Carregando indicadores…</p>;
  if (summary === "error") return <p className="muted">Indicadores indisponíveis no momento.</p>;
  const cards: readonly [string, number][] = [
    ["Total de incidentes", summary.total],
    ["Abertos", summary.open],
    ["Em investigação", summary.investigating],
    ["Em contenção", summary.containment],
    ["Resolvidos", summary.resolved],
    ["Críticos ativos", summary.critical_active],
  ];
  return (
    <dl className="ir-summary" aria-label="Indicadores de incidentes">
      {cards.map(([label, value]) => (
        <div key={label} className="ir-card">
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

interface IncidentTableProps {
  page: IncidentPage;
  selectedId: string | null;
  onSelect: (id: string) => void;
}

export function IncidentTable({ page, selectedId, onSelect }: IncidentTableProps) {
  if (page.items.length === 0) {
    return <p className="muted">Nenhum incidente encontrado para estes filtros.</p>;
  }
  return (
    // Região rolável com foco: sem ele, o teclado não rola a tabela larga em tablets. Os papéis ARIA
    // repetem a semântica nativa de propósito: em telas estreitas o CSS exibe cada linha como cartão
    // (display: block) e alguns leitores de tela perderiam a estrutura de tabela.
    <div className="ir-table-wrap" role="region" aria-label="Incidentes (rolagem horizontal)" tabIndex={0}>
      <table className="ir-table" role="table">
        <caption className="sr-only">Lista de incidentes, do mais recente para o mais antigo</caption>
        <thead role="rowgroup">
          <tr role="row">
            <th scope="col" role="columnheader">ID</th>
            <th scope="col" role="columnheader">Título</th>
            <th scope="col" role="columnheader">Severidade</th>
            <th scope="col" role="columnheader">Prioridade</th>
            <th scope="col" role="columnheader">Status</th>
            <th scope="col" role="columnheader">Categoria</th>
            <th scope="col" role="columnheader">Origem</th>
            <th scope="col" role="columnheader">Criado em</th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          {page.items.map((incident) => (
            <tr key={incident.id} role="row" className={incident.id === selectedId ? "ir-row-selected" : undefined}>
              <td role="cell"><code title={incident.id}>{incident.id.slice(0, 8)}</code></td>
              <td role="cell">
                <button
                  type="button"
                  className="ir-link-button"
                  aria-current={incident.id === selectedId ? "true" : undefined}
                  onClick={() => onSelect(incident.id)}
                >
                  {incident.title}
                </button>
              </td>
              <td role="cell"><SeverityBadge value={incident.severity} /></td>
              <td role="cell">{incident.priority}</td>
              <td role="cell"><StatusBadge value={incident.status} /></td>
              <td role="cell">{optionLabel(CATEGORY_OPTIONS, incident.category)}</td>
              <td role="cell">{optionLabel(SOURCE_OPTIONS, incident.source)}</td>
              <td role="cell">{formatDate(incident.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pagination({
  page,
  onChange,
}: {
  page: IncidentPage;
  onChange: (offset: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(page.total / page.limit));
  const current = Math.floor(page.offset / page.limit) + 1;
  return (
    <nav className="ir-pagination" aria-label="Paginação de incidentes">
      <button type="button" disabled={page.offset === 0} onClick={() => onChange(Math.max(0, page.offset - page.limit))}>
        Anterior
      </button>
      <span aria-live="polite">
        Página {current} de {pages} · {page.total} {page.total === 1 ? "incidente" : "incidentes"}
      </span>
      <button type="button" disabled={current >= pages} onClick={() => onChange(page.offset + page.limit)}>
        Próxima
      </button>
    </nav>
  );
}

export function Timeline({ events }: { events: TimelineEvent[] }) {
  return (
    <ol className="ir-timeline" aria-label="Timeline do incidente">
      {events.map((event) => (
        <li key={event.id}>
          <div className="ir-timeline-head">
            <strong>{EVENT_LABEL[event.event_type]}</strong>
            <time dateTime={event.occurred_at}>{formatDate(event.occurred_at)}</time>
          </div>
          <p>
            {event.previous_status ? `${STATUS_LABEL[event.previous_status]} → ` : ""}
            {event.new_status ? STATUS_LABEL[event.new_status] : ""}
          </p>
          {event.description && <p className="ir-timeline-note">{event.description}</p>}
        </li>
      ))}
    </ol>
  );
}

export function IncidentFacts({ incident }: { incident: Incident }) {
  return (
    <>
      <h3 className="ir-detail-title">{incident.title}</h3>
      <dl className="result-meta ir-facts">
        <div><dt>Identificação</dt><dd><code>{incident.id}</code></dd></div>
        <div><dt>Severidade</dt><dd><SeverityBadge value={incident.severity} /></dd></div>
        <div><dt>Prioridade</dt><dd>{PRIORITY_LABEL[incident.priority]}</dd></div>
        <div><dt>Status atual</dt><dd><StatusBadge value={incident.status} /></dd></div>
        <div><dt>Categoria</dt><dd>{optionLabel(CATEGORY_OPTIONS, incident.category)}</dd></div>
        <div><dt>Origem</dt><dd>{optionLabel(SOURCE_OPTIONS, incident.source)}</dd></div>
        <div><dt>Criado em</dt><dd>{formatDate(incident.created_at)}</dd></div>
        <div><dt>Atualizado em</dt><dd>{formatDate(incident.updated_at)}</dd></div>
        {incident.closed_at && <div><dt>Encerrado em</dt><dd>{formatDate(incident.closed_at)}</dd></div>}
      </dl>
      <h4>Descrição</h4>
      <p className="ir-description">{incident.description || "Sem descrição."}</p>
    </>
  );
}

interface TransitionPanelProps {
  incident: Incident;
  onTransition: (status: IncidentStatus, reason: string) => Promise<void>;
}

export function TransitionPanel({ incident, onTransition }: TransitionPanelProps) {
  const [pending, setPending] = useState<IncidentStatus | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const problem = textProblem(reason, LIMITS.reason);

  if (incident.allowed_transitions.length === 0) {
    return (
      <p className="muted">
        {incident.status === "CLOSED" ? CLOSED_TERMINAL_TEXT : "Não há mudanças de status disponíveis para este incidente."}
      </p>
    );
  }

  async function confirm() {
    if (pending === null || problem !== null || busy) return;
    setBusy(true);
    try {
      await onTransition(pending, reason);
    } finally {
      setBusy(false);
      setPending(null);
      setReason("");
    }
  }

  return (
    <div className="ir-transitions">
      <h4>Alterar status</h4>
      <div className="ir-actions">
        {incident.allowed_transitions.map((status) => (
          <button
            key={status}
            type="button"
            className="ir-secondary-button"
            disabled={busy}
            aria-pressed={pending === status}
            onClick={() => setPending(status)}
          >
            Mover para {STATUS_LABEL[status]}
          </button>
        ))}
      </div>
      {pending !== null && (
        <div className="warning-box" role="group" aria-label="Confirmar mudança de status">
          <p>
            Confirmar a mudança de <strong>{STATUS_LABEL[incident.status]}</strong> para{" "}
            <strong>{STATUS_LABEL[pending]}</strong>? O registro entra na timeline e não pode ser removido.
          </p>
          {pending === "CLOSED" && <p>{CLOSE_WARNING}</p>}
          <label htmlFor="ir-reason">Motivo (opcional)</label>
          <textarea
            id="ir-reason"
            rows={2}
            maxLength={LIMITS.reason}
            value={reason}
            aria-describedby="ir-reason-help"
            onChange={(event) => setReason(event.target.value)}
          />
          <p id="ir-reason-help" className="field-help" role={problem ? "alert" : undefined}>
            {problem ?? `${reason.length} de ${LIMITS.reason} caracteres. Sem marcação HTML e sem dados sensíveis.`}
          </p>
          <div className="ir-actions">
            <button type="button" className="ir-confirm-button" disabled={busy || problem !== null} onClick={confirm}>
              {busy ? "Salvando…" : "Confirmar mudança"}
            </button>
            <button type="button" className="ir-secondary-button" disabled={busy} onClick={() => setPending(null)}>
              Cancelar
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

interface CreateFormProps {
  onCreate: (input: CreateInput) => Promise<boolean>;
  onCancel: () => void;
}

export function CreateForm({ onCreate, onCancel }: CreateFormProps) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [severity, setSeverity] = useState<Severity>("MEDIUM");
  const [priority, setPriority] = useState<Priority>("P3");
  const [category, setCategory] = useState(CATEGORY_OPTIONS[0]?.value ?? "OTHER");
  const [source, setSource] = useState(SOURCE_OPTIONS[0]?.value ?? "OPERATOR");
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  const titleProblem = title.trim() === "" ? "Informe um título." : textProblem(title.trim(), LIMITS.title);
  const descriptionProblem = textProblem(description.trim(), LIMITS.description);
  const invalid = titleProblem !== null || descriptionProblem !== null;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitted(true);
    if (invalid || busy) return;
    setBusy(true);
    try {
      await onCreate({ title: title.trim(), description: description.trim(), severity, priority, category, source });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="ir-create" onSubmit={submit} noValidate aria-label="Registrar incidente">
      <label htmlFor="ir-title">Título do incidente</label>
      <input
        id="ir-title"
        value={title}
        maxLength={LIMITS.title}
        autoComplete="off"
        aria-invalid={submitted && titleProblem !== null}
        aria-describedby="ir-title-error"
        onChange={(event) => setTitle(event.target.value)}
      />
      <p id="ir-title-error" className="field-error" role={submitted && titleProblem ? "alert" : undefined}>
        {submitted ? titleProblem : null}
      </p>
      <label htmlFor="ir-description">Descrição do incidente</label>
      <textarea
        id="ir-description"
        rows={4}
        value={description}
        maxLength={LIMITS.description}
        aria-invalid={submitted && descriptionProblem !== null}
        aria-describedby="ir-description-error"
        onChange={(event) => setDescription(event.target.value)}
      />
      <p id="ir-description-error" className="field-error" role={submitted && descriptionProblem ? "alert" : undefined}>
        {submitted ? descriptionProblem : null}
      </p>
      <div className="ir-form-grid">
        <div>
          <label htmlFor="ir-severity">Severidade</label>
          <select id="ir-severity" value={severity} onChange={(event) => setSeverity(event.target.value as Severity)}>
            {SEVERITIES.map((value) => <option key={value} value={value}>{SEVERITY_LABEL[value]}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="ir-priority">Prioridade</label>
          <select id="ir-priority" value={priority} onChange={(event) => setPriority(event.target.value as Priority)}>
            {PRIORITIES.map((value) => <option key={value} value={value}>{PRIORITY_LABEL[value]}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="ir-category">Categoria</label>
          <select id="ir-category" value={category} onChange={(event) => setCategory(event.target.value)}>
            {CATEGORY_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="ir-source">Origem</label>
          <select id="ir-source" value={source} onChange={(event) => setSource(event.target.value)}>
            {SOURCE_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
          </select>
        </div>
      </div>
      <div className="ir-actions">
        <button type="submit" className="ir-confirm-button" disabled={busy}>
          {busy ? "Registrando…" : "Registrar incidente"}
        </button>
        <button type="button" className="ir-secondary-button" disabled={busy} onClick={onCancel}>
          Cancelar
        </button>
      </div>
    </form>
  );
}
