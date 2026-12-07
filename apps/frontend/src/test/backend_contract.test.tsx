// Contrato real do backend: respostas de POST /api/v1/transactions/analyses geradas pela aplicação
// principal (create_app) com o simulador isolado em Docker (Anvil local, dados sintéticos), para os
// nove cenários, análise estática, simulador indisponível, rede pública e entrada recusada.
// Regerar quando o contrato mudar; o simulation-evidence-v1 não muda neste teste.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import raw from "./contract/backend-analyses.json?raw";
import { type AnalysisResponse, type AnalysisResult, isAnalysisResponse } from "../features/transaction-intelligence/api";
import { LIMITATION_TEXT, ORIGIN_LABEL, RULE_TEXT, SIMULATION_REASON_TEXT } from "../features/transaction-intelligence/content";
import { transactionGuide } from "../features/transaction-intelligence/lina";
import { TransactionAnalysis } from "../features/transaction-intelligence/TransactionAnalysis";
import { jsonResponse, transactionsFetch } from "./fixtures";

const RESPONSES = JSON.parse(raw) as Record<string, AnalysisResponse>;
const ANALYZED = Object.entries(RESPONSES).filter((entry): entry is [string, AnalysisResult] => entry[1].result === "ANALYZED");

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

async function renderResult(result: AnalysisResponse) {
  vi.stubGlobal("fetch", vi.fn<typeof fetch>(transactionsFetch(() => Promise.resolve(jsonResponse(result)))));
  render(<TransactionAnalysis />);
  fireEvent.change(screen.getByLabelText("Destino (to, EIP-55)"), { target: { value: "0x5FbDB2315678afecb367f032d93F642f64180aa3" } });
  fireEvent.click(screen.getByRole("button", { name: "Analisar transação" }));
  await waitFor(() => screen.getByRole("heading", { name: "Resultado da análise" }));
}

function outcome(result: AnalysisResult, ruleId: string): string | undefined {
  return result.findings.find((f) => f.rule_id === ruleId)?.outcome;
}

test("todas as respostas reais passam na conferência de contrato do cliente", () => {
  expect(Object.keys(RESPONSES)).toHaveLength(13);
  for (const [name, response] of Object.entries(RESPONSES)) {
    expect(isAnalysisResponse(response), name).toBe(true);
  }
});

test("todo código vindo do backend tem texto revisado na interface", () => {
  for (const [name, result] of ANALYZED) {
    for (const code of result.limitations) expect(LIMITATION_TEXT[code], `${name}: ${code}`).toBeDefined();
    for (const f of result.findings) {
      expect(RULE_TEXT[f.reason_code], `${name}: ${f.reason_code}`).toBeDefined();
      for (const e of f.evidence) expect(ORIGIN_LABEL[e.origin ?? ""], `${name}: ${e.origin}`).toBeDefined();
    }
    if (result.simulation_reason) expect(SIMULATION_REASON_TEXT[result.simulation_reason]).toBeDefined();
  }
});

test.each(ANALYZED.filter(([name]) => name.startsWith("SIMULATED_")).map(([name]) => name))(
  "%s aparece como simulação local, nunca como execução real", async (name) => {
    const result = RESPONSES[name] as AnalysisResult;
    expect(result.simulation_evidence?.real_execution).toBe(false);
    await renderResult(result);
    const card = screen.getByRole("article", { name: "Análise da transação" });
    const section = within(card).getByRole("region", { name: "Resultado simulado" });
    expect(section.textContent).toContain("Resultado simulado (não é execução real)");
    expect(card.textContent).toContain("Análise estática com simulação local");
    expect(card.textContent).toContain(LIMITATION_TEXT.SIMULATED_LOCAL_STATE_ONLY!);
    // Papéis traduzidos: nenhum identificador interno aparece cru na lista de mudanças.
    expect(section.textContent).not.toMatch(/\b(sender|recipient|spender|owner|other_account)\b/);
    expect(card.textContent).not.toMatch(/foi executada na rede|transação real foi/i);
  });

