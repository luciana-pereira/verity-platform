// Roteiro dos primeiros 30 minutos (Resposta a incidentes). O tempo decorrido sai do registro real
// do incidente (`created_at`, e `closed_at` quando encerrado). As marcações são do operador e
// ficam só neste navegador; nada é enviado ao servidor.
import { useEffect, useState } from "react";
import type { Incident } from "./api";
import { PLAYBOOK_MINUTES, PLAYBOOK_NOTICE, PLAYBOOK_STEPS, type PlaybookStep } from "./playbook";

const STORAGE_PREFIX = "verity-playbook:";
const TICK_MS = 30_000;

type Marks = Record<string, true>;

function loadMarks(incidentId: string): Marks {
  try {
    const raw = window.localStorage.getItem(STORAGE_PREFIX + incidentId);
    const parsed: unknown = raw ? JSON.parse(raw) : {};
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) return {};
    return Object.fromEntries(Object.entries(parsed).filter(([, value]) => value === true)) as Marks;
  } catch {
    return {};
  }
}

function saveMarks(incidentId: string, marks: Marks): void {
  try {
    window.localStorage.setItem(STORAGE_PREFIX + incidentId, JSON.stringify(marks));
  } catch {
    // sem armazenamento: as marcações valem só nesta tela
  }
}

export function elapsedMinutes(incident: Pick<Incident, "created_at" | "closed_at">, now: number): number {
  const start = Date.parse(incident.created_at);
  const end = incident.closed_at ? Date.parse(incident.closed_at) : now;
  if (Number.isNaN(start) || Number.isNaN(end)) return 0;
  return Math.max(0, (end - start) / 60_000);
}

type StepState = "done" | "late" | "current" | "pending";

const STATE_TEXT: Record<StepState, string> = {
  done: "Concluída",
  late: "Fora do prazo",
  current: "Em andamento",
  pending: "Pendente",
};

function stepState(step: PlaybookStep, elapsed: number, actionsDone: boolean): StepState {
  if (actionsDone) return "done";
  if (elapsed >= step.endMinute) return "late";
  if (elapsed >= step.startMinute) return "current";
  return "pending";
}

function pad(value: number): string {
  return String(value).padStart(2, "0");
}

export function FirstThirtyMinutes({ incident }: { incident: Incident }) {
  const [marks, setMarks] = useState<Marks>(() => loadMarks(incident.id));
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (incident.closed_at) return;
    const timer = window.setInterval(() => setNow(Date.now()), TICK_MS);
    return () => window.clearInterval(timer);
  }, [incident.closed_at]);

  function toggle(id: string) {
    setMarks((current) => {
      const next = { ...current };
      if (next[id]) delete next[id];
      else next[id] = true;
      saveMarks(incident.id, next);
      return next;
    });
  }

  function clearMarks() {
    setMarks({});
    saveMarks(incident.id, {});
  }

  const elapsed = elapsedMinutes(incident, now);
  const shown = Math.floor(elapsed);
  const over = elapsed >= PLAYBOOK_MINUTES;
  const total = PLAYBOOK_STEPS.reduce((sum, step) => sum + step.actions.length, 0);
  const done = PLAYBOOK_STEPS.reduce((sum, step) => sum + step.actions.filter((a) => marks[a.id]).length, 0);

  return (
    <section className="playbook" aria-labelledby="playbook-title">
      <h4 id="playbook-title">Primeiros 30 minutos</h4>
      <p className="disclaimer playbook-notice"><span aria-hidden="true">ⓘ</span> {PLAYBOOK_NOTICE}</p>
      <p className="playbook-clock" role="status">
        {incident.closed_at ? "Duração até o encerramento" : "Tempo desde o registro"}: <strong>{shown} min</strong>
        {over ? ". O prazo de 30 minutos terminou; o roteiro continua como checklist." : ` de ${PLAYBOOK_MINUTES}.`}
        {" "}Ações marcadas: {done} de {total}.
      </p>
      <ol className="playbook-steps">
        {PLAYBOOK_STEPS.map((step) => {
          const actionsDone = step.actions.every((action) => marks[action.id]);
          const state = stepState(step, elapsed, actionsDone);
          const doneCount = step.actions.filter((action) => marks[action.id]).length;
          return (
            <li key={step.id} className={`playbook-step playbook-${state}`} aria-current={state === "current" ? "step" : undefined}>
              <fieldset>
                <legend>
                  <span className="playbook-range">{pad(step.startMinute)}–{pad(step.endMinute)} min</span>
                  <span className="playbook-title">{step.title}</span>
                  <span className={`playbook-state playbook-state-${state}`}>{STATE_TEXT[state]}</span>
                </legend>
                <p className="playbook-owner"><strong>Responsável:</strong> {step.owner}</p>
                <p className="playbook-progress">{doneCount} de {step.actions.length} ações</p>
                <ul className="playbook-list">
                  {step.actions.map((action) => (
                    <li key={action.id}>
                      <label>
                        <input type="checkbox" checked={Boolean(marks[action.id])} onChange={() => toggle(action.id)} />
                        <span>{action.text}</span>
                      </label>
                    </li>
                  ))}
                </ul>
                <p className="playbook-subtitle">Evidências a registrar</p>
                <ul className="playbook-list playbook-evidence">
                  {step.evidence.map((item) => (
                    <li key={item.id}>
                      <label>
                        <input type="checkbox" checked={Boolean(marks[item.id])} onChange={() => toggle(item.id)} />
                        <span>{item.text}</span>
                      </label>
                    </li>
                  ))}
                </ul>
                <p className="playbook-completion"><strong>Critério de conclusão:</strong> {step.completion}</p>
                {step.note && <p className="playbook-note">{step.note}</p>}
              </fieldset>
            </li>
          );
        })}
      </ol>
      <button type="button" className="ir-secondary-button" onClick={clearMarks}>Limpar marcações</button>
    </section>
  );
}
