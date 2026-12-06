import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { type AnalysisResult, type CounterpartyView, isAnalysisResponse } from "../features/transaction-intelligence/api";
import { RECOGNITION_TEXT, SAMPLE } from "../features/transaction-intelligence/content";
import { transactionGuide } from "../features/transaction-intelligence/lina";
import { TransactionAnalysis } from "../features/transaction-intelligence/TransactionAnalysis";
import { jsonResponse, transactionsFetch } from "./fixtures";

// Formato de POST /api/v1/transactions/analyses com o RuleSet 1.1.0 (design §7).
function analysis(counterparty: CounterpartyView | null, reason?: { code: string; level: "CAUTION" | "HIGH" | "UNDETERMINED" }): AnalysisResult {
  return {
    result: "ANALYZED", mode: "STATIC", abi_catalog_version: "1.0.0", ruleset_version: "1.1.0",
    transaction: { chain_id: 1, from: SAMPLE.sender, to: SAMPLE.token, value: "0", calldata_bytes: 68 },
    call: {
      decoding_status: "DECODED", function_id: "F-01", signature: "transfer(address,uint256)", selector: "0xa9059cbb",
      semantic_type: "TOKEN_TRANSFER", semantics_confirmed: false, profile_required: false,
      params: [{ name: "to", type: "address", value: SAMPLE.spender }, { name: "amount", type: "uint256", value: "1" }],
    },
    findings: [
      { rule_id: "R-TX-008", rule_version: "1.0.0", outcome: "TRIGGERED", level: "INFO", reason_code: "TOKEN_MOVEMENT", evidence: [] },
      ...(reason ? [{ rule_id: "R-TX-005", rule_version: "1.1.0", outcome: "TRIGGERED" as const, level: reason.level, reason_code: reason.code, evidence: [] }] : []),
    ],
    summary: { highest_level: reason?.level === "HIGH" ? "HIGH" : "INFO", undetermined: true, not_evaluated: [] },
    simulation: "NOT_REQUESTED",
    limitations: ["STATIC_ONLY"],
    counterparties: counterparty === null ? null : [counterparty],
    checked_at: "2026-12-06T12:00:00Z",
  };
}

function counterparty(recognition: CounterpartyView["recognition"], label: string | null = null): CounterpartyView {
  return { role: "to", address: SAMPLE.spender, recognition, label, registry_version: { trust_epoch: 1, sequence: 3 } };
}

afterEach(() => vi.unstubAllGlobals());

async function renderResult(result: unknown) {
  vi.stubGlobal("fetch", vi.fn<typeof fetch>(transactionsFetch(() => Promise.resolve(jsonResponse(result)))));
  render(<TransactionAnalysis />);
  fireEvent.change(screen.getByLabelText("Destino (to, EIP-55)"), { target: { value: SAMPLE.token } });
  fireEvent.click(screen.getByRole("button", { name: "Analisar transação" }));
  await waitFor(() => screen.getByRole("article", { name: "Análise da transação" }));
  return screen.getByRole("article", { name: "Análise da transação" });
}

test("carteira reconhecida mostra o rótulo assinado e a versão do registro", async () => {
  const card = await renderResult(analysis(counterparty("KNOWN", "Tesouraria sintética")));
  const section = within(card).getByRole("region", { name: "Contrapartes no registro assinado" });
  expect(within(section).getByText(/Destinatário: Reconhecida/)).toBeTruthy();
  expect(section.textContent).toContain("“Tesouraria sintética”");
  expect(section.textContent).toContain("registro 1.3");
  expect(section.textContent).toContain(RECOGNITION_TEXT.KNOWN!);
});

test.each([
  ["UNKNOWN", "Não consta do registro"],
  ["REVOKED", "Reconhecimento revogado"],
  ["UNAVAILABLE", "Consulta indisponível"],
] as const)("estado %s aparece por extenso, sem rótulo e sem acusação", async (state, text) => {
  const card = await renderResult(analysis(counterparty(state)));
  const section = within(card).getByRole("region", { name: "Contrapartes no registro assinado" });
  expect(section.textContent).toContain(text);
  expect(section.textContent).toContain(RECOGNITION_TEXT[state]!);
  expect(section.textContent).not.toMatch(/fraude|golpe|scam|fraud/i);
});

test("rótulo fora de KNOWN torna a resposta inválida", () => {
  expect(isAnalysisResponse(analysis(counterparty("UNKNOWN", "Nome inventado")))).toBe(false);
  expect(isAnalysisResponse(analysis({ ...counterparty("KNOWN"), recognition: "SAFE" as never }))).toBe(false);
  expect(isAnalysisResponse(analysis(counterparty("KNOWN", "Rótulo")))).toBe(true);
});

test("sem consulta de reconhecimento a seção não aparece", async () => {
  const card = await renderResult(analysis(null));
  expect(within(card).queryByRole("region", { name: "Contrapartes no registro assinado" })).toBeNull();
});

test("a Lina orienta confirmação por canal oficial quando o reconhecimento foi revogado", () => {
  const revoked = transactionGuide({ kind: "done", response: analysis(counterparty("REVOKED"), { code: "COUNTERPARTY_REVOKED", level: "HIGH" }) });
  expect(revoked.speech).toMatch(/revogou o reconhecimento/);
  const unknown = transactionGuide({ kind: "done", response: analysis(counterparty("UNKNOWN"), { code: "COUNTERPARTY_UNKNOWN", level: "CAUTION" }) });
  expect(unknown.speech).not.toMatch(/fraude|golpe/i);
});
