import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { App } from "../App";
import { initialTheme } from "../theme";
import { jsonResponse } from "./fixtures";

const chatReply = { topic: "PHISHING", text: "Phishing é quando alguém tenta enganar você.", sources: [] };

function stubApi() {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>(async (input) => {
      const url = String(input);
      if (url === "/api/v1/lina-chat/messages") return jsonResponse(chatReply);
      throw new TypeError(`rota não simulada: ${url}`);
    }),
  );
}

afterEach(() => {
  window.location.hash = "";
  vi.unstubAllGlobals();
  window.localStorage.clear();
  delete document.documentElement.dataset.theme;
});

test("tema escuro é o padrão quando não há escolha salva", () => {
  expect(initialTheme()).toBe("dark");
});

test("o menu lateral lista todas as telas e marca a atual", () => {
  stubApi();
  render(<App />);
  const nav = screen.getByRole("navigation", { name: "Navegação principal" });
  const labels = Array.from(nav.querySelectorAll("a")).map((link) => link.textContent);
  expect(labels).toEqual(["Início", "Verificação", "Transações", "Incidentes", "Registro de Confiança", "Sobre"]);
  expect(nav.querySelector('[aria-current="page"]')?.textContent).toBe("Início");
});

test("navegar pelo menu mostra só a tela escolhida e mantém o que foi digitado", async () => {
  stubApi();
  render(<App />);
  fireEvent.click(screen.getByRole("link", { name: "Verificação" }));
  await waitFor(() => expect(screen.getByRole("heading", { level: 1, name: "Verificação" })).toBeTruthy());
  fireEvent.change(screen.getByLabelText("Cole a mensagem que recebeu"), { target: { value: "rascunho" } });

  fireEvent.click(screen.getByRole("link", { name: "Sobre" }));
  await waitFor(() => expect(screen.getByRole("heading", { level: 1, name: "Sobre" })).toBeTruthy());
  expect(screen.queryByRole("heading", { level: 1, name: "Verificação" })).toBeNull();

  fireEvent.click(screen.getByRole("link", { name: "Verificação" }));
  await waitFor(() => expect(screen.getByRole("heading", { level: 1, name: "Verificação" })).toBeTruthy());
  expect((screen.getByLabelText("Cole a mensagem que recebeu") as HTMLTextAreaElement).value).toBe("rascunho");
});

