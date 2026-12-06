import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { type AnalysisResult, type SimulationEvidenceView, analyzeTransaction, isAnalysisResponse } from "../features/transaction-intelligence/api";
import { LIMITATION_TEXT, SAMPLE, SIMULATION_REASON_TEXT } from "../features/transaction-intelligence/content";
import { transactionGuide } from "../features/transaction-intelligence/lina";
import { TransactionAnalysis } from "../features/transaction-intelligence/TransactionAnalysis";
import { jsonResponse, transactionsFetch } from "./fixtures";

const DEMO_TOKEN = "0x5FbDB2315678afecb367f032d93f642f64180aa3";
const EVIDENCE: SimulationEvidenceView = {
  origin: "SIMULATION", executed_on: "ANVIL_LOCAL_SIMULATOR", chain_id: 31337, real_execution: false,
  on_chain_observation: false, state_restored: true, evidence_version: "simulation-evidence-v1",
  local_tx_hash: "0x" + "ab".repeat(32),
  receipt: { status: "SUCCESS", block_number: "9", gas_used: "46000", effective_gas_price: "1000000000", fee_wei: "46000000000000" },
  native_breakdown: { value_wei: "0", fee_wei: "46000000000000" },
  target: { address: DEMO_TOKEN, has_code: true, code_hash: "0x" + "01".repeat(32) },
  state_contract: { address: DEMO_TOKEN, symbol: "VXT", decimals: 18 },
  token_changes: [
    { account: SAMPLE.sender, role: "sender", before: "1000", after: "900", delta: "-100" },
    { account: SAMPLE.spender, role: "spender", before: "0", after: "100", delta: "100" },
  ],
  native_changes: [{ account: SAMPLE.sender, role: "sender", before: "100", after: "54", delta: "-46" }],
  allowance_changes: [{ owner: SAMPLE.sender, spender: SAMPLE.spender, owner_role: "sender", spender_role: "spender", before: "0", after: "100" }],
  events: [{ kind: "APPROVAL", first: SAMPLE.sender, second: SAMPLE.spender, value: "100" }],
};

