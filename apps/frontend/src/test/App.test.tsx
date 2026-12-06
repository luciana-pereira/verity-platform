import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { App } from "../App";
import { MessageResult, ResultCard } from "../components/ResultCard";
import { STATE_TEXT } from "../content";
import { codeRecognized, emptyMessage, jsonResponse, lookalike, message, recognized } from "./fixtures";

const registryOk = jsonResponse({
  payload: { registry_id: "verity-demo", trust_epoch: 1, sequence: 2, issued_at: "x", not_before: "x", expires_at: "2026-12-01T00:00:00Z" },
  signature: "s",
  key_id: "k",
});

function routeFetch(routes: Record<string, () => Response | Promise<Response>>) {
  const fn = vi.fn<typeof fetch>(async (input) => {
    const url = String(input);
    const route = routes[url];
    if (!route) throw new TypeError(`rota não simulada: ${url}`);
    return route();
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

// A tela inicial é o painel de Início; os fluxos de verificação ficam na tela Verificação (âncora #verificacao).
function renderVerification() {
  window.location.hash = "#verificacao";
  return render(<App />);
}

afterEach(() => {
  window.location.hash = "";
  vi.unstubAllGlobals();
  window.localStorage.clear();
  delete document.documentElement.dataset.theme;
});

test("cartão reconhecido: texto oficial, próxima ação do backend, versão e canais vinculados", () => {
  render(<ResultCard result={codeRecognized} title="Código" />);
  expect(screen.getByText(STATE_TEXT.RECOGNIZED)).toBeTruthy();
  expect(screen.getByText("Ação segura vinda do backend (código).")).toBeTruthy();
  expect(screen.getByText("época 1 · sequência 2")).toBeTruthy();
  expect(screen.getByText("Código de referência: Atualização cadastral")).toBeTruthy();
  const channels = screen.getAllByRole("listitem").filter((li) => li.closest(".bound-list"));
  expect(channels).toHaveLength(2);
  expect(within(channels[1]!).getByText("Não reconhecido")).toBeTruthy();
});

test("sinais de domínio parecido e mistura de alfabetos aparecem como aviso", () => {
  render(<ResultCard result={lookalike} title="Site" />);
  const note = screen.getByRole("note");
  expect(within(note).getByText(/se parece com um canal do registro/)).toBeTruthy();
  expect(within(note).getByText(/mistura alfabetos/)).toBeTruthy();
  expect(screen.getByText(STATE_TEXT.NOT_RECOGNIZED)).toBeTruthy();
});

test("mensagem sem identificador mostra o aviso e o estado", () => {
  render(<MessageResult result={emptyMessage} />);
  expect(screen.getByText(/Nenhum identificador verificável/)).toBeTruthy();
  expect(screen.getByText(STATE_TEXT.UNABLE_TO_CONFIRM)).toBeTruthy();
});

test("fluxo Instituição: consulta o canal e mostra o resultado com a Lina explicando", async () => {
  const fetchMock = routeFetch({ "/api/v1/registry/current": () => registryOk, "/api/v1/verifications": () => jsonResponse(recognized) });
  renderVerification();
  expect(await screen.findByText(/Registro assinado vigente, sequência 2/)).toBeTruthy();
  fireEvent.click(screen.getByRole("radio", { name: /Instituição/ }));
  fireEvent.change(screen.getByLabelText("Tipo de identificador"), { target: { value: "DOMAIN" } });
  fireEvent.change(screen.getByLabelText("Valor recebido"), { target: { value: "glina.example" } });
  fireEvent.click(screen.getByRole("button", { name: /Verificar agora/ }));
  expect(await screen.findByText(STATE_TEXT.RECOGNIZED)).toBeTruthy();
  const body = JSON.parse(String(fetchMock.mock.calls.find(([url]) => url === "/api/v1/verifications")![1]!.body));
  expect(body).toEqual({ input_type: "DOMAIN", value: "glina.example" });
  expect(document.querySelector(".lina-guide img")!.getAttribute("src")).toContain("lina-explicando.png");
  await waitFor(() => expect(document.activeElement?.textContent).toBe("Resultado"));
});

test("fluxo Mensagem com código opcional: chama os dois endpoints existentes", async () => {
  const fetchMock = routeFetch({
    "/api/v1/registry/current": () => registryOk,
    "/api/v1/verifications/message": () => jsonResponse(message),
    "/api/v1/verifications": () => jsonResponse(codeRecognized),
  });
  renderVerification();
  fireEvent.change(screen.getByLabelText("Cole a mensagem que recebeu"), { target: { value: "acesse https://glina.example" } });
  fireEvent.change(screen.getByLabelText(/Código de referência institucional/), { target: { value: "GLN202611" } });
  fireEvent.click(screen.getByRole("button", { name: /Verificar agora/ }));
  expect(await screen.findByText("Identificadores encontrados na mensagem: 2")).toBeTruthy();
  // Cartão do código: tipo e identificador separados no cabeçalho.
  const codeHeading = screen.getByRole("heading", { level: 3, name: "GLN202611" });
  expect(codeHeading.closest("article")!.querySelector(".result-kind")!.textContent).toBe("Código de referência");
  const codeCall = fetchMock.mock.calls.find(([url]) => url === "/api/v1/verifications")!;
  expect(JSON.parse(String(codeCall[1]!.body))).toEqual({ input_type: "INSTITUTION_REFERENCE_CODE", value: "GLN202611" });
  expect(document.querySelector(".lina-guide img")!.getAttribute("src")).toContain("lina-alerta.png");
});

test("serviço indisponível: mensagem de não confirmação, sem resultado inventado", async () => {
  routeFetch({
    "/api/v1/registry/current": () => jsonResponse({ reason_codes: ["REGISTRY_UNAVAILABLE"] }, 503),
    "/api/v1/verifications/message": () => { throw new TypeError("offline"); },
  });
  renderVerification();
  expect((await screen.findAllByText("Verificação indisponível")).length).toBeGreaterThan(0);
  fireEvent.change(screen.getByLabelText("Cole a mensagem que recebeu"), { target: { value: "oi" } });
  fireEvent.click(screen.getByRole("button", { name: /Verificar agora/ }));
  expect(await screen.findByText(/O serviço de verificação não respondeu/)).toBeTruthy();
  expect(screen.queryByText("Reconhecido no registro")).toBeNull();
});

test("limite de consultas (429): mensagem própria, sem resultado e sem dizer que o serviço caiu", async () => {
  routeFetch({
    "/api/v1/registry/current": () => registryOk,
    "/api/v1/verifications/message": () =>
      new Response('{"detail":"Too many requests."}', { status: 429, headers: { "Retry-After": "12" } }),
  });
  renderVerification();
  fireEvent.change(screen.getByLabelText("Cole a mensagem que recebeu"), { target: { value: "oi" } });
  fireEvent.click(screen.getByRole("button", { name: /Verificar agora/ }));
  expect(await screen.findByText("Muitas consultas em pouco tempo")).toBeTruthy();
  expect(screen.getByText(/Aguarde 12 segundos/)).toBeTruthy();
  expect(screen.getByText(/Nenhuma verificação foi feita agora/)).toBeTruthy();
  expect(screen.queryByText(/O serviço de verificação não respondeu/)).toBeNull();
  expect(screen.queryByText("Reconhecido no registro")).toBeNull();
  expect(screen.queryByText("Não reconhecido")).toBeNull();
  expect(document.querySelector(".lina-guide img")!.getAttribute("src")).toContain("lina-pensando.png");
  await waitFor(() => expect(document.activeElement?.textContent).toBe("Resultado"));
});

test("registro com resposta 200 inválida: não quebra a página nem mostra registro vigente", async () => {
  routeFetch({
    "/api/v1/registry/current": () => jsonResponse({ signature: "s", key_id: "k" }),
    "/api/v1/verifications": () => jsonResponse(recognized),
  });
  renderVerification();
  expect((await screen.findAllByText("Sem conexão com a verificação")).length).toBeGreaterThan(0);
  expect(screen.queryByText(/Registro assinado vigente/)).toBeNull();
  fireEvent.click(screen.getByRole("radio", { name: /Instituição/ }));
  fireEvent.change(screen.getByLabelText("Valor recebido"), { target: { value: "https://glina.example" } });
  fireEvent.click(screen.getByRole("button", { name: /Verificar agora/ }));
  expect(await screen.findByText(STATE_TEXT.RECOGNIZED)).toBeTruthy();
});

test("três temas: troca e persiste o tema escolhido", () => {
  routeFetch({ "/api/v1/registry/current": () => registryOk });
  render(<App />);
  // Um único controle de tema: o seletor do menu lateral.
  const select = screen.getByLabelText("Tema") as HTMLSelectElement;
  expect(Array.from(select.options).map((option) => option.textContent)).toEqual(["Claro", "Escuro", "Alto contraste"]);
  for (const id of ["dark", "contrast", "light"] as const) {
    fireEvent.change(select, { target: { value: id } });
    expect(document.documentElement.dataset.theme).toBe(id);
    expect(window.localStorage.getItem("verity-theme")).toBe(id);
    expect(select.value).toBe(id);
  }
});

test("Início: Lina acenando e atalhos para as telas", () => {
  routeFetch({ "/api/v1/registry/current": () => registryOk });
  render(<App />);
  expect(screen.getByAltText(/Lina, a guia da VERITY/).getAttribute("src")).toContain("lina-ola.png");
  expect(screen.getByRole("navigation", { name: "Acesso rápido" })).toBeTruthy();
});

test("botão desabilitado sem conteúdo na tela Verificação", () => {
  routeFetch({ "/api/v1/registry/current": () => registryOk });
  renderVerification();
  expect((screen.getByRole("button", { name: /Verificar agora/ }) as HTMLButtonElement).disabled).toBe(true);
});
