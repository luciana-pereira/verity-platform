import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { type NetworkInfo, isLookupResponse, isNetworkList, lookupTransaction } from "../features/transaction-intelligence/api";
import { OnChainLookup } from "../features/transaction-intelligence/OnChainLookup";
import { jsonResponse } from "./fixtures";

const HASH = "0x" + "ab".repeat(32);
const ETH = { chain_id: 1, name: "Ethereum", native_symbol: "ETH", native_decimals: 18, environment: "PUBLIC_MAINNET" } as const;
const networks: NetworkInfo[] = [
  { chain_id: 31337, name: "Anvil (rede local de teste)", native_symbol: "ETH", native_decimals: 18, environment: "LOCAL_TEST", read: "LOCAL_ONLY" },
  { ...ETH, read: "AVAILABLE" },
  { chain_id: 8453, name: "Base", native_symbol: "ETH", native_decimals: 18, environment: "PUBLIC_MAINNET", read: "NOT_CONFIGURED" },
];
// Formato real de POST /api/v1/transactions/lookups (reduzido).
const found = {
  result: "FOUND", source: "PUBLIC_NETWORK_READ", network: ETH, tx_hash: HASH,
  limitations: ["READ_ONLY_PUBLIC_NETWORK", "NOT_A_SIMULATION", "NO_SIGNING_OR_BROADCAST", "RPC_PROVIDER_IS_TRUSTED"],
  checked_at: "2026-12-04T12:00:00Z",
  on_chain: { status: "SUCCESS", block_number: "100", latest_block: "112", confirmations: "13",
    from: "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266", to: "0x5FbDB2315678afecb367f032d93F642f64180aa3",
    value: "0", value_display: "0", value_unit: "ETH", nonce: "7", gas_used: "46280", destination_has_code: true,
    rpc_role: "SECONDARY", attempts: 2, duration_ms: 180 },
  events: [{ kind: "APPROVAL", contract: "0x5FbDB2315678afecb367f032d93F642f64180aa3", owner: "0xf39F", spender: "0x7099",
    amount: "115792089237316195423570985008687907853269984665640564039457584007913129639935", token_id: null, approved: null }],
  unknown_logs: 1,
  analysis: null,
};

afterEach(() => vi.restoreAllMocks());

describe("contratos de resposta", () => {
  it("aceita a lista de redes e a consulta no formato do backend", () => {
    expect(isNetworkList({ networks })).toBe(true);
    expect(isNetworkList({ networks: [{ ...ETH, read: "MAYBE" }] })).toBe(false);
    expect(isLookupResponse(found)).toBe(true);
    expect(isLookupResponse({ ...found, source: "SIMULATION" })).toBe(false);
    expect(isLookupResponse({ ...found, on_chain: { ...found.on_chain, value: "1.5" } })).toBe(false);
  });

  it("envia só rede e hash, nunca URL de RPC", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(found));
    await lookupTransaction(1, HASH);
    const [url, init] = spy.mock.calls[0] as [string, RequestInit];
    expect(url).toContain("/api/v1/transactions/lookups");
    expect(JSON.parse(String(init.body))).toEqual({ chain_id: 1, tx_hash: HASH });
  });
});

describe("consulta on-chain", () => {
  it("lista só as redes públicas, valida o hash e mostra os fatos da rede", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(found));
    render(<OnChainLookup networks={networks} />);
    const select = screen.getByLabelText("Rede") as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value)).toEqual(["1", "8453"]);
    expect(select.options[1]?.textContent).toMatch(/não configurada/);
    const button = screen.getByRole("button", { name: "Consultar na rede" }) as HTMLButtonElement;
    fireEvent.change(screen.getByLabelText(/Hash da transação/), { target: { value: "0x12" } });
    expect(button.disabled).toBe(true);
    expect(screen.getByText(/Formato inválido/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Hash da transação/), { target: { value: HASH } });
    fireEvent.click(button);
    await waitFor(() => expect(screen.getByText("Transação publicada em Ethereum")).toBeTruthy());
    expect(screen.getByText("Consulta pública (somente leitura)")).toBeTruthy();
    expect(screen.getByText(/Executada com sucesso na rede/)).toBeTruthy();
    expect(screen.getByText(/secundário \(2 tentativa/)).toBeTruthy();
    expect(screen.getByText(/mais 1 não reconhecidos/)).toBeTruthy();
    expect(screen.getByText(/nunca pede sua chave nem transmite/)).toBeTruthy();
    expect(screen.getByText(/não o consenso da rede/)).toBeTruthy();
  });

  it("rede sem provedor ou indisponível nunca vira resultado", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse({
      result: "UNAVAILABLE", source: "PUBLIC_NETWORK_READ", network: ETH, tx_hash: HASH,
      limitations: [], checked_at: "x", reason_codes: ["RPC_NOT_CONFIGURED"] }));
    render(<OnChainLookup networks={networks} />);
    fireEvent.change(screen.getByLabelText(/Hash da transação/), { target: { value: HASH } });
    fireEvent.click(screen.getByRole("button", { name: "Consultar na rede" }));
    expect(await screen.findByText(/não tem provedor configurado/)).toBeTruthy();
    expect(screen.queryByText(/Transação publicada em/)).toBeNull();
  });

  it("sem redes públicas na lista, a seção não aparece", () => {
    const { container } = render(<OnChainLookup networks={networks.slice(0, 1)} />);
    expect(container.textContent).toBe("");
  });
});
