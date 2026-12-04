// Tela "Resposta a incidentes" (blueprint §11): painel, lista, detalhes, timeline, criação e
// mudança de status, tudo lido e gravado pela API de Incident Response. Sem autenticação nesta
// versão (aviso na tela). Se a API falhar, a tela mostra o erro e nenhum dado inventado.
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { RateLimitedError } from "../../api";
import {
  type CreateInput,
  type Incident,
  type IncidentPage,
  type IncidentStatus,
  type ListFilters,
  type Priority,
  type Severity,
  type Summary,
  type TimelineEvent,
  IncidentApiError,
  PRIORITIES,
  SEVERITIES,
  STATUSES,
  createIncident,
  fetchIncident,
  fetchIncidents,
  fetchSummary,
  fetchTimeline,
  transitionIncident,
} from "./api";
import {
  DEMO_NOTICE,
  ERROR_TEXT,
  LIMITS,
  PRIORITY_LABEL,
  SEVERITY_LABEL,
  STATUS_LABEL,
  rateLimitText,
} from "./content";
import { FirstThirtyMinutes } from "./FirstThirtyMinutes";
import {
  CreateForm,
  IncidentFacts,
  IncidentTable,
  Pagination,
  SummaryCards,
  Timeline,
  TransitionPanel,
} from "./IncidentParts";

const PAGE_SIZE = 10;
const EMPTY_FILTERS: ListFilters = { status: "", severity: "", priority: "", q: "", limit: PAGE_SIZE, offset: 0 };

type ListState =
  | { kind: "loading" }
  | { kind: "error"; text: string; disabled: boolean }
  | { kind: "loaded"; page: IncidentPage };
type DetailState =
  | { kind: "none" }
  | { kind: "loading" }
  | { kind: "error"; text: string }
  | { kind: "loaded"; incident: Incident; timeline: TimelineEvent[] | "error" };
type Notice = { tone: "success" | "error"; text: string };

// Traduz a falha da API em texto de interface; nada do corpo da resposta é exibido.
// Um 404 sem incidente específico (lista, painel, criação) significa que a API administrativa não está
// montada neste ambiente; para um incidente específico, significa que ele não existe.
function failureText(error: unknown, fallback: string, notFound: string = ERROR_TEXT.adminDisabled): string {
  if (error instanceof RateLimitedError) return rateLimitText(error.retryAfterSeconds);
  if (error instanceof IncidentApiError) {
    if (error.status === 404) return notFound;
    if (error.status === 403 || error.code === "ADMIN_WRITE_DISABLED") return ERROR_TEXT.writeRestricted;
    if (error.status === 409) {
      return error.code === "INVALID_TRANSITION" ? ERROR_TEXT.invalidTransition : ERROR_TEXT.conflict;
    }
    if (error.status === 422) return ERROR_TEXT.invalidInput;
  }
  return fallback;
}

