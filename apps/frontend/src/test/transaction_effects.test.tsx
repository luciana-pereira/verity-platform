import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { AnalysisResult } from "../features/transaction-intelligence/api";
import {
  SAMPLE,
  formatAmount,
  localizeDecimal,
  movementText,
  permissionText,
} from "../features/transaction-intelligence/content";
import { TransactionAnalysis } from "../features/transaction-intelligence/TransactionAnalysis";
import { jsonResponse, transactionsFetch } from "./fixtures";

const MAX = "115792089237316195423570985008687907853269984665640564039457584007913129639935";

// Formato real de POST /api/v1/transactions/analyses (campos novos de rede, contrato e efeitos).
const approveWithValue: AnalysisResult = {
  result: "ANALYZED",
  mode: "STATIC",
  abi_catalog_version: "1.0.0",
  ruleset_version: "1.0.0",
  transaction: {
    chain_id: 31337, from: SAMPLE.sender, to: SAMPLE.token, value: "1500000000000000000",
    value_display: "1.5", value_unit: "ETH", calldata_bytes: 68,
  },
  network: { chain_id: 31337, name: "Anvil (rede local de teste)", native_symbol: "ETH", native_decimals: 18, environment: "LOCAL_TEST" },
  contract: { address: SAMPLE.token, profile: null },
  permissions: [{
    kind: "TOKEN_ALLOWANCE", owner: SAMPLE.sender, grantee: SAMPLE.spender, contract: SAMPLE.token,
    amount: { raw: MAX, display: null, unit: null }, unlimited: true, confirmed: false,
  }],
  movements: [{
    kind: "NATIVE", from: SAMPLE.sender, to: SAMPLE.token, contract: null,
    amount: { raw: "1500000000000000000", display: "1.5", unit: "ETH" }, confirmed: true,
  }],
  call: {
    decoding_status: "DECODED", function_id: "F-03", signature: "approve(address,uint256)", selector: "0x095ea7b3",
    semantic_type: "ALLOWANCE_SET", semantics_confirmed: false, profile_required: true,
    params: [{ name: "spender", type: "address", value: SAMPLE.spender }, { name: "amount", type: "uint256", value: MAX }],
  },
  findings: [{ rule_id: "R-TX-001", rule_version: "1.0.0", outcome: "TRIGGERED", level: "HIGH", reason_code: "UNLIMITED_ALLOWANCE", evidence: [{ source: "STATIC_DECODE", fields: {} }] }],
  summary: { highest_level: "HIGH", undetermined: true, not_evaluated: [] },
  simulation: "NOT_REQUESTED",
  limitations: ["STATIC_ONLY", "NO_CONTRACT_PROFILES"],
  checked_at: "2026-12-03T12:00:00Z",
};

afterEach(() => vi.unstubAllGlobals());

async function renderResult(result: unknown) {
  vi.stubGlobal("fetch", vi.fn<typeof fetch>(transactionsFetch(() => Promise.resolve(jsonResponse(result)))));
  render(<TransactionAnalysis />);
  fireEvent.change(screen.getByLabelText("Destino (to, EIP-55)"), { target: { value: SAMPLE.token } });
  fireEvent.click(screen.getByRole("button", { name: "Analisar transação" }));
  await waitFor(() => screen.getByRole("article", { name: "Análise da transação" }));
  return screen.getByRole("article", { name: "Análise da transação" });
}

test("decimais vindos do backend são localizados sem ponto flutuante", () => {
  expect(localizeDecimal("1.5")).toBe("1,5");
  expect(localizeDecimal("1234567.000000000000000001")).toBe("1.234.567,000000000000000001");
  expect(localizeDecimal("0")).toBe("0");
  expect(formatAmount({ raw: "25000000000000000000", display: null, unit: null }))
    .toBe("25.000.000.000.000.000.000 unidades mínimas (decimais do token não confirmados)");
});

test("permissão ilimitada é descrita como permissão, não como transferência", () => {
  const text = permissionText(approveWithValue.permissions![0]!);
  expect(text).toMatch(/^Permissão ilimitada/);
  expect(text).toMatch(/não confirmado/);
  expect(text).not.toMatch(/transfere|seguro|fraude|golpe/i);
});

test("movimentação mostra origem, destino, valor e unidade", () => {
  expect(movementText(approveWithValue.movements![0]!))
    .toBe(`Sai 1,5 ETH (moeda nativa) de ${SAMPLE.sender} para ${SAMPLE.token}.`);
});

test("o cartão mostra operação, rede, contrato, permissões, riscos e limitações", async () => {
  const card = await renderResult(approveWithValue);
  expect(within(card).getByText("Anvil (rede local de teste) (chain ID 31337)")).toBeTruthy();
  expect(within(card).getAllByText(SAMPLE.token).length).toBeGreaterThan(0);
  expect(within(card).getByText("Sem perfil aplicado (sem perfil registrado para esta rede e este endereço: padrão não confirmado).")).toBeTruthy();
  expect(within(card).getByText("1,5 ETH")).toBeTruthy();
  expect(within(card).getByText(/Permissões concedidas \(1\)/)).toBeTruthy();
  expect(card.querySelector(".tx-permission-wide")?.textContent).toMatch(/^Permissão ilimitada/);
  expect(within(card).getByText(/Riscos identificados/)).toBeTruthy();
  expect(within(card).getByText(/Limites desta análise/)).toBeTruthy();
  expect(card.textContent ?? "").not.toMatch(/é segura|fraude|golpe/i);
});

test("dados não interpretados não dizem que nenhuma permissão foi concedida", async () => {
  const unknown: AnalysisResult = {
    ...approveWithValue,
    transaction: { ...approveWithValue.transaction, value: "0", value_display: "0" },
    permissions: [], movements: [],
    call: { decoding_status: "UNKNOWN_FUNCTION", function_id: null, signature: null, selector: "0x39509351",
      semantic_type: null, semantics_confirmed: false, profile_required: false, params: [] },
  };
  const card = await renderResult(unknown);
  expect(within(card).getByText(/nenhuma permissão pode ser descartada/)).toBeTruthy();
  expect(within(card).queryByText("Esta chamada não concede permissões.")).toBeNull();
  expect(within(card).getByText("Não identificada")).toBeTruthy();
});

test("resposta antiga, sem os campos novos, continua sendo exibida", async () => {
  const { network: _n, contract: _c, permissions: _p, movements: _m, ...legacy } = approveWithValue;
  const card = await renderResult({ ...legacy, transaction: { ...legacy.transaction, value_display: undefined, value_unit: undefined } });
  expect(within(card).getByText("chain ID 31337")).toBeTruthy();
});
