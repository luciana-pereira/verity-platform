import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { RateLimitedError, ServiceUnavailableError } from "../api";
import {
  type Incident,
  type ListFilters,
  IncidentApiError,
  createIncident,
  fetchIncidents,
  fetchSummary,
  transitionIncident,
} from "../features/incident-response/api";
import { IncidentResponse } from "../features/incident-response/IncidentResponse";
import { jsonResponse } from "./fixtures";

// Formato real das respostas de /api/v1/admin/incidents (apps/backend/.../incident_response/presentation).
// A API não tem autenticação e só existe quando o servidor a liga de propósito.
const ID = "0f6c1d4e-5b7a-4c2d-8e3f-9a1b2c3d4e5f";
const incident: Incident = {
  id: ID,
  title: "Canal falso reportado",
  description: "Relato sintético de um site parecido com o oficial.",
  severity: "HIGH",
  priority: "P2",
  status: "OPEN",
  category: "CHANNEL_IMPERSONATION",
  source: "USER_REPORT",
  created_at: "2026-12-01T12:00:00.000000Z",
  updated_at: "2026-12-01T12:00:00.000000Z",
  closed_at: null,
  version: 1,
  allowed_transitions: ["INVESTIGATING"],
};
const page = (items: Incident[], total = items.length) => ({ items, total, limit: 10, offset: 0 });
const summary = { total: 4, open: 1, investigating: 1, containment: 0, resolved: 1, closed: 1, critical_active: 2 };
const timeline = {
  incident_id: ID,
  events: [
    { id: "e1", event_type: "CREATED", occurred_at: "2026-12-01T12:00:00.000000Z", previous_status: null, new_status: "OPEN", description: "Incident created" },
  ],
};

type Handler = (init: RequestInit | undefined) => Response | Promise<Response>;

