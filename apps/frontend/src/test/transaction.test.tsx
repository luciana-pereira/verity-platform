import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import {
  type AnalysisResult,
  type Finding,
  type Level,
  type Outcome,
  analyzeTransaction,
  isAnalysisResponse,
} from "../features/transaction-intelligence/api";
import { EXAMPLES, SAMPLE, explainCall, formatNative, groupDigits } from "../features/transaction-intelligence/content";
import { transactionGuide } from "../features/transaction-intelligence/lina";
import { TransactionAnalysis } from "../features/transaction-intelligence/TransactionAnalysis";
import { jsonResponse, transactionsFetch } from "./fixtures";

const MAX = "115792089237316195423570985008687907853269984665640564039457584007913129639935";

function finding(rule_id: string, reason_code: string, level: Level, outcome: Outcome): Finding {
  return { rule_id, rule_version: "1.0.0", outcome, level, reason_code,
    evidence: outcome === "NOT_EVALUATED" ? [] : [{ source: "STATIC_DECODE", fields: {} }] };
}

// Formato real da resposta de POST /api/v1/transactions/analyses (amostra reduzida das regras).
const unlimitedApprove: AnalysisResult = {
  result: "ANALYZED",
  mode: "STATIC",
  abi_catalog_version: "1.0.0",
  ruleset_version: "1.0.0",
  transaction: { chain_id: 31337, from: SAMPLE.sender, to: SAMPLE.token, value: "0", calldata_bytes: 68 },
  call: {
    decoding_status: "DECODED", function_id: "F-03", signature: "approve(address,uint256)", selector: "0x095ea7b3",
    semantic_type: "ALLOWANCE_SET", semantics_confirmed: false, profile_required: true,
    params: [{ name: "spender", type: "address", value: SAMPLE.spender }, { name: "amount", type: "uint256", value: MAX }],
  },
  findings: [
    finding("R-TX-001", "UNLIMITED_ALLOWANCE", "HIGH", "TRIGGERED"),
    finding("R-TX-002", "ALLOWANCE_EXCEEDS_BALANCE", "CAUTION", "NOT_EVALUATED"),
    finding("R-TX-008", "TOKEN_MOVEMENT", "INFO", "NOT_TRIGGERED"),
    finding("R-TX-013", "CONTRACT_PROFILE_UNKNOWN", "UNDETERMINED", "TRIGGERED"),
  ],
  summary: { highest_level: "HIGH", undetermined: true, not_evaluated: ["R-TX-002"] },
  simulation: "NOT_REQUESTED",
  limitations: ["STATIC_ONLY", "NO_CONTRACT_PROFILES"],
  checked_at: "2026-12-01T12:00:00Z",
};

