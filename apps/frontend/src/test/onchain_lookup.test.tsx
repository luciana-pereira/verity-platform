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
const BSC: NetworkInfo = { chain_id: 56, name: "BNB Smart Chain", native_symbol: "BNB", native_decimals: 18,
  environment: "PUBLIC_MAINNET", read: "DISABLED", enabled: false, configured: true };
const BLOCK = { number: "100", hash: "0x" + "cd".repeat(32), timestamp: "1700000000", time: "2023-11-14T22:13:20Z",
  gas_used: "30000000", gas_limit: "30000000", transaction_count: 2 };
// Formato real de POST /api/v1/transactions/lookups (reduzido).
const found = {
  result: "FOUND", source: "PUBLIC_NETWORK_READ", network: ETH, tx_hash: HASH,
  limitations: ["READ_ONLY_PUBLIC_NETWORK", "NOT_A_SIMULATION", "NO_SIGNING_OR_BROADCAST", "RPC_PROVIDER_IS_TRUSTED"],
  checked_at: "2026-12-04T12:00:00Z",
  on_chain: { status: "SUCCESS", block_number: "100", latest_block: "112", confirmations: "13",
    from: "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266", to: "0x5FbDB2315678afecb367f032d93F642f64180aa3",
    value: "0", value_display: "0", value_unit: "ETH", nonce: "7", gas_used: "46280", destination_has_code: true,
    rpc_role: "SECONDARY", attempts: 2, duration_ms: 180,
    tx_type: 2, gas_limit: "100000", gas_price: "1000000000", max_fee_per_gas: "2000000000",
    max_priority_fee_per_gas: "1000000000", effective_gas_price: "1000000000",
    execution_fee: "46280000000000", execution_fee_display: "0.00004628", l1_fee: null, fee_unit: "ETH",
    block: BLOCK },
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
    expect(isNetworkList({ networks: [...networks, BSC] })).toBe(true);
    expect(isNetworkList({ networks: [{ ...BSC, enabled: "no" }] })).toBe(false);
    // Campos do ADR-0026 fora do formato invalidam a resposta inteira; ausentes, não.
    expect(isLookupResponse({ ...found, on_chain: { ...found.on_chain, execution_fee: "0.1" } })).toBe(false);
    expect(isLookupResponse({ ...found, on_chain: { ...found.on_chain, block: { ...BLOCK, hash: "0x12" } } })).toBe(false);
    const { block: _block, gas_limit: _gas, ...older } = found.on_chain;
    expect(isLookupResponse({ ...found, on_chain: older })).toBe(true);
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
    expect(screen.getByText("2023-11-14T22:13:20Z")).toBeTruthy();
    expect(screen.getByText("0x" + "cd".repeat(32))).toBeTruthy();
    expect(screen.getByText(/0,00004628 ETH/)).toBeTruthy();
    expect(screen.getByText("1000000000 wei")).toBeTruthy();
    expect(screen.getByText("2026-12-04T12:00:00Z")).toBeTruthy();
  });

  it("rede desabilitada aparece, mas não pode ser escolhida", () => {
    render(<OnChainLookup networks={[...networks, BSC]} />);
    const select = screen.getByLabelText("Rede") as HTMLSelectElement;
    const bsc = Array.from(select.options).find((o) => o.value === "56");
    expect(bsc?.disabled).toBe(true);
    expect(bsc?.textContent).toMatch(/desabilitada/);
    expect(select.value).toBe("1");
  });

  it("sem cabeçalho do bloco, informa a ausência sem inferir", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse({ ...found, on_chain: { ...found.on_chain, block: null } }));
    render(<OnChainLookup networks={networks} />);
    fireEvent.change(screen.getByLabelText(/Hash da transação/), { target: { value: HASH } });
    fireEvent.click(screen.getByRole("button", { name: "Consultar na rede" }));
    expect(await screen.findByText(/indisponível nesta consulta/)).toBeTruthy();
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