// Roteia por "MÉTODO caminho"; rota não simulada vira falha de rede, como um backend fora do ar.
function routeFetch(routes: Record<string, Handler>) {
  const fn = vi.fn<typeof fetch>(async (input, init) => {
    const url = String(input);
    const path = url.split("?")[0]!;
    const handler = routes[`${init?.method ?? "GET"} ${path}`];
    if (!handler) throw new TypeError(`rota não simulada: ${url}`);
    return handler(init);
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

const baseRoutes = (): Record<string, Handler> => ({
  "GET /api/v1/admin/incidents": () => jsonResponse(page([incident])),
  "GET /api/v1/admin/incidents/summary": () => jsonResponse(summary),
  [`GET /api/v1/admin/incidents/${ID}`]: () => jsonResponse(incident),
  [`GET /api/v1/admin/incidents/${ID}/timeline`]: () => jsonResponse(timeline),
});

const filters: ListFilters = { status: "", severity: "", priority: "", q: "", limit: 10, offset: 0 };

afterEach(() => vi.unstubAllGlobals());

test("fetchIncidents envia só os filtros preenchidos, na mesma origem", async () => {
  const fetchMock = routeFetch(baseRoutes());
  await fetchIncidents({ ...filters, status: "OPEN", q: "  rollback  ", offset: 20 });
  const [url, init] = fetchMock.mock.calls[0]!;
  expect(url).toBe("/api/v1/admin/incidents?limit=10&offset=20&status=OPEN&q=rollback");
  expect(init?.credentials).toBe("same-origin");
});

test("resposta fora do contrato vira serviço indisponível, nunca um incidente", async () => {
  routeFetch({ "GET /api/v1/admin/incidents": () => jsonResponse({ items: [{ id: 1 }], total: 1, limit: 10, offset: 0 }) });
  await expect(fetchIncidents(filters)).rejects.toBeInstanceOf(ServiceUnavailableError);
  routeFetch({ "GET /api/v1/admin/incidents/summary": () => jsonResponse({ total: "4" }) });
  await expect(fetchSummary()).rejects.toBeInstanceOf(ServiceUnavailableError);
});

test("erros do servidor são classificados sem expor o corpo da resposta", async () => {
  routeFetch({
    "POST /api/v1/admin/incidents": () => jsonResponse({ detail: "x", code: "INVALID_INCIDENT" }, 422),
    [`POST /api/v1/admin/incidents/${ID}/transitions`]: () => jsonResponse({ detail: "Too many requests." }, 429),
  });
  const failure = await createIncident({
    title: "t", description: "", severity: "LOW", priority: "P4", category: "OTHER", source: "OPERATOR",
  }).catch((error: unknown) => error);
  expect(failure).toBeInstanceOf(IncidentApiError);
  expect((failure as IncidentApiError).code).toBe("INVALID_INCIDENT");
  await expect(transitionIncident(ID, "INVESTIGATING", 1, "")).rejects.toBeInstanceOf(RateLimitedError);
});

test("modo público (ADR-0025): escrita sem credencial é recusada e a indisponível é distinguida", async () => {
  const input = { title: "t", description: "", severity: "LOW", priority: "P4", category: "OTHER", source: "OPERATOR" } as const;
  routeFetch({
    "POST /api/v1/admin/incidents": () => jsonResponse({ detail: "x", code: "ADMIN_CREDENTIAL_INVALID" }, 403),
  });
  const forbidden = await createIncident(input).catch((error: unknown) => error);
  expect(forbidden).toBeInstanceOf(IncidentApiError);
  expect((forbidden as IncidentApiError).status).toBe(403);
  routeFetch({
    "POST /api/v1/admin/incidents": () => jsonResponse({ detail: "x", code: "ADMIN_WRITE_DISABLED" }, 503),
  });
  const disabled = await createIncident(input).catch((error: unknown) => error);
  expect((disabled as IncidentApiError).code).toBe("ADMIN_WRITE_DISABLED");
  routeFetch({ "POST /api/v1/admin/incidents": () => jsonResponse({ detail: "x", code: "STORE_UNAVAILABLE" }, 503) });
  await expect(createIncident(input)).rejects.toBeInstanceOf(ServiceUnavailableError);
});

test("transitionIncident envia a versão lida e só inclui o motivo quando existe", async () => {
  const fetchMock = routeFetch({
    [`POST /api/v1/admin/incidents/${ID}/transitions`]: () => jsonResponse({ ...incident, status: "INVESTIGATING", version: 2 }),
  });
  await transitionIncident(ID, "INVESTIGATING", 1, "  ");
  await transitionIncident(ID, "INVESTIGATING", 1, " Triagem ");
  const bodies = fetchMock.mock.calls.map(([, init]) => JSON.parse(String(init?.body)));
  expect(bodies).toEqual([
    { new_status: "INVESTIGATING", expected_version: 1 },
    { new_status: "INVESTIGATING", expected_version: 1, reason: "Triagem" },
  ]);
});

test("mostra o painel e a lista com os dados reais da API, severidade e status em texto", async () => {
  routeFetch(baseRoutes());
  render(<IncidentResponse />);
  const row = (await screen.findByRole("button", { name: "Canal falso reportado" })).closest("tr")!;
  expect(within(row).getByText("Alta")).toBeTruthy();
  expect(within(row).getByText("P2")).toBeTruthy();
  expect(within(row).getByText("Aberto")).toBeTruthy();
  expect(within(row).getByText("Canal ou site que imita o oficial")).toBeTruthy();
  expect(within(row).getByText("Relato de usuário")).toBeTruthy();
  expect(within(row).getByText(ID.slice(0, 8))).toBeTruthy();
  const indicators = screen.getByLabelText("Indicadores de incidentes");
  expect(within(indicators).getByText("Total de incidentes").nextElementSibling?.textContent).toBe("4");
  expect(within(indicators).getByText("Críticos ativos").nextElementSibling?.textContent).toBe("2");
  expect(screen.getByText(/sem autenticação/i)).toBeTruthy();
});

test("API indisponível mostra erro e nenhuma linha inventada", async () => {
  routeFetch({});
  render(<IncidentResponse />);
  expect(await screen.findByText(/Não foi possível carregar os incidentes agora/)).toBeTruthy();
  expect(screen.getByText("Indicadores indisponíveis no momento.")).toBeTruthy();
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.getByRole("button", { name: "Tentar novamente" })).toBeTruthy();
});

test("lista vazia é dita como vazia, sem exemplos", async () => {
  routeFetch({ ...baseRoutes(), "GET /api/v1/admin/incidents": () => jsonResponse(page([])) });
  render(<IncidentResponse />);
  expect(await screen.findByText("Nenhum incidente encontrado para estes filtros.")).toBeTruthy();
  expect(screen.queryByRole("table")).toBeNull();
});

test("título com marcação é exibido como texto, nunca como elemento", async () => {
  const payload = "<img src=x onerror=alert(1)><script>alert(2)</script>";
  routeFetch({ ...baseRoutes(), "GET /api/v1/admin/incidents": () => jsonResponse(page([{ ...incident, title: payload }])) });
  render(<IncidentResponse />);
  const button = await screen.findByRole("button", { name: payload });
  expect(button.textContent).toBe(payload);
  expect(document.querySelector("img[src='x']")).toBeNull();
  expect(document.querySelectorAll("script").length).toBe(0);
});

test("filtros e busca refazem a consulta com os parâmetros da API", async () => {
  const fetchMock = routeFetch(baseRoutes());
  render(<IncidentResponse />);
  await screen.findByRole("button", { name: "Canal falso reportado" });
  fireEvent.change(screen.getByLabelText("Filtrar por status"), { target: { value: "INVESTIGATING" } });
  fireEvent.change(screen.getByLabelText("Filtrar por severidade"), { target: { value: "CRITICAL" } });
  fireEvent.change(screen.getByLabelText("Filtrar por prioridade"), { target: { value: "P1" } });
  fireEvent.change(screen.getByLabelText("Buscar incidentes"), { target: { value: "rollback" } });
  fireEvent.click(screen.getByRole("button", { name: "Buscar" }));
  await waitFor(() => {
    const urls = fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls).toContain("/api/v1/admin/incidents?limit=10&offset=0&status=INVESTIGATING&severity=CRITICAL&priority=P1&q=rollback");
  });
});

test("paginação pede o deslocamento seguinte", async () => {
  const fetchMock = routeFetch({
    ...baseRoutes(),
    "GET /api/v1/admin/incidents": () => jsonResponse(page([incident], 25)),
  });
  render(<IncidentResponse />);
  expect(await screen.findByText(/Página 1 de 3 · 25 incidentes/)).toBeTruthy();
  expect((screen.getByRole("button", { name: "Anterior" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Próxima" }));
  await waitFor(() => {
    expect(fetchMock.mock.calls.map(([url]) => String(url))).toContain("/api/v1/admin/incidents?limit=10&offset=10");
  });
});

test("detalhes mostram os campos e a timeline, e só oferecem as transições da API", async () => {
  routeFetch(baseRoutes());
  render(<IncidentResponse />);
  fireEvent.click(await screen.findByRole("button", { name: "Canal falso reportado" }));
  const detail = await screen.findByRole("article", { name: "Detalhes do incidente" });
  await within(detail).findByText("Relato sintético de um site parecido com o oficial.");
  expect(within(detail).getByText(ID)).toBeTruthy();
  const events = within(within(detail).getByRole("list", { name: "Timeline do incidente" })).getAllByRole("listitem");
  expect(events).toHaveLength(1);
  expect(within(events[0]!).getByText("Incidente registrado")).toBeTruthy();
  expect(within(detail).getByRole("button", { name: "Mover para Em investigação" })).toBeTruthy();
  expect(within(detail).queryByRole("button", { name: /Mover para Encerrado/ })).toBeNull();
  expect(within(detail).queryByRole("button", { name: /Mover para Resolvido/ })).toBeNull();
});

test("a mudança de status pede confirmação e só então chama a API, com a versão lida", async () => {
  const posts: unknown[] = [];
  const routes = baseRoutes();
  routes[`POST /api/v1/admin/incidents/${ID}/transitions`] = (init) => {
    posts.push(JSON.parse(String(init?.body)));
    return jsonResponse({ ...incident, status: "INVESTIGATING", version: 2, allowed_transitions: ["CONTAINMENT", "RESOLVED"] });
  };
  routeFetch(routes);
  render(<IncidentResponse />);
  fireEvent.click(await screen.findByRole("button", { name: "Canal falso reportado" }));
  fireEvent.click(await screen.findByRole("button", { name: "Mover para Em investigação" }));
  expect(posts).toHaveLength(0);
  const confirmation = screen.getByRole("group", { name: "Confirmar mudança de status" });
  expect(within(confirmation).getByText(/O registro entra na timeline/)).toBeTruthy();
  fireEvent.change(within(confirmation).getByLabelText("Motivo (opcional)"), { target: { value: "Triagem iniciada" } });
  fireEvent.click(within(confirmation).getByRole("button", { name: "Confirmar mudança" }));
  expect(await screen.findByText("Status alterado para Em investigação.")).toBeTruthy();
  expect(posts).toEqual([{ new_status: "INVESTIGATING", expected_version: 1, reason: "Triagem iniciada" }]);
});

test("cancelar a confirmação não altera nada", async () => {
  const fetchMock = routeFetch(baseRoutes());
  render(<IncidentResponse />);
  fireEvent.click(await screen.findByRole("button", { name: "Canal falso reportado" }));
  fireEvent.click(await screen.findByRole("button", { name: "Mover para Em investigação" }));
  fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));
  expect(screen.queryByRole("group", { name: "Confirmar mudança de status" })).toBeNull();
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
});

test("conflito de versão avisa e recarrega o incidente salvo", async () => {
  const routes = baseRoutes();
  routes[`POST /api/v1/admin/incidents/${ID}/transitions`] = () =>
    jsonResponse({ detail: "Incident was changed by another request.", code: "VERSION_CONFLICT" }, 409);
  routeFetch(routes);
  render(<IncidentResponse />);
  fireEvent.click(await screen.findByRole("button", { name: "Canal falso reportado" }));
  fireEvent.click(await screen.findByRole("button", { name: "Mover para Em investigação" }));
  fireEvent.click(screen.getByRole("button", { name: "Confirmar mudança" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toMatch(/foi alterado por outra requisição/);
  expect(await screen.findByRole("button", { name: "Mover para Em investigação" })).toBeTruthy();
});

test("falha ao alterar o status mostra erro e não finge sucesso", async () => {
  const routes = baseRoutes();
  routes[`POST /api/v1/admin/incidents/${ID}/transitions`] = () => jsonResponse({ detail: "boom" }, 503);
  routeFetch(routes);
  render(<IncidentResponse />);
  fireEvent.click(await screen.findByRole("button", { name: "Canal falso reportado" }));
  fireEvent.click(await screen.findByRole("button", { name: "Mover para Em investigação" }));
  fireEvent.click(screen.getByRole("button", { name: "Confirmar mudança" }));
  expect((await screen.findAllByRole("alert")).some((el) => /Nada foi alterado/.test(el.textContent ?? ""))).toBe(true);
  expect(screen.queryByText(/Status alterado para/)).toBeNull();
});

test("encerrar avisa que é definitivo antes de confirmar", async () => {
  const resolved: Incident = { ...incident, status: "RESOLVED", version: 3, allowed_transitions: ["INVESTIGATING", "CLOSED"] };
  const routes = baseRoutes();
  routes[`GET /api/v1/admin/incidents/${ID}`] = () => jsonResponse(resolved);
  routeFetch(routes);
  render(<IncidentResponse />);
  fireEvent.click(await screen.findByRole("button", { name: "Canal falso reportado" }));
  fireEvent.click(await screen.findByRole("button", { name: "Mover para Encerrado" }));
  expect(screen.getByText(/Encerrar é definitivo: o incidente não poderá ser reaberto/)).toBeTruthy();
  expect(screen.getByText(/deixa de contar como crítico ativo/)).toBeTruthy();
});

test("incidente encerrado é terminal: sem ações de status e com a explicação", async () => {
  const closed: Incident = {
    ...incident, status: "CLOSED", version: 4, closed_at: "2026-12-01T12:30:00.000000Z", allowed_transitions: [],
  };
  const routes = baseRoutes();
  routes["GET /api/v1/admin/incidents"] = () => jsonResponse(page([closed]));
  routes[`GET /api/v1/admin/incidents/${ID}`] = () => jsonResponse(closed);
  routeFetch(routes);
  render(<IncidentResponse />);
  fireEvent.click(await screen.findByRole("button", { name: "Canal falso reportado" }));
  const detail = await screen.findByRole("article", { name: "Detalhes do incidente" });
  expect(await within(detail).findByText(/Incidente encerrado: o estado é terminal/)).toBeTruthy();
  expect(within(detail).queryByRole("button", { name: /Mover para/ })).toBeNull();
  expect(within(detail).queryByText(/reaberto para investigação/)).toBeNull();
});

test("API administrativa desligada (404) mostra o aviso, sem botão de criação nem dados inventados", async () => {
  routeFetch({
    "GET /api/v1/admin/incidents": () => jsonResponse({ detail: "Not Found" }, 404),
    "GET /api/v1/admin/incidents/summary": () => jsonResponse({ detail: "Not Found" }, 404),
  });
  render(<IncidentResponse />);
  expect(await screen.findByText(/A API administrativa de incidentes está desligada neste ambiente/)).toBeTruthy();
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.queryByRole("button", { name: "Novo incidente" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Tentar novamente" })).toBeNull();
});
test("formulário valida antes de enviar e não chama a API com dados inválidos", async () => {
  const fetchMock = routeFetch(baseRoutes());
  render(<IncidentResponse />);
  await screen.findByRole("button", { name: "Canal falso reportado" });
  fireEvent.click(screen.getByRole("button", { name: "Novo incidente" }));
  fireEvent.click(screen.getByRole("button", { name: "Registrar incidente" }));
  expect(await screen.findByText("Informe um título.")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Título do incidente"), { target: { value: "<b>negrito</b>" } });
  fireEvent.click(screen.getByRole("button", { name: "Registrar incidente" }));
  expect(await screen.findByText("Não use marcação HTML.")).toBeTruthy();
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
});

test("criar incidente envia os campos escolhidos e atualiza lista e detalhes", async () => {
  const posts: unknown[] = [];
  const routes = baseRoutes();
  routes["POST /api/v1/admin/incidents"] = (init) => {
    posts.push(JSON.parse(String(init?.body)));
    return jsonResponse(incident, 201);
  };
  routeFetch(routes);
  render(<IncidentResponse />);
  await screen.findByRole("button", { name: "Canal falso reportado" });
  fireEvent.click(screen.getByRole("button", { name: "Novo incidente" }));
  fireEvent.change(screen.getByLabelText("Título do incidente"), { target: { value: "  Canal falso reportado  " } });
  fireEvent.change(screen.getByLabelText("Descrição do incidente"), { target: { value: "Relato sintético." } });
  fireEvent.change(screen.getByLabelText("Severidade"), { target: { value: "CRITICAL" } });
  fireEvent.change(screen.getByLabelText("Prioridade"), { target: { value: "P1" } });
  fireEvent.change(screen.getByLabelText("Categoria"), { target: { value: "KEY_MANAGEMENT" } });
  fireEvent.change(screen.getByLabelText("Origem"), { target: { value: "ROLLBACK_SIGNAL" } });
  fireEvent.click(screen.getByRole("button", { name: "Registrar incidente" }));
  expect(await screen.findByText("Incidente registrado.")).toBeTruthy();
  expect(posts).toEqual([{
    title: "Canal falso reportado",
    description: "Relato sintético.",
    severity: "CRITICAL",
    priority: "P1",
    category: "KEY_MANAGEMENT",
    source: "ROLLBACK_SIGNAL",
  }]);
  expect(screen.queryByRole("form", { name: "Registrar incidente" })).toBeNull();
  expect(await screen.findByRole("article", { name: "Detalhes do incidente" })).toBeTruthy();
});

test("limite de requisições na criação tem mensagem própria e mantém o formulário", async () => {
  const routes = baseRoutes();
  routes["POST /api/v1/admin/incidents"] = () =>
    new Response(JSON.stringify({ detail: "Too many requests." }), { status: 429, headers: { "Retry-After": "12" } });
  routeFetch(routes);
  render(<IncidentResponse />);
  await screen.findByRole("button", { name: "Canal falso reportado" });
  fireEvent.click(screen.getByRole("button", { name: "Novo incidente" }));
  fireEvent.change(screen.getByLabelText("Título do incidente"), { target: { value: "Teste" } });
  fireEvent.click(screen.getByRole("button", { name: "Registrar incidente" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Aguarde 12 segundos/);
  expect(screen.getByLabelText("Título do incidente")).toBeTruthy();
});
