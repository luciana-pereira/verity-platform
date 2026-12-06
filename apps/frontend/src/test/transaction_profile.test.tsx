import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { AnalysisResult, ContractProfileView, ProfileStatus } from "../features/transaction-intelligence/api";
import { LIMITATION_TEXT, SAMPLE, explainCall, profileText } from "../features/transaction-intelligence/content";
import { TransactionAnalysis } from "../features/transaction-intelligence/TransactionAnalysis";
import { jsonResponse, transactionsFetch } from "./fixtures";

// Endereço do DemoToken do simulador (rede local 31337).
const DEMO_TOKEN = "0x5FbDB2315678afecb367f032d93f642f64180aa3";
const RAW = "50000000000000000000";
const PROFILE: ContractProfileView = {
  profile_id: "DEMO_TOKEN_31337", profile_version: "1.0.0", chain_id: 31337, standard: "ERC20",
  symbol: "VDT", decimals: 18, origin: "SYNTHETIC_FIXTURE",
  source: "apps/evm-simulator/contracts/DemoToken.sol", reviewed_at: "2026-12-06T00:00:00Z",
  review_valid_until: "2027-06-04T00:00:00Z", legitimacy: "NOT_ASSESSED", code_checked: true,
};

// Formato do backend: o perfil só vem (e as quantidades só são convertidas) com PROFILE_MATCHED.
function analysis(status: ProfileStatus): AnalysisResult {
  const applied = status === "PROFILE_MATCHED";
  const limitations = ["STATIC_ONLY"];
  if (status === "PROFILE_NOT_CHECKED") limitations.push("PROFILE_CODE_NOT_CHECKED");
  if (!applied) limitations.push("NO_CONTRACT_PROFILES");
  return {
    result: "ANALYZED", mode: "STATIC", abi_catalog_version: "1.0.0", ruleset_version: "1.1.0",
    transaction: { chain_id: 31337, from: SAMPLE.sender, to: DEMO_TOKEN, value: "0", calldata_bytes: 68 },
    contract: { address: DEMO_TOKEN, profile_status: status, profile: applied ? PROFILE : null },
    movements: [{ kind: "TOKEN", from: SAMPLE.sender, to: SAMPLE.spender, contract: DEMO_TOKEN,
      amount: { raw: RAW, display: applied ? "50" : null, unit: applied ? "VDT" : null }, confirmed: applied }],
    permissions: [],
    call: {
      decoding_status: "DECODED", function_id: "F-01", signature: "transfer(address,uint256)", selector: "0xa9059cbb",
      semantic_type: "TOKEN_TRANSFER", semantics_confirmed: applied, profile_required: true,
      params: [{ name: "to", type: "address", value: SAMPLE.spender }, { name: "amount", type: "uint256", value: RAW }],
    },
    findings: [{ rule_id: "R-TX-008", rule_version: "1.0.0", outcome: "TRIGGERED", level: "INFO", reason_code: "TOKEN_MOVEMENT", evidence: [] }],
    summary: { highest_level: "INFO", undetermined: true, not_evaluated: [] },
    simulation: "NOT_REQUESTED",
    limitations,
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

test("análise estática do DemoToken: perfil não aplicado, nada do token apresentado como confirmado", async () => {
  const card = await renderResult(analysis("PROFILE_NOT_CHECKED"));
  const text = card.textContent ?? "";
  expect(text).toContain("Sem perfil aplicado (existe perfil técnico para esta rede e este endereço, mas a verificação do código não foi realizada");
  expect(text).toContain(LIMITATION_TEXT.PROFILE_CODE_NOT_CHECKED!);
  expect(text).toContain("unidades mínimas");
  expect(text).not.toContain("VDT");
  expect(text).not.toMatch(/18 decimais|ERC20 \(/);
  expect(explainCall(analysis("PROFILE_NOT_CHECKED"))).toBe(
    `Se o contrato seguir o padrão ERC-20 (não confirmado): move 50.000.000.000.000.000.000 unidades mínimas do seu saldo para ${SAMPLE.spender}.`);
});

test("código conferido: perfil técnico aplicado, quantidades em VDT e sem atestar legitimidade", async () => {
  const card = await renderResult(analysis("PROFILE_MATCHED"));
  const text = card.textContent ?? "";
  expect(text).toContain("Perfil técnico ERC20 (VDT, 18 decimais, contrato sintético de teste): rede, endereço e código conferidos. Perfil técnico não atesta legitimidade do contrato.");
  expect(explainCall(analysis("PROFILE_MATCHED"))).toBe(`Move 50 VDT do seu saldo para ${SAMPLE.spender}.`);
  expect(text).toContain("50 VDT");
  expect(text).not.toMatch(/\b(seguro|legítimo|oficial|confiável)\b/i);
});

test.each([
  ["PROFILE_CODE_MISMATCH", /Sem perfil aplicado \(o código no endereço não corresponde ao perfil registrado/],
  ["PROFILE_STALE", /Sem perfil aplicado \(a revisão do perfil venceu/],
  ["NO_PROFILE", /Sem perfil aplicado \(sem perfil registrado para esta rede e este endereço/],
] as const)("estado %s tem texto próprio e não mostra o token", async (status, expected) => {
  expect(profileText(analysis(status).contract)).toMatch(expected);
  expect(explainCall(analysis(status))).toContain("unidades mínimas");
  const card = await renderResult(analysis(status));
  expect(card.textContent).not.toContain("VDT");
  expect(card.textContent).toContain(LIMITATION_TEXT.NO_CONTRACT_PROFILES!);
});

test("o cliente não mostra características do perfil fora de PROFILE_MATCHED, mesmo se vierem", () => {
  const forged = { address: DEMO_TOKEN, profile_status: "PROFILE_NOT_CHECKED" as const, profile: PROFILE };
  expect(profileText(forged)).toMatch(/^Sem perfil aplicado/);
  expect(profileText(forged)).not.toContain("VDT");
  const result = { ...analysis("PROFILE_NOT_CHECKED"), contract: forged };
  result.movements = [{ ...result.movements![0]!, amount: { raw: RAW, display: "50", unit: "VDT" } }];
  expect(explainCall(result)).not.toContain("VDT");
});

test("resposta antiga, sem estado do perfil, continua legível e não afirma conferência", () => {
  expect(profileText({ address: DEMO_TOKEN, profile: null })).toMatch(/^Sem perfil aplicado/);
  const old = profileText({ address: DEMO_TOKEN, profile: { standard: "ERC20", symbol: "VDT", decimals: 18 } });
  expect(old).toBe("Perfil técnico ERC20 (VDT, 18 decimais). Perfil técnico não atesta legitimidade do contrato.");
});