describe("transações antigas e dados parciais", () => {
  async function query(body: unknown): Promise<HTMLElement> {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(body));
    const view = render(<OnChainLookup networks={networks} />);
    fireEvent.change(screen.getByLabelText(/Hash da transação/), { target: { value: HASH } });
    fireEvent.click(screen.getByRole("button", { name: "Consultar na rede" }));
    await waitFor(() => expect(view.container.querySelector(".results")?.textContent).not.toBe(""));
    return view.container;
  }
  const noFraudWords = (text: string) => expect(text).not.toMatch(/fraude|golpe|falsa|falso/i);
  const withoutReceipt = { ...found.on_chain, status: "RECEIPT_UNAVAILABLE", gas_used: null,
    effective_gas_price: null, execution_fee: null, execution_fee_display: null };

  it("contratos: aceita os status novos e events_available, recusa status desconhecido", () => {
    for (const status of ["RECEIPT_UNAVAILABLE", "STATUS_NOT_REPORTED"]) {
      expect(isLookupResponse({ ...found, on_chain: { ...found.on_chain, status } })).toBe(true);
    }
    expect(isLookupResponse({ ...found, events_available: false })).toBe(true);
    expect(isLookupResponse({ ...found, events_available: "no" })).toBe(false);
    expect(isLookupResponse({ ...found, on_chain: { ...found.on_chain, status: "FAILED" } })).toBe(false);
  });

  it("transação antiga sem status: encontrada, sem inventar sucesso nem falha, com aviso de dados parciais", async () => {
    const container = await query({ ...found, on_chain: { ...found.on_chain, status: "STATUS_NOT_REPORTED" },
      events_available: true, limitations: [...found.limitations, "EXECUTION_STATUS_NOT_REPORTED"] });
    const text = container.textContent ?? "";
    expect(text).toContain("Transação publicada em Ethereum");
    expect(text).toMatch(/antes da atualização Byzantium, 2017\), então sucesso ou falha não são informados/);
    expect(text).not.toMatch(/Executada com sucesso|Revertida pela rede|Pendente/);
    expect(screen.getByRole("note", { name: "Dados parciais" }).textContent).toMatch(/não informa se a execução teve sucesso/);
    expect(text).toMatch(/Eventos do receipt \(1/);
    noFraudWords(text);
  });

  it("incluída em bloco sem receipt: não é pendente, mostra o bloco e diz que os eventos são desconhecidos", async () => {
    const container = await query({ ...found, on_chain: withoutReceipt, events: [], unknown_logs: 0,
      events_available: false, limitations: [...found.limitations, "RECEIPT_UNAVAILABLE"] });
    const text = container.textContent ?? "";
    expect(text).toMatch(/Incluída num bloco, mas o provedor não forneceu o receipt/);
    expect(text).not.toMatch(/Pendente \(ainda não incluída/);
    expect(text).toContain("100 / 13");
    expect(text).toContain("Eventos do receipt: indisponíveis");
    expect(text).toMatch(/não quer dizer que ela não emitiu eventos/);
    expect(text).not.toMatch(/Eventos do receipt \(0/);
    expect(screen.getByRole("note", { name: "Dados parciais" }).textContent).toMatch(/não forneceu o receipt/);
    noFraudWords(text);
  });

  it("sem cabeçalho do bloco, o aviso de dados parciais aparece", async () => {
    await query({ ...found, on_chain: { ...found.on_chain, block: null } });
    expect(screen.getByRole("note", { name: "Dados parciais" }).textContent).toMatch(/cabeçalho do bloco não pôde ser lido/);
  });

  it("consulta completa não mostra aviso de dados parciais", async () => {
    await query({ ...found, events_available: true });
    expect(screen.queryByRole("note", { name: "Dados parciais" })).toBeNull();
  });

  it("hash válido não encontrado: diz que foi o provedor e que pode ser histórico incompleto", async () => {
    const container = await query({ result: "NOT_FOUND", source: "PUBLIC_NETWORK_READ", network: ETH, tx_hash: HASH,
      limitations: ["PROVIDER_HISTORY_MAY_BE_INCOMPLETE"], checked_at: "x" });
    const text = container.textContent ?? "";
    expect(text).toMatch(/O provedor configurado para Ethereum não retornou transação com esse hash/);
    expect(text).toMatch(/antiga demais para o histórico que o provedor mantém/);
    expect(text).toMatch(/não quer dizer que o\s+hash seja inválido/);
    expect(text).not.toMatch(/A rede Ethereum não tem transação/);
    expect(text).not.toMatch(/Transação publicada em/);
    noFraudWords(text);
  });

  it("provedor indisponível: não confunde com transação inexistente nem inventa dados", async () => {
    const container = await query({ result: "UNAVAILABLE", source: "PUBLIC_NETWORK_READ", network: ETH, tx_hash: HASH,
      limitations: [], checked_at: "x", reason_codes: ["RPC_UNAVAILABLE"] });
    const text = container.textContent ?? "";
    expect(text).toMatch(/não respondeu ou não forneceu os dados agora\. Nenhum resultado foi inferido/);
    expect(text).not.toMatch(/não retornou transação|Transação publicada em|Eventos/);
  });

  it("resposta incompleta do provedor é descartada, nunca exibida", async () => {
    const container = await query({ result: "UNAVAILABLE", source: "PUBLIC_NETWORK_READ", network: ETH, tx_hash: HASH,
      limitations: [], checked_at: "x", reason_codes: ["RPC_INVALID_RESPONSE"] });
    expect(container.textContent).toMatch(/fora do formato esperado\. O resultado foi descartado/);
    expect(container.textContent).not.toMatch(/Transação publicada em/);
  });

  it("hash malformado é erro de entrada, não consulta", () => {
    const spy = vi.spyOn(globalThis, "fetch");
    render(<OnChainLookup networks={networks} />);
    fireEvent.change(screen.getByLabelText(/Hash da transação/), { target: { value: "0x" + "ab".repeat(31) } });
    expect(screen.getByText(/Formato inválido/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Consultar na rede" }));
    expect(spy).not.toHaveBeenCalled();
  });
});

// Lista como a de produção: as cinco redes públicas da D3, com BNB e Arbitrum sem provedor.
const net = (chain_id: number, name: string, read: NetworkInfo["read"], native_symbol = "ETH"): NetworkInfo => ({
  chain_id, name, native_symbol, native_decimals: 18, environment: "PUBLIC_MAINNET", read,
  enabled: read !== "DISABLED", configured: read !== "NOT_CONFIGURED" });
const publicList = (overrides: Partial<Record<number, NetworkInfo["read"]>> = {}): NetworkInfo[] => [
  networks[0]!,
  net(1, "Ethereum", overrides[1] ?? "AVAILABLE"),
  net(137, "Polygon PoS", overrides[137] ?? "AVAILABLE", "POL"),
  net(56, "BNB Smart Chain", overrides[56] ?? "NOT_CONFIGURED", "BNB"),
  net(42161, "Arbitrum One", overrides[42161] ?? "NOT_CONFIGURED"),
  net(8453, "Base", overrides[8453] ?? "AVAILABLE"),
];

function postedChainIds(spy: { mock: { calls: unknown[][] } }): number[] {
  return spy.mock.calls.map((call) => JSON.parse(String((call[1] as RequestInit).body)).chain_id as number);
}

describe("seletor de redes", () => {
  it("rede sem provedor aparece com o motivo, mas não pode ser escolhida", () => {
    render(<OnChainLookup networks={publicList()} />);
    const select = screen.getByLabelText("Rede") as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value)).toEqual(["1", "137", "56", "42161", "8453"]);
    for (const id of ["56", "42161"]) {
      const option = Array.from(select.options).find((o) => o.value === id)!;
      expect(option.disabled).toBe(true);
      expect(option.textContent).toMatch(/leitura não configurada nesta publicação/);
    }
    for (const id of ["1", "137", "8453"]) {
      expect(Array.from(select.options).find((o) => o.value === id)!.disabled).toBe(false);
    }
    expect(select.value).toBe("1");
  });

  it("nomes e chain IDs exibidos são os da lista do backend", () => {
    render(<OnChainLookup networks={publicList()} />);
    const labels = Array.from((screen.getByLabelText("Rede") as HTMLSelectElement).options).map((o) => o.textContent);
    expect(labels[2]).toMatch(/^BNB Smart Chain \(chain ID 56\)/);
    expect(labels[3]).toMatch(/^Arbitrum One \(chain ID 42161\)/);
  });

  it.each([
    [1, "Ethereum"], [137, "Polygon PoS"], [8453, "Base"], [56, "BNB Smart Chain"], [42161, "Arbitrum One"],
  ])("a consulta vai com o chain ID da rede escolhida (%i, %s)", async (chainId, name) => {
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse({
      ...found, network: { ...ETH, chain_id: chainId, name } }));
    // BNB e Arbitrum como ficariam depois de configurar o provedor no Render.
    render(<OnChainLookup networks={publicList({ 56: "AVAILABLE", 42161: "AVAILABLE" })} />);
    fireEvent.change(screen.getByLabelText("Rede"), { target: { value: String(chainId) } });
    fireEvent.change(screen.getByLabelText(/Hash da transação/), { target: { value: HASH } });
    fireEvent.click(screen.getByRole("button", { name: "Consultar na rede" }));
    expect(await screen.findByText(`Transação publicada em ${name}`)).toBeTruthy();
    expect(postedChainIds(spy)).toEqual([chainId]);
  });

  it("com a lista carregada depois, escolhe a primeira rede legível", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse({ ...found, network: { ...ETH, chain_id: 137, name: "Polygon PoS" } }));
    const { rerender } = render(<OnChainLookup networks={[]} />);
    rerender(<OnChainLookup networks={publicList({ 1: "NOT_CONFIGURED" })} />);
    const select = screen.getByLabelText("Rede") as HTMLSelectElement;
    await waitFor(() => expect(select.value).toBe("137"));
    fireEvent.change(screen.getByLabelText(/Hash da transação/), { target: { value: HASH } });
    fireEvent.click(screen.getByRole("button", { name: "Consultar na rede" }));
    await screen.findByText("Transação publicada em Polygon PoS");
    expect(postedChainIds(spy)).toEqual([137]);
  });

  it("se a rede escolhida deixa de ser legível, a seleção muda para uma legível", async () => {
    const { rerender } = render(<OnChainLookup networks={publicList()} />);
    const select = screen.getByLabelText("Rede") as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "8453" } });
    expect(select.value).toBe("8453");
    rerender(<OnChainLookup networks={publicList({ 8453: "DISABLED" })} />);
    await waitFor(() => expect(select.value).toBe("1"));
  });

  it("rede temporariamente indisponível continua escolhível", () => {
    render(<OnChainLookup networks={publicList({ 1: "TEMPORARILY_UNAVAILABLE" })} />);
    const select = screen.getByLabelText("Rede") as HTMLSelectElement;
    expect(Array.from(select.options).find((o) => o.value === "1")!.disabled).toBe(false);
    expect(select.value).toBe("1");
  });

  it("sem nenhuma rede legível, explica e não deixa consultar", () => {
    const spy = vi.spyOn(globalThis, "fetch");
    render(<OnChainLookup networks={publicList({ 1: "NOT_CONFIGURED", 137: "NOT_CONFIGURED", 8453: "DISABLED" })} />);
    expect(screen.getByText(/Nenhuma rede pública tem leitura configurada nesta publicação/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Hash da transação/), { target: { value: HASH } });
    const button = screen.getByRole("button", { name: "Consultar na rede" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    expect(spy).not.toHaveBeenCalled();
  });
});