test("botão flutuante da Lina abre e fecha o chat, e a conversa continua depois de reabrir", async () => {
  stubApi();
  render(<App />);
  const fab = () => screen.getByRole("button", { name: /chat com a Lina/ });
  const panel = () => document.getElementById("lina-panel")!;
  expect(fab().getAttribute("aria-expanded")).toBe("false");
  expect(panel().hidden).toBe(true);

  fireEvent.click(fab());
  expect(panel().hidden).toBe(false);
  expect(fab().getAttribute("aria-expanded")).toBe("true");
  const input = screen.getByLabelText("Sua mensagem para a Lina");
  fireEvent.change(input, { target: { value: "Recebi um phishing" } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar" }));
  expect(await screen.findByText(chatReply.text)).toBeTruthy();

  fireEvent.click(fab()); // segundo clique no ícone fecha
  expect(fab().getAttribute("aria-expanded")).toBe("false");
  expect(panel().hidden).toBe(true);

  fireEvent.click(fab());
  expect(screen.getByText(chatReply.text)).toBeTruthy();
});

test("o chat da Lina fecha pelo botão Fechar e pela tecla Escape", () => {
  stubApi();
  render(<App />);
  const fab = screen.getByRole("button", { name: /chat com a Lina/ });
  fireEvent.click(fab);
  fireEvent.click(screen.getByRole("button", { name: "Fechar conversa com a Lina" }));
  expect(fab.getAttribute("aria-expanded")).toBe("false");

  fireEvent.click(fab);
  fireEvent.keyDown(screen.getByLabelText("Sua mensagem para a Lina"), { key: "Escape" });
  expect(fab.getAttribute("aria-expanded")).toBe("false");
});

test("seletor de tema no menu troca o tema e persiste a escolha", () => {
  stubApi();
  render(<App />);
  const select = screen.getByLabelText("Tema") as HTMLSelectElement;
  expect(select.value).toBe("dark");
  fireEvent.change(select, { target: { value: "light" } });
  expect(document.documentElement.dataset.theme).toBe("light");
  expect(window.localStorage.getItem("verity-theme")).toBe("light");
  fireEvent.change(select, { target: { value: "contrast" } });
  expect(document.documentElement.dataset.theme).toBe("contrast");
});

test("menu recolhido: dica aparece ao passar o mouse ou focar, e some ao sair ou com Escape", () => {
  stubApi();
  render(<App />);
  const link = screen.getByRole("link", { name: "Verificação" });
  fireEvent.mouseEnter(link);
  expect(document.querySelector(".nav-tooltip")).toBeNull(); // menu expandido: sem dica, o rótulo já aparece

  fireEvent.click(screen.getByRole("button", { name: "Menu compacto" }));
  fireEvent.mouseEnter(link);
  expect(document.querySelector(".nav-tooltip")?.textContent).toBe("Verificação");
  fireEvent.mouseLeave(link);
  expect(document.querySelector(".nav-tooltip")).toBeNull();

  fireEvent.focus(link);
  expect(document.querySelector(".nav-tooltip")?.textContent).toBe("Verificação");
  fireEvent.keyDown(window, { key: "Escape" });
  expect(document.querySelector(".nav-tooltip")).toBeNull();

  fireEvent.mouseEnter(screen.getByLabelText("Tema").parentElement!);
  expect(document.querySelector(".nav-tooltip")?.textContent).toBe("Tema: Escuro");
});

/** Simula a largura da tela: `drawer` = telas até 1023 px (menu em gaveta). */
function stubViewport(drawer: boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(max-width: 1023px)" ? drawer : false,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
}

function themeControls() {
  return {
    selects: screen.queryAllByLabelText("Tema"),
    groups: screen.queryAllByRole("group", { name: "Tema da interface" }),
  };
}

test("desktop: sem barra horizontal, só o menu lateral, um único seletor de tema e o registro visível", () => {
  stubApi();
  stubViewport(false);
  render(<App />);
  expect(document.querySelector(".app-header")).toBeNull();
  expect(screen.queryByRole("button", { name: "Abrir menu de navegação" })).toBeNull();
  expect(screen.getAllByRole("navigation", { name: "Navegação principal" })).toHaveLength(1);
  const { selects, groups } = themeControls();
  expect(selects).toHaveLength(1);
  expect(groups).toHaveLength(0);
  expect(document.querySelectorAll(".registry-chip")).toHaveLength(1);
});

test("telas pequenas: barra horizontal com botão de menu, gaveta acessível e um único seletor de tema", async () => {
  stubApi();
  stubViewport(true);
  render(<App />);
  expect(document.querySelector(".app-header")).not.toBeNull();
  expect(document.querySelector(".desktop-status")).toBeNull();
  expect(document.querySelectorAll(".registry-chip")).toHaveLength(1);
  const sidebar = document.getElementById("app-sidebar")!;
  expect(sidebar.hasAttribute("inert")).toBe(true); // fora da tela: fora do teclado e do leitor
  const button = screen.getByRole("button", { name: "Abrir menu de navegação" });
  expect(button.getAttribute("aria-controls")).toBe("app-sidebar");
  fireEvent.click(button);
  expect(sidebar.getAttribute("data-open")).toBe("true");
  expect(sidebar.hasAttribute("inert")).toBe(false);
  await waitFor(() => expect(document.activeElement?.classList.contains("nav-link")).toBe(true));
  expect(screen.getByRole("button", { name: "Fechar menu de navegação", expanded: true })).toBeTruthy();
  fireEvent.keyDown(window, { key: "Escape" });
  expect(sidebar.getAttribute("data-open")).toBe("false");
  const { selects, groups } = themeControls();
  expect(selects).toHaveLength(1);
  expect(groups).toHaveLength(0);
});

test.each(["#seguranca-lab", "#laboratorio"])("a rota antiga %s do laboratório não abre nenhuma tela de laboratório", (hash) => {
  stubApi();
  window.location.hash = hash;
  render(<App />);
  expect(screen.queryByRole("heading", { level: 1, name: "Laboratório" })).toBeNull();
  expect(document.getElementById("seguranca-lab")).toBeNull();
  expect(document.body.textContent ?? "").not.toMatch(/Laboratório|Juice Shop|LAB-00/);
  expect(screen.getByRole("heading", { level: 1 })).toBeTruthy(); // cai na tela inicial
});

test("nenhuma tela chama a API de achados do laboratório", () => {
  const fetchMock = vi.fn<typeof fetch>(async () => jsonResponse({}));
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);
  const urls = fetchMock.mock.calls.map(([input]) => String(input));
  expect(urls.some((url) => url.includes("security-assurance"))).toBe(false);
});

