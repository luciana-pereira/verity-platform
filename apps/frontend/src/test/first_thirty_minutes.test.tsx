import { fireEvent, render, screen, within } from "@testing-library/react";
import type { Incident } from "../features/incident-response/api";
import { FirstThirtyMinutes, elapsedMinutes } from "../features/incident-response/FirstThirtyMinutes";
import { PLAYBOOK_STEPS } from "../features/incident-response/playbook";

const CREATED = "2026-12-02T12:00:00.000000Z";
const incident: Incident = {
  id: "0f6c1d4e-5b7a-4c2d-8e3f-9a1b2c3d4e5f",
  title: "Canal sob suspeita",
  description: "Relato sintético.",
  severity: "HIGH",
  priority: "P2",
  status: "OPEN",
  category: "CHANNEL_IMPERSONATION",
  source: "USER_REPORT",
  created_at: CREATED,
  updated_at: CREATED,
  closed_at: null,
  version: 1,
  allowed_transitions: ["INVESTIGATING"],
};

function at(minutes: number) {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(Date.parse(CREATED) + minutes * 60_000));
}

afterEach(() => {
  vi.useRealTimers();
  window.localStorage.clear();
});

test("o roteiro tem os seis períodos, cada um com responsável, ações, evidências e critério", () => {
  expect(PLAYBOOK_STEPS.map((step) => `${step.startMinute}-${step.endMinute}`)).toEqual(["0-5", "5-10", "10-15", "15-20", "20-25", "25-30"]);
  for (const step of PLAYBOOK_STEPS) {
    expect(step.owner).not.toBe("");
    expect(step.actions.length).toBeGreaterThan(0);
    expect(step.evidence.length).toBeGreaterThan(0);
    expect(step.completion).not.toBe("");
  }
});

test("o tempo decorrido vem do registro do incidente e congela quando ele é encerrado", () => {
  const start = Date.parse(CREATED);
  expect(elapsedMinutes(incident, start + 12 * 60_000)).toBe(12);
  expect(elapsedMinutes({ created_at: CREATED, closed_at: "2026-12-02T12:20:00.000000Z" }, start + 90 * 60_000)).toBe(20);
  expect(elapsedMinutes({ created_at: "inválido", closed_at: null }, start)).toBe(0);
});

test("a etapa do momento fica em andamento, as anteriores fora do prazo e as seguintes pendentes", () => {
  at(12);
  render(<FirstThirtyMinutes incident={incident} />);
  expect(screen.getByRole("status").textContent).toContain("12 min");
  const steps = screen.getAllByRole("group");
  expect(within(steps[0]!).getByText("Fora do prazo")).toBeTruthy();
  expect(within(steps[1]!).getByText("Fora do prazo")).toBeTruthy();
  expect(within(steps[2]!).getByText("Em andamento")).toBeTruthy();
  expect(within(steps[3]!).getByText("Pendente")).toBeTruthy();
});

test("passados os 30 minutos, o aviso diz que o prazo terminou e o roteiro segue como checklist", () => {
  at(45);
  render(<FirstThirtyMinutes incident={incident} />);
  expect(screen.getByRole("status").textContent).toContain("O prazo de 30 minutos terminou");
});

test("marcar todas as ações conclui a etapa, e as marcações persistem só no navegador", () => {
  at(2);
  const { unmount } = render(<FirstThirtyMinutes incident={incident} />);
  const first = screen.getAllByRole("group")[0]!;
  for (const box of within(first).getAllByRole("checkbox").slice(0, PLAYBOOK_STEPS[0]!.actions.length)) fireEvent.click(box);
  expect(within(first).getByText("Concluída")).toBeTruthy();
  expect(window.localStorage.getItem(`verity-playbook:${incident.id}`)).toContain("m00-a1");
  unmount();

  render(<FirstThirtyMinutes incident={incident} />);
  expect(within(screen.getAllByRole("group")[0]!).getByText("Concluída")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Limpar marcações" }));
  expect(within(screen.getAllByRole("group")[0]!).getByText("Em andamento")).toBeTruthy();
});

test("deixa claro que não envia mensagens, não revoga registros e não executa transações", () => {
  at(1);
  render(<FirstThirtyMinutes incident={incident} />);
  expect(screen.getByText(/não envia mensagens, não revoga registros e não executa transações/)).toBeTruthy();
});
