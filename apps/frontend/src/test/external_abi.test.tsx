import { render, screen } from "@testing-library/react";
import { EXTERNAL_NOTICE, EXTERNAL_TITLE, ExternalAbiPanel } from "../features/transaction-intelligence/ExternalAbiPanel";
import { isExternalDecoding } from "../features/transaction-intelligence/externalAbi";

const CONTRACT = "0x5FbDB2315678afecb367f032d93F642f64180aa3";
const IMPL = "0xe7f1725E7734CE288F8367e1Bb143E90bb3F0512";
const DECODED = {
  status: "DECODED_WITH_EXTERNAL_ABI", source: "SOURCIFY", label: "EXTERNAL_SOURCE_SOURCIFY", auxiliary: true,
  chain_id: 1, contract: CONTRACT, abi_address: CONTRACT, match: "exact_match", runtime_match: "exact_match",
  creation_match: "exact_match", bytecode_hash: "0x" + "ab".repeat(32), checked_at: "2026-12-04T12:00:00Z",
  function: { name: "approve", signature: "approve(address,uint256)", selector: "0x095ea7b3" },
  params: [{ name: "spender", type: "address", value: IMPL }, { name: "amount", type: "uint256", value: "5" }],
  proxy: null, reasons: ["EXTERNAL_ABI_AUXILIARY_ONLY", "EXTERNAL_ABI_NOT_PROOF_OF_LEGITIMACY"],
};

function panel(value: unknown) {
  return render(<ExternalAbiPanel value={value} networkName="Ethereum" />);
}

test("decodificação externa: fonte, rede, contrato, correspondência, horário e aviso de não legitimidade", () => {
  panel(DECODED);
  const block = screen.getByRole("region", { name: EXTERNAL_TITLE });
  expect(block.getAttribute("data-source")).toBe("sourcify");
  expect(block.textContent).toContain("Fonte externa: Sourcify");
  expect(block.textContent).toContain("ABI auxiliar");
  expect(block.textContent).toContain("Ethereum (chain ID 1)");
  expect(block.textContent).toContain(CONTRACT);
  expect(block.textContent).toContain("correspondência exata (exact_match)");
  expect(block.querySelector("time")!.getAttribute("dateTime")).toBe("2026-12-04T12:00:00Z");
  expect(block.textContent).toContain("approve(address,uint256)");
  expect(block.textContent).toContain(EXTERNAL_NOTICE);
  // Fora do aviso (que nega essas qualidades), nenhuma afirmação de segurança ou legitimidade.
  const withoutNotice = (block.textContent ?? "").replace(EXTERNAL_NOTICE, "");
  expect(withoutNotice).not.toMatch(/segur|legítim|confiáve|oficial|aprovad/i);
});

test("correspondência parcial aparece como match, sem virar exact_match", () => {
  panel({ ...DECODED, match: "match", runtime_match: "match", reasons: [...DECODED.reasons, "SOURCIFY_PARTIAL_MATCH"] });
  const text = screen.getByRole("region", { name: EXTERNAL_TITLE }).textContent ?? "";
  expect(text).toContain("correspondência parcial (match)");
  expect(text).not.toContain("exact_match");
});

test.each([
  ["NOT_VERIFIED", ["CONTRACT_NOT_VERIFIED_ON_SOURCIFY"], /não indica fraude/],
  ["SOURCE_UNAVAILABLE", ["SOURCE_TIMEOUT"], /Fonte externa indisponível/],
  ["PARTIAL", ["SELECTOR_NOT_IN_EXTERNAL_ABI"], /continua sem identificação/],
  ["INCONCLUSIVE", ["CALLDATA_INCOMPATIBLE_WITH_EXTERNAL_ABI"], /descartada/],
  ["INCONCLUSIVE", ["BEACON_PROXY_NOT_RESOLVED", "IMPLEMENTATION_NOT_DETERMINED"], /IMPLEMENTATION_NOT_DETERMINED/],
])("%s com %j é explicado sem inventar parâmetros", (status, reasons, pattern) => {
  panel({ ...DECODED, status, function: null, params: [], reasons: [...DECODED.reasons, ...reasons] });
  const block = screen.getByRole("region", { name: EXTERNAL_TITLE });
  expect(block.textContent).toMatch(pattern);
  expect(block.querySelectorAll("li code")).toHaveLength(0);
});

test("proxy EIP-1967: mostra o contrato original e a implementação usada", () => {
  panel({ ...DECODED, abi_address: IMPL, proxy: { standard: "EIP-1967", implementation: IMPL, beacon: null, admin: null },
    reasons: [...DECODED.reasons, "PROXY_EIP1967_IMPLEMENTATION_USED"] });
  const text = screen.getByRole("region", { name: EXTERNAL_TITLE }).textContent ?? "";
  expect(text).toContain(CONTRACT);
  expect(text).toContain(`ABI da implementação${IMPL}`);
  expect(text).toContain("foi usada a ABI do contrato de implementação");
});

test("desligado, não aplicável ou fora do contrato: nada é exibido", () => {
  for (const value of [{ ...DECODED, status: "DISABLED" }, { ...DECODED, status: "NOT_APPLICABLE" }, null, "x",
    { ...DECODED, source: "OTHER" }, { ...DECODED, auxiliary: false }, { ...DECODED, match: "full" },
    { ...DECODED, contract: "javascript:alert(1)" }, { ...DECODED, reasons: ["<img>"] }]) {
    const { container, unmount } = panel(value);
    expect(container.querySelector(".tx-external")).toBeNull();
    unmount();
  }
  expect(isExternalDecoding(DECODED)).toBe(true);
});