function analysis(evidence: SimulationEvidenceView | null, reason: string | null = null): AnalysisResult {
  const triggered = evidence ? ["UNEXPECTED_STATE_CHANGE", "STATE_EVENT_MISMATCH"] : ["SIMULATION_UNAVAILABLE"];
  return {
    result: "ANALYZED", mode: evidence ? "SIMULATED" : "STATIC", abi_catalog_version: "1.0.0", ruleset_version: "1.2.0",
    transaction: { chain_id: 31337, from: SAMPLE.sender, to: DEMO_TOKEN, value: "0", calldata_bytes: 68 },
    call: {
      decoding_status: "DECODED", function_id: "F-03", signature: "approve(address,uint256)", selector: "0x095ea7b3",
      semantic_type: "ALLOWANCE_SET", semantics_confirmed: true, profile_required: true,
      params: [{ name: "spender", type: "address", value: SAMPLE.spender }, { name: "amount", type: "uint256", value: "100" }],
    },
    findings: triggered.map((code, i) => ({
      rule_id: `R-TX-0${18 + i}`, rule_version: "1.2.0", outcome: "TRIGGERED" as const, level: evidence ? "HIGH" as const : "UNDETERMINED" as const,
      reason_code: code, evidence: [{ source: "STATE_READ_AFTER", origin: "SIMULATION", fields: {} }],
    })),
    summary: { highest_level: evidence ? "HIGH" : "NONE_TRIGGERED", undetermined: true, not_evaluated: [] },
    simulation: evidence ? "COMPLETED" : "SIMULATION_UNAVAILABLE",
    simulation_reason: reason,
    simulation_evidence: evidence,
    limitations: [evidence ? "SIMULATED_LOCAL_STATE_ONLY" : "STATIC_ONLY"],
    checked_at: "2026-12-07T12:00:00Z",
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

async function renderResult(result: unknown) {
  vi.stubGlobal("fetch", vi.fn<typeof fetch>(transactionsFetch(() => Promise.resolve(jsonResponse(result)))));
  render(<TransactionAnalysis />);
  fireEvent.change(screen.getByLabelText("Destino (to, EIP-55)"), { target: { value: DEMO_TOKEN } });
  fireEvent.click(screen.getByRole("button", { name: "Analisar transação" }));
  await waitFor(() => screen.getByRole("article", { name: "Análise da transação" }));
  return screen.getByRole("article", { name: "Análise da transação" });
}

test("resultado simulado aparece rotulado como simulação local, nunca como execução real", async () => {
  const card = await renderResult(analysis(EVIDENCE));
  const section = screen.getByRole("region", { name: "Resultado simulado" });
  const text = section.textContent ?? "";
  expect(text).toContain("Resultado simulado (não é execução real)");
  expect(text).toContain("Não é uma transação real, não foi enviada a nenhuma rede pública");
  expect(text).toContain("46.000.000.000.000 wei");
  expect(text).toContain("Saldo de token (VXT, unidades mínimas) do remetente: −100");
  expect(text).toContain("Uma simulação concluída não torna a transação segura");
  expect(card.textContent).toContain("origem: simulação local (não é execução real)");
  expect(card.textContent).toContain(LIMITATION_TEXT.SIMULATED_LOCAL_STATE_ONLY!);
  expect(card.textContent).toContain("Análise estática com simulação local");
  expect(card.textContent).not.toMatch(/foi executada na rede|transação segura\./i);
});

test.each(Object.keys(SIMULATION_REASON_TEXT))("simulação indisponível (%s) mostra o motivo e mantém a análise estática", async (reason) => {
  const card = await renderResult(analysis(null, reason));
  const section = screen.getByRole("region", { name: "Simulação indisponível" });
  expect(section.textContent).toContain(SIMULATION_REASON_TEXT[reason]!);
  expect(section.textContent).toContain("A análise abaixo é só estática");
  expect(card.textContent).toContain("Análise estática: lê os dados, não executa a transação");
});

test("o cliente recusa resposta simulada sem evidência ou com evidência fora do contrato", () => {
  expect(isAnalysisResponse(analysis(EVIDENCE))).toBe(true);
  expect(isAnalysisResponse({ ...analysis(null), mode: "SIMULATED" })).toBe(false);
  expect(isAnalysisResponse({ ...analysis(EVIDENCE), simulation_evidence: { ...EVIDENCE, real_execution: true } })).toBe(false);
  expect(isAnalysisResponse({ ...analysis(EVIDENCE), simulation_evidence: { ...EVIDENCE, on_chain_observation: true } })).toBe(false);
  expect(isAnalysisResponse({ ...analysis(EVIDENCE), mode: "STATIC" })).toBe(false);
});

test("o pedido de análise simulada leva só a transação e o pedido de simulação", async () => {
  const fetcher = vi.fn<typeof fetch>(() => Promise.resolve(jsonResponse(analysis(EVIDENCE))));
  vi.stubGlobal("fetch", fetcher);
  await analyzeTransaction({ chain_id: 31337, from: SAMPLE.sender, to: DEMO_TOKEN, value: "0", data: "0x", simulate: true });
  const body = JSON.parse(String(fetcher.mock.calls[0]![1]!.body)) as Record<string, unknown>;
  expect(Object.keys(body).sort()).toEqual(["chain_id", "data", "from", "simulate", "to", "value"]);
});

test("a Lina alerta para divergência medida na simulação sem tratá-la como execução real", () => {
  const guide = transactionGuide({ kind: "done", response: analysis(EVIDENCE) });
  expect(guide.pose).toBe("alerta");
  expect(guide.speech).toMatch(/simulação local/);
  expect(guide.speech).toMatch(/não numa execução real/);
});