function mockFetch(response: Response | Error) {
  const fn = vi.fn<typeof fetch>(transactionsFetch(() =>
    response instanceof Error ? Promise.reject(response) : Promise.resolve(response)));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

test("analyzeTransaction envia o pedido para a rota de análise, na mesma origem", async () => {
  const fetchMock = mockFetch(jsonResponse(unlimitedApprove));
  const request = { chain_id: 31337, from: SAMPLE.sender, to: SAMPLE.token, value: "0", data: "0x", simulate: false };
  await analyzeTransaction(request);
  const [url, init] = fetchMock.mock.calls[0]!;
  expect(url).toBe("/api/v1/transactions/analyses");
  expect(JSON.parse(String(init?.body))).toEqual(request);
  expect(init?.credentials).toBe("same-origin");
});

test("resposta fora do contrato nunca é tratada como análise", () => {
  expect(isAnalysisResponse(unlimitedApprove)).toBe(true);
  expect(isAnalysisResponse({ ...unlimitedApprove, findings: [] })).toBe(false);
  expect(isAnalysisResponse({ ...unlimitedApprove, summary: { ...unlimitedApprove.summary, highest_level: "SAFE" } })).toBe(false);
  expect(isAnalysisResponse({ ...unlimitedApprove, mode: "LIVE" })).toBe(false);
  expect(isAnalysisResponse({ result: "REJECTED", reason_codes: ["CHAIN_NOT_ALLOWED"], field: "chain_id" })).toBe(true);
  expect(isAnalysisResponse(null)).toBe(false);
});

test("aprovação ilimitada aparece como permissão, sem transferência, e com semântica não confirmada", async () => {
  mockFetch(jsonResponse(unlimitedApprove));
  render(<TransactionAnalysis />);
  fireEvent.click(screen.getByRole("button", { name: /Aprovação ilimitada/ }));
  fireEvent.click(screen.getByRole("button", { name: "Analisar transação" }));
  const card = await screen.findByRole("article", { name: "Análise da transação" });
  expect(within(card).getAllByText("Atenção alta").length).toBeGreaterThan(0);
  expect(card.textContent).toContain("Nada é transferido agora");
  expect(card.textContent).toContain("não confirmado");
  expect(card.textContent).toContain("Não avaliadas (1)");
  expect(card.textContent).not.toMatch(/\bSAFE\b/);
  expect(screen.getByText(/permissão ampla/)).toBeTruthy(); // fala da Lina
});

test("falha de rede ou status de erro mostram que não foi possível analisar", async () => {
  for (const response of [new TypeError("offline"), new Response("x", { status: 500 }), jsonResponse({ result: "ANALYZED" })]) {
    mockFetch(response);
    const { unmount } = render(<TransactionAnalysis />);
    fireEvent.click(screen.getByRole("button", { name: /Transferência de token/ }));
    fireEvent.click(screen.getByRole("button", { name: "Analisar transação" }));
    await screen.findByRole("article", { name: "Análise indisponível" });
    unmount();
  }
});

test("entrada recusada informa o campo e que nada foi analisado", async () => {
  mockFetch(jsonResponse({ result: "REJECTED", reason_codes: ["ADDRESS_CHECKSUM_INVALID"], field: "to", checked_at: "x" }));
  render(<TransactionAnalysis />);
  fireEvent.change(screen.getByLabelText(/Destino/), { target: { value: SAMPLE.token.toLowerCase() } });
  fireEvent.click(screen.getByRole("button", { name: "Analisar transação" }));
  const card = await screen.findByRole("article", { name: "Entrada recusada" });
  expect(card.textContent).toContain("Destino");
  expect(card.textContent).toContain("EIP-55");
  expect(card.textContent).toContain("Nada foi analisado");
});

test("limite de análises (429) tem mensagem própria", async () => {
  mockFetch(new Response("{}", { status: 429, headers: { "Retry-After": "30" } }));
  render(<TransactionAnalysis />);
  fireEvent.click(screen.getByRole("button", { name: /Transferência de token/ }));
  fireEvent.click(screen.getByRole("button", { name: "Analisar transação" }));
  await waitFor(() => expect(screen.getByRole("article", { name: "Limite de análises" })).toBeTruthy());
});

test("valores grandes são exibidos sem perda de precisão", () => {
  expect(groupDigits(MAX).replace(/\D/g, "")).toBe(MAX);
  expect(formatNative("1000000000000000001")).toBe("1,000000000000000001 ETH (rede local de teste)");
  expect(formatNative("0")).toBe("0 ETH (rede local de teste)");
});

test("os exemplos são sintéticos, da rede local e com calldata do tamanho exato", () => {
  const lengths: Record<string, number> = { "approve-max": 68, transfer: 68, operator: 68, native: 0, unknown: 68 };
  for (const example of EXAMPLES) {
    expect((example.data.length - 2) / 2).toBe(lengths[example.id]);
    expect(Object.values(SAMPLE)).toContain(example.to);
  }
});

test("explicação de envio nativo sem perfil nunca diz transferência simples", () => {
  const native: AnalysisResult = { ...unlimitedApprove, transaction: { ...unlimitedApprove.transaction, value: "10" },
    call: { ...unlimitedApprove.call, decoding_status: "NATIVE_VALUE", semantic_type: null, params: [] } };
  const text = explainCall(native);
  expect(text).toContain("não dá para saber se o destino é uma conta ou um contrato");
});

test("não há opção de pedir simulação à API principal; o pedido é sempre só de análise estática", async () => {
  const fetchMock = mockFetch(jsonResponse(unlimitedApprove));
  render(<TransactionAnalysis />);
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.queryByText(/Pedir simulação/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /Aprovação ilimitada/ }));
  fireEvent.click(screen.getByRole("button", { name: "Analisar transação" }));
  await screen.findByRole("article", { name: "Análise da transação" });
  const call = fetchMock.mock.calls.find(([url]) => String(url) === "/api/v1/transactions/analyses");
  expect(JSON.parse(String(call?.[1]?.body)).simulate).toBe(false);
});

test("sem simulador configurado, a aba diz isso uma vez e não afirma que não existe simulador", async () => {
  // R-TX-020 acionada (resposta de um pedido antigo com simulate=true): o texto vem uma vez, pela regra.
  const withR020: AnalysisResult = {
    ...unlimitedApprove,
    findings: [...unlimitedApprove.findings, finding("R-TX-020", "SIMULATION_UNAVAILABLE", "UNDETERMINED", "TRIGGERED")],
    simulation: "SIMULATION_UNAVAILABLE",
  };
  mockFetch(jsonResponse(withR020));
  render(<TransactionAnalysis />);
  fireEvent.click(screen.getByRole("button", { name: /Aprovação ilimitada/ }));
  fireEvent.click(screen.getByRole("button", { name: "Analisar transação" }));
  const card = await screen.findByRole("article", { name: "Análise da transação" });
  const page = document.body.textContent ?? "";
  const count = (pattern: RegExp) => (page.match(new RegExp(pattern.source, "g")) ?? []).length;
  expect(count(/não está configurado nesta publicação/)).toBe(1);
  // Na lista de regras acionadas, uma vez; a classificação de risco cita cada regra acionada como justificativa.
  const findings = card.querySelector(".tx-findings")?.textContent ?? "";
  expect(findings.match(/A simulação foi pedida, mas não foi concluída/g)).toHaveLength(1);
  expect(page).not.toMatch(/não há simulador/);
  expect(page).not.toMatch(/Simulação pedida/);
  expect(page).not.toMatch(/Posso executar um cenário/);
  // Regras, limitações e classificação seguem as do backend.
  expect(card.textContent).toContain("Não avaliadas (1)");
  expect(card.textContent).toContain("Classificação de risco: PERIGO");
  expect(card.textContent).toContain("Análise estática: lê os dados enviados, sem executar a transação.");
});

test("a Lina escolhe pose e fala por regras fixas", () => {
  expect(transactionGuide({ kind: "idle" }).pose).toBe("cofrinho");
  expect(transactionGuide({ kind: "unavailable" }).pose).toBe("comparando");
  const done = transactionGuide({ kind: "done", response: unlimitedApprove });
  expect(done.pose).toBe("alerta");
  const rejected = transactionGuide({ kind: "done", response: { result: "REJECTED", reason_codes: ["INPUT_INVALID"], field: "value", checked_at: "x" } });
  expect(rejected.pose).toBe("prancheta");
});