test("autorização ilimitada: permissão destacada e valor da simulação legível", async () => {
  const result = RESPONSES.SIMULATED_APPROVE_UNLIMITED as AnalysisResult;
  expect(outcome(result, "R-TX-001")).toBe("TRIGGERED");
  await renderResult(result);
  const card = screen.getByRole("article", { name: "Análise da transação" });
  expect(card.textContent).toMatch(/Permissão ilimitada/);
  const section = within(card).getByRole("region", { name: "Resultado simulado" });
  expect(section.textContent).toContain("ilimitada");
  expect(section.textContent).not.toContain("115.792.089.237.316.195.423.570.985.008.687.907.853.269.984.665.640.564.039.457.584.007.913.129.639.935");
});

test("divergência medida: R-TX-018 e R-TX-019 acionadas, Lina em alerta", async () => {
  const result = RESPONSES.SIMULATED_DIVERGENT_APPROVE as AnalysisResult;
  expect([outcome(result, "R-TX-018"), outcome(result, "R-TX-019")]).toEqual(["TRIGGERED", "TRIGGERED"]);
  await renderResult(result);
  const card = screen.getByRole("article", { name: "Análise da transação" });
  expect(card.textContent).toContain("UNEXPECTED_STATE_CHANGE");
  expect(card.textContent).toContain("STATE_EVENT_MISMATCH");
  expect(card.textContent).toContain("Classificação de risco: PERIGO");
  expect(transactionGuide({ kind: "done", response: result }).pose).toBe("alerta");
});

test("revert simulado e transferência nativa", async () => {
  const reverted = RESPONSES.SIMULATED_TRANSFER_FROM_REJECTED as AnalysisResult;
  expect(outcome(reverted, "R-TX-017")).toBe("TRIGGERED");
  await renderResult(reverted);
  expect(screen.getByRole("region", { name: "Resultado simulado" }).textContent).toContain("Revertida (simulação)");
  document.body.innerHTML = "";
  vi.unstubAllGlobals();
  const native = RESPONSES.SIMULATED_NATIVE_TRANSFER as AnalysisResult;
  await renderResult(native);
  const section = screen.getByRole("region", { name: "Resultado simulado" });
  expect(section.textContent).toContain("Conta sem código");
  expect(section.textContent).toContain("Saldo nativo (wei) do remetente");
});

test.each(["UNAVAILABLE_APPROVE_UNLIMITED", "PUBLIC_NETWORK_SIMULATE"])(
  "%s: simulação não concluída, motivo visível e análise estática completa", async (name) => {
    const result = RESPONSES[name] as AnalysisResult;
    await renderResult(result);
    const card = screen.getByRole("article", { name: "Análise da transação" });
    const section = within(card).getByRole("region", { name: "Simulação indisponível" });
    expect(section.textContent).toContain(SIMULATION_REASON_TEXT[result.simulation_reason!]!);
    expect(card.textContent).toContain("Análise estática: lê os dados, não executa a transação");
    expect(card.textContent).toMatch(/Permissão ilimitada/);
    expect(within(card).queryByRole("region", { name: "Resultado simulado" })).toBeNull();
  });

test("análise estática sem pedido de simulação não mostra seção de simulação", async () => {
  await renderResult(RESPONSES.STATIC_APPROVE_UNLIMITED!);
  const card = screen.getByRole("article", { name: "Análise da transação" });
  expect(within(card).queryByRole("region", { name: "Resultado simulado" })).toBeNull();
  expect(within(card).queryByRole("region", { name: "Simulação indisponível" })).toBeNull();
});

test("entrada recusada pelo backend mostra a recusa sem resultado", async () => {
  await renderResult(RESPONSES.REJECTED_CHAIN!);
  expect(screen.getByRole("article", { name: "Entrada recusada" }).textContent).toContain("Nada foi analisado");
});
