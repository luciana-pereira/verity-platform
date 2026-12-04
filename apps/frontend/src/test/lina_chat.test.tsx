import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { sendChatMessage } from "../features/lina-chat/api";
import { LinaChat } from "../features/lina-chat/LinaChat";
import { jsonResponse } from "./fixtures";

// Formato real de POST /api/v1/lina-chat/messages.
const phishingReply = {
  topic: "PHISHING",
  text: "Phishing é quando alguém tenta fazer você entregar dados se passando por outra pessoa.",
  sources: ["https://cartilha.cert.br/"],
};

function mockFetch(response: Response | Error) {
  const fn = vi.fn<typeof fetch>();
  if (response instanceof Error) fn.mockRejectedValue(response);
  else fn.mockResolvedValue(response);
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

test("sendChatMessage envia a mensagem para a rota pública do chat", async () => {
  const fetchMock = mockFetch(jsonResponse(phishingReply));
  await sendChatMessage("Recebi um phishing");
  const [url, init] = fetchMock.mock.calls[0]!;
  expect(url).toBe("/api/v1/lina-chat/messages");
  expect(JSON.parse(String(init?.body))).toEqual({ message: "Recebi um phishing" });
  expect(init?.credentials).toBe("same-origin");
});

test("mostra a saudação inicial antes de qualquer envio", () => {
  render(<LinaChat />);
  expect(screen.getByText(/Oi, eu sou a Lina/)).toBeTruthy();
});

test("envio e recebimento: a mensagem do usuário e a resposta da Lina aparecem no histórico", async () => {
  mockFetch(jsonResponse(phishingReply));
  render(<LinaChat />);
  fireEvent.change(screen.getByLabelText("Sua mensagem para a Lina"), { target: { value: "Recebi um phishing" } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar" }));
  expect(await screen.findByText("Recebi um phishing")).toBeTruthy();
  expect(await screen.findByText(phishingReply.text)).toBeTruthy();
  const firstSource = phishingReply.sources[0];
  if (!firstSource) throw new Error("fixture sem fonte");
  expect(screen.getByRole("link", { name: firstSource })).toBeTruthy();
});

test("indicador de carregamento aparece enquanto espera a resposta", async () => {
  let resolve!: (value: Response) => void;
  const pending = new Promise<Response>((r) => { resolve = r; });
  vi.stubGlobal("fetch", vi.fn().mockReturnValue(pending));
  render(<LinaChat />);
  fireEvent.change(screen.getByLabelText("Sua mensagem para a Lina"), { target: { value: "oi" } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar" }));
  expect(await screen.findByText("Lina está respondendo…")).toBeTruthy();
  resolve(jsonResponse({ topic: "GREETING", text: "Oi!", sources: [] }));
  await waitFor(() => expect(screen.queryByText("Lina está respondendo…")).toBeNull());
});

test("falha de rede mostra mensagem de erro, sem inventar resposta da Lina", async () => {
  mockFetch(new TypeError("offline"));
  render(<LinaChat />);
  fireEvent.change(screen.getByLabelText("Sua mensagem para a Lina"), { target: { value: "oi" } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar" }));
  expect(await screen.findByText(/Não consegui responder agora/)).toBeTruthy();
});

test("limite de mensagens (429) tem mensagem própria, distinta de falha", async () => {
  mockFetch(new Response("{}", { status: 429, headers: { "Retry-After": "20" } }));
  render(<LinaChat />);
  fireEvent.change(screen.getByLabelText("Sua mensagem para a Lina"), { target: { value: "oi" } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar" }));
  expect(await screen.findByText(/Muitas mensagens em pouco tempo/)).toBeTruthy();
});

test("histórico da sessão: duas mensagens seguidas ficam as duas visíveis", async () => {
  // Um Response só pode ter o corpo lido uma vez; cada chamada precisa da própria instância.
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(jsonResponse(phishingReply))));
  render(<LinaChat />);
  const input = screen.getByLabelText("Sua mensagem para a Lina");
  const button = screen.getByRole("button", { name: "Enviar" });
  fireEvent.change(input, { target: { value: "primeira pergunta" } });
  fireEvent.click(button);
  await screen.findByText("primeira pergunta");
  fireEvent.change(input, { target: { value: "segunda pergunta" } });
  fireEvent.click(button);
  await screen.findByText("segunda pergunta");
  expect(screen.getByText("primeira pergunta")).toBeTruthy();
  expect(screen.getAllByText(phishingReply.text).length).toBe(2);
});

test("o campo é limpo depois do envio, e não é possível enviar mensagem vazia", async () => {
  mockFetch(jsonResponse(phishingReply));
  render(<LinaChat />);
  const input = screen.getByLabelText("Sua mensagem para a Lina") as HTMLInputElement;
  const button = screen.getByRole("button", { name: "Enviar" }) as HTMLButtonElement;
  expect(button.disabled).toBe(true);
  fireEvent.change(input, { target: { value: "oi" } });
  expect(button.disabled).toBe(false);
  fireEvent.click(button);
  await waitFor(() => expect(input.value).toBe(""));
});

// ---------------------------------------------------------------- Lina conversacional (ADR-0027)

const CONVERSATION = "c".repeat(32);
const aiReply = {
  topic: "OUT_OF_SCOPE", text: "A VERITY confere canais num registro assinado.", sources: [],
  mode: "AI", generated_by_ai: true, ai_status: "OK",
  label: "Resposta gerada por IA (Gemini). Pode conter erros e não é verificação.",
  conversation_id: CONVERSATION, conversation_reset: false, redacted: [], clarifying_question: false,
};

function ask(text: string) {
  fireEvent.change(screen.getByLabelText("Sua mensagem para a Lina"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar" }));
}

test("resposta da IA aparece marcada e a conversa segue com o mesmo identificador", async () => {
  const fetchMock = vi.fn(() => Promise.resolve(jsonResponse(aiReply)));
  vi.stubGlobal("fetch", fetchMock);
  render(<LinaChat />);
  ask("O que a VERITY faz?");
  expect(await screen.findByText(aiReply.text)).toBeTruthy();
  expect(screen.getByText(/Resposta gerada por IA/)).toBeTruthy();
  ask("e quanto tempo vale?");
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  const calls = fetchMock.mock.calls as unknown as [string, RequestInit][];
  expect(JSON.parse(String(calls[0]![1].body))).toEqual({ message: "O que a VERITY faz?" });
  expect(JSON.parse(String(calls[1]![1].body))).toEqual({ message: "e quanto tempo vale?", conversation_id: CONVERSATION });
});

test("IA indisponível: aviso explícito e resposta do catálogo sem rótulo de IA", async () => {
  mockFetch(jsonResponse({ ...phishingReply, mode: "CATALOG", generated_by_ai: false, ai_status: "PROVIDER_UNAVAILABLE",
    label: null, conversation_id: CONVERSATION, redacted: [] }));
  render(<LinaChat />);
  ask("Recebi um phishing");
  expect(await screen.findByText(/temporariamente indisponível/)).toBeTruthy();
  expect(screen.getByText(phishingReply.text)).toBeTruthy();
  expect(screen.queryByText(/Resposta gerada por IA/)).toBeNull();
});

test("avisa quais dados pessoais foram removidos, sem repetir os valores", async () => {
  mockFetch(jsonResponse({ ...aiReply, redacted: ["CPF", "EMAIL"] }));
  render(<LinaChat />);
  ask("meu cpf é 123.456.789-09");
  expect(await screen.findByText(/Removi da sua mensagem antes de processar: CPF, e-mail/)).toBeTruthy();
});

test("sugestões iniciais enviam a pergunta, mas não limitam a conversa", async () => {
  const fetchMock = mockFetch(jsonResponse(aiReply));
  render(<LinaChat />);
  fireEvent.click(screen.getByRole("button", { name: "O que significa NOT_RECOGNIZED?" }));
  expect(await screen.findByText(aiReply.text)).toBeTruthy();
  expect(JSON.parse(String(fetchMock.mock.calls[0]![1]?.body))).toEqual({ message: "O que significa NOT_RECOGNIZED?" });
  expect(screen.queryByRole("button", { name: "O que significa NOT_RECOGNIZED?" })).toBeNull();
});

test("resposta incoerente (IA sem marcação) é recusada e vira erro, nunca fala da Lina", async () => {
  mockFetch(jsonResponse({ ...aiReply, generated_by_ai: false }));
  render(<LinaChat />);
  ask("oi");
  expect(await screen.findByText(/Não consegui responder agora/)).toBeTruthy();
  expect(screen.queryByText(aiReply.text)).toBeNull();
});

// ---------------------------------------------------------------- análise como contexto (Fase 4)

const CONTEXT_ID = "k".repeat(32);

test("análise com contexto aparece na Lina e a pergunta leva só o identificador", async () => {
  const { publishAnalysisContext, clearAnalysisContext } = await import("../features/lina-chat/analysisContext");
  const fetchMock = vi.fn(() => Promise.resolve(jsonResponse({ ...aiReply, context_status: "ATTACHED", context_kind: "TRANSACTION_ANALYSIS" })));
  vi.stubGlobal("fetch", fetchMock);
  render(<LinaChat />);
  act(() => publishAnalysisContext({ analysis_context_id: CONTEXT_ID }, "TRANSACTION_ANALYSIS"));
  expect(screen.getByText(/Perguntar sobre a análise atual: Análise de transação/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Por que essa transação apresenta risco?" }));
  expect(await screen.findByText(/Explicação gerada por IA sobre a análise exibida/)).toBeTruthy();
  const calls = fetchMock.mock.calls as unknown as [string, RequestInit][];
  expect(JSON.parse(String(calls[0]![1].body))).toEqual({ message: "Por que essa transação apresenta risco?", analysis_context_id: CONTEXT_ID });
  act(() => clearAnalysisContext());
});

test("desmarcar a análise envia a pergunta sem contexto", async () => {
  const { publishAnalysisContext, clearAnalysisContext } = await import("../features/lina-chat/analysisContext");
  const fetchMock = mockFetch(jsonResponse(aiReply));
  render(<LinaChat />);
  act(() => publishAnalysisContext({ analysis_context_id: CONTEXT_ID }, "VERIFICATION", "estado NOT_RECOGNIZED"));
  expect(screen.getByText(/Verificação de canal \(estado NOT_RECOGNIZED\)/)).toBeTruthy();
  fireEvent.click(screen.getByRole("checkbox"));
  ask("pergunta geral");
  await screen.findByText(aiReply.text);
  expect(JSON.parse(String(fetchMock.mock.calls[0]![1]?.body))).toEqual({ message: "pergunta geral" });
  act(() => clearAnalysisContext());
});

test("contexto expirado ou de outra conversa é informado, sem inventar a análise", async () => {
  const { publishAnalysisContext, clearAnalysisContext } = await import("../features/lina-chat/analysisContext");
  mockFetch(jsonResponse({ ...aiReply, context_status: "UNAVAILABLE", context_kind: null }));
  render(<LinaChat />);
  act(() => publishAnalysisContext({ analysis_context_id: CONTEXT_ID }, "TRANSACTION_LOOKUP"));
  ask("O que significa esse evento identificado?");
  expect(await screen.findByText(/Não tenho o contexto dessa análise/)).toBeTruthy();
  expect(screen.queryByText(/Explicação gerada por IA sobre a análise exibida/)).toBeNull();
  act(() => clearAnalysisContext());
});

test("sem identificador válido, nenhuma análise vira contexto", async () => {
  const { publishAnalysisContext } = await import("../features/lina-chat/analysisContext");
  render(<LinaChat />);
  act(() => publishAnalysisContext({ analysis_context_id: "<script>" }, "VERIFICATION"));
  act(() => publishAnalysisContext({ state: "RECOGNIZED" }, "VERIFICATION"));
  expect(screen.queryByText(/Perguntar sobre a análise atual/)).toBeNull();
});

test("verificação real do cliente publica o contexto recebido do servidor", async () => {
  const { useAnalysisContext, clearAnalysisContext } = await import("../features/lina-chat/analysisContext");
  const { verifyIdentifier } = await import("../api");
  mockFetch(jsonResponse({ state: "NOT_RECOGNIZED", reason_codes: ["NO_MATCH"], registry_version: null,
    checked_at: "x", next_safe_action: "Confirme.", reference_code: null, analysis_context_id: CONTEXT_ID }));
  function Probe() {
    const context = useAnalysisContext();
    return <p>{context ? `${context.kind}:${context.id}` : "sem contexto"}</p>;
  }
  render(<Probe />);
  await act(async () => { await verifyIdentifier("DOMAIN", "a.example"); });
  expect(screen.getByText(`VERIFICATION:${CONTEXT_ID}`)).toBeTruthy();
  act(() => clearAnalysisContext());
});