export function IncidentResponse() {
  const [filters, setFilters] = useState<ListFilters>(EMPTY_FILTERS);
  const [searchText, setSearchText] = useState("");
  const [list, setList] = useState<ListState>({ kind: "loading" });
  const [summary, setSummary] = useState<Summary | "loading" | "error">("loading");
  const [detail, setDetail] = useState<DetailState>({ kind: "none" });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [creating, setCreating] = useState(false);
  // Contadores que descartam respostas antigas quando uma consulta mais nova já foi disparada.
  const listRequest = useRef(0);
  const detailRequest = useRef(0);
  const summaryRequest = useRef(0);

  const loadList = useCallback((next: ListFilters) => {
    const request = ++listRequest.current;
    setList({ kind: "loading" });
    fetchIncidents(next).then(
      (page) => {
        if (request === listRequest.current) setList({ kind: "loaded", page });
      },
      (error: unknown) => {
        if (request === listRequest.current) {
          const disabled = error instanceof IncidentApiError && error.status === 404;
          setList({ kind: "error", text: failureText(error, ERROR_TEXT.load), disabled });
        }
      },
    );
  }, []);

  const loadSummary = useCallback(() => {
    const request = ++summaryRequest.current;
    fetchSummary().then(
      (value) => {
        if (request === summaryRequest.current) setSummary(value);
      },
      () => {
        if (request === summaryRequest.current) setSummary("error");
      },
    );
  }, []);

  const loadDetail = useCallback(async (id: string) => {
    const request = ++detailRequest.current;
    setDetail({ kind: "loading" });
    const [incident, timeline] = await Promise.allSettled([fetchIncident(id), fetchTimeline(id)]);
    if (request !== detailRequest.current) return;
    if (incident.status === "rejected") {
      setDetail({ kind: "error", text: failureText(incident.reason, ERROR_TEXT.detail, ERROR_TEXT.notFound) });
      return;
    }
    setDetail({
      kind: "loaded",
      incident: incident.value,
      timeline: timeline.status === "fulfilled" ? timeline.value.events : "error",
    });
  }, []);

  useEffect(() => loadList(filters), [filters, loadList]);
  useEffect(() => loadSummary(), [loadSummary]);

  function refreshLists() {
    loadList(filters);
    loadSummary();
  }

  function select(id: string) {
    setSelectedId(id);
    setNotice(null);
    void loadDetail(id);
  }

  function changeFilter(change: Partial<ListFilters>) {
    setFilters((current) => ({ ...current, ...change, offset: 0 }));
  }

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    changeFilter({ q: searchText.trim() });
  }

  function clearFilters() {
    setSearchText("");
    setFilters(EMPTY_FILTERS);
  }

  async function handleCreate(input: CreateInput): Promise<boolean> {
    try {
      const created = await createIncident(input);
      setCreating(false);
      setNotice({ tone: "success", text: "Incidente registrado." });
      setSelectedId(created.id);
      refreshLists();
      void loadDetail(created.id);
      return true;
    } catch (error) {
      setNotice({ tone: "error", text: failureText(error, ERROR_TEXT.create) });
      return false;
    }
  }

  async function handleTransition(incident: Incident, status: IncidentStatus, reason: string): Promise<void> {
    try {
      await transitionIncident(incident.id, status, incident.version, reason);
      setNotice({ tone: "success", text: `Status alterado para ${STATUS_LABEL[status]}.` });
    } catch (error) {
      setNotice({ tone: "error", text: failureText(error, ERROR_TEXT.transition, ERROR_TEXT.notFound) });
    }
    // Sucesso ou falha, os dados exibidos voltam a refletir o que está salvo.
    refreshLists();
    await loadDetail(incident.id);
  }

  const adminDisabled = list.kind === "error" && list.disabled;

  return (
    <section className="verify-card" id="incidentes" aria-labelledby="ir-title-heading">
      <h2 id="ir-title-heading">Resposta a incidentes</h2>
      <p className="disclaimer ir-notice"><span aria-hidden="true">ⓘ</span> {DEMO_NOTICE}</p>

      <SummaryCards summary={summary} />

      <div className="ir-toolbar">
        <form className="ir-filters" role="search" aria-label="Filtrar incidentes" onSubmit={search}>
          <div>
            <label htmlFor="ir-filter-status">Filtrar por status</label>
            <select
              id="ir-filter-status"
              value={filters.status}
              onChange={(event) => changeFilter({ status: event.target.value as IncidentStatus | "" })}
            >
              <option value="">Todos</option>
              {STATUSES.map((value) => <option key={value} value={value}>{STATUS_LABEL[value]}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="ir-filter-severity">Filtrar por severidade</label>
            <select
              id="ir-filter-severity"
              value={filters.severity}
              onChange={(event) => changeFilter({ severity: event.target.value as Severity | "" })}
            >
              <option value="">Todas</option>
              {SEVERITIES.map((value) => <option key={value} value={value}>{SEVERITY_LABEL[value]}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="ir-filter-priority">Filtrar por prioridade</label>
            <select
              id="ir-filter-priority"
              value={filters.priority}
              onChange={(event) => changeFilter({ priority: event.target.value as Priority | "" })}
            >
              <option value="">Todas</option>
              {PRIORITIES.map((value) => <option key={value} value={value}>{PRIORITY_LABEL[value]}</option>)}
            </select>
          </div>
          <div className="ir-search">
            <label htmlFor="ir-search">Buscar incidentes</label>
            <input
              id="ir-search"
              type="search"
              value={searchText}
              maxLength={LIMITS.search}
              autoComplete="off"
              placeholder="Título, categoria, origem ou ID"
              onChange={(event) => setSearchText(event.target.value)}
            />
          </div>
          <div className="ir-actions">
            <button type="submit" className="ir-secondary-button">Buscar</button>
            <button type="button" className="ir-secondary-button" onClick={clearFilters}>Limpar filtros</button>
          </div>
        </form>
        {!creating && !adminDisabled && (
          <button type="button" className="ir-confirm-button" onClick={() => { setCreating(true); setNotice(null); }}>
            Novo incidente
          </button>
        )}
      </div>

      <div aria-live="polite">
        {notice && (
          <p className={`ir-message ir-message-${notice.tone}`} role={notice.tone === "error" ? "alert" : "status"}>
            {notice.text}
          </p>
        )}
      </div>

      {creating && (
        <div className="result-card">
          <h3>Novo incidente</h3>
          <CreateForm onCreate={handleCreate} onCancel={() => setCreating(false)} />
        </div>
      )}

      <div className="ir-list" aria-busy={list.kind === "loading"}>
        {list.kind === "loading" && <p>Carregando incidentes…</p>}
        {list.kind === "error" && (
          <div className="warning-box" role="alert">
            <p>{list.text}</p>
            {!list.disabled && (
              <button type="button" className="ir-secondary-button" onClick={() => refreshLists()}>
                Tentar novamente
              </button>
            )}
          </div>
        )}
        {list.kind === "loaded" && (
          <>
            <IncidentTable page={list.page} selectedId={selectedId} onSelect={select} />
            {list.page.total > 0 && (
              <Pagination page={list.page} onChange={(offset) => setFilters((current) => ({ ...current, offset }))} />
            )}
          </>
        )}
      </div>

      {detail.kind !== "none" && (
        <article className="result-card ir-detail" aria-label="Detalhes do incidente">
          {detail.kind === "loading" && <p>Carregando detalhes…</p>}
          {detail.kind === "error" && <p role="alert">{detail.text}</p>}
          {detail.kind === "loaded" && (
            <>
              <IncidentFacts incident={detail.incident} />
              <TransitionPanel
                key={`${detail.incident.id}:${detail.incident.version}`}
                incident={detail.incident}
                onTransition={(status, reason) => handleTransition(detail.incident, status, reason)}
              />
              <FirstThirtyMinutes incident={detail.incident} />
              <h4>Timeline</h4>
              {detail.timeline === "error"
                ? <p role="alert">{ERROR_TEXT.timeline}</p>
                : <Timeline events={detail.timeline} />}
            </>
          )}
        </article>
      )}
    </section>
  );
}
