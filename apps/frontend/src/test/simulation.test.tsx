import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AnalysisResult, Finding } from "../features/transaction-intelligence/api";
import { classifyRisk } from "../features/transaction-intelligence/risk";
import { SimulationPanel, simulationGuide } from "../features/transaction-intelligence/SimulationPanel";
import {
  type SimulationResult,
  fetchScenarios,
  formatUnits,
  isSimulationResult,
  runSimulation,
  simulatorBaseUrl,
} from "../features/transaction-intelligence/simulator";

const BASE = "https://verity-sim.example";
const MAX = "115792089237316195423570985008687907853269984665640564039457584007913129639935";
const ANA = "0x70997970C51812dc3A010C7d01b50e0d17dc79C8";
const OPERATOR = "0x90F79bf6EB2c4f870365E785982E1f101E93b906";
const TOKEN = "0x5FbDB2315678afecb367f032d93F642f64180aa3";
const TX = { chain_id: 31337, from: ANA, to: TOKEN, value: "0", data: "0x095ea7b3" };

// Formato real devolvido por POST /api/v1/simulations (apps/evm-simulator), reduzido.
const state = (allowance: string) => ({
  accounts: [{ address: ANA, label: "Ana (investidora de demonstração)", native_wei: "1", token_units: "1000000000000000000000" }],
  allowances: [{ owner: ANA, spender: OPERATOR, token_units: allowance, unlimited: String(allowance === MAX) }],
});
const unlimitedResult: SimulationResult = {
  environment: { network: "Anvil local de demonstração", chain_id: 31337, public_blockchain: false, state_restored: true },
  transaction: { hash: "0x" + "ab".repeat(32), from: ANA, to: TOKEN, value: "0", data: "0x095ea7b3", function: "approve(address,uint256)", executed_on: "ANVIL_LOCAL" },
  receipt: { status: "SUCCESS", block_number: "4", gas_used: "26000", logs: [{ event: "Approval", owner: ANA, spender: OPERATOR, value: MAX }] },
  token: { address: TOKEN, symbol: "VDT", decimals: 18 },
  before: state("200000000000000000000"),
  after: state(MAX),
  changes: [{ kind: "ALLOWANCE", account: ANA, spender: OPERATOR, before: "200000000000000000000", after: MAX }],
  limitations: ["LOCAL_DEMO_NETWORK_ONLY", "STATE_REVERTED_AFTER_SIMULATION"],
};
const scenarioList = {
  environment: { network: "Anvil local de demonstração", chain_id: 31337, public_blockchain: false },
  token: { address: TOKEN, symbol: "VDT", decimals: 18 },
  participants: [{ address: ANA, label: "Ana (investidora de demonstração)" }, { address: OPERATOR, label: "Endereço não reconhecido (operador de demonstração)" }],
  scenarios: [{ scenario_id: "APPROVE_UNLIMITED", title: "Autorização ilimitada", description: "d", transaction: TX }],
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => vi.restoreAllMocks());

describe("URL do simulador", () => {
  it("aceita só https (http apenas para localhost) e recusa URL com credencial ou consulta", () => {
    expect(simulatorBaseUrl("https://verity-sim.example/")).toBe(BASE);
    expect(simulatorBaseUrl("http://127.0.0.1:7860")).toBe("http://127.0.0.1:7860");
    expect(simulatorBaseUrl("http://verity-sim.example")).toBeNull();
    expect(simulatorBaseUrl("https://u:p@verity-sim.example")).toBeNull();
    expect(simulatorBaseUrl("https://verity-sim.example/?x=1")).toBeNull();
    expect(simulatorBaseUrl("")).toBeNull();
    expect(simulatorBaseUrl(undefined)).toBeNull();
  });
});

describe("cliente do simulador", () => {
  it("sem URL configurada não faz requisição e diz que não está configurado", async () => {
    const fetcher = vi.fn();
    expect(await runSimulation(TX, null, fetcher)).toEqual({ kind: "unavailable", reason: "NOT_CONFIGURED" });
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("aceita a resposta no contrato e descarta a que está fora dele", async () => {
    expect(isSimulationResult(unlimitedResult)).toBe(true);
    const fake = { ...unlimitedResult, environment: { ...unlimitedResult.environment, public_blockchain: true } };
    expect(isSimulationResult(fake)).toBe(false);
    const outcome = await runSimulation(TX, BASE, vi.fn().mockResolvedValue(json(fake)));
    expect(outcome).toEqual({ kind: "unavailable", reason: "INVALID_RESPONSE" });
  });

  it("traduz 422, 429, 503 ocupado, inicializando e falha de rede", async () => {
    expect(await runSimulation(TX, BASE, vi.fn().mockResolvedValue(json({ error: "TARGET_NOT_IN_DEMO_CATALOG" }, 422))))
      .toEqual({ kind: "rejected", code: "TARGET_NOT_IN_DEMO_CATALOG" });
    expect(await runSimulation(TX, BASE, vi.fn().mockResolvedValue(json({ error: "RATE_LIMITED" }, 429))))
      .toEqual({ kind: "unavailable", reason: "RATE_LIMITED" });
    expect(await runSimulation(TX, BASE, vi.fn().mockResolvedValue(json({ error: "SIMULATOR_BUSY" }, 503))))
      .toEqual({ kind: "unavailable", reason: "BUSY" });
    expect(await fetchScenarios(BASE, vi.fn().mockResolvedValue(json({ status: "STARTING" }, 503))))
      .toEqual({ kind: "unavailable", reason: "STARTING" });
    expect(await runSimulation(TX, BASE, vi.fn().mockRejectedValue(new TypeError("offline"))))
      .toEqual({ kind: "unavailable", reason: "UNAVAILABLE" });
    const aborted = vi.fn().mockRejectedValue(new DOMException("aborted", "AbortError"));
    expect(await runSimulation(TX, BASE, aborted)).toEqual({ kind: "unavailable", reason: "TIMEOUT" });
  });

  it("envia só o corpo da transação, sem cookies, para a URL do simulador", async () => {
    const fetcher = vi.fn().mockResolvedValue(json(unlimitedResult));
    await runSimulation(TX, BASE, fetcher);
    const [url, init] = fetcher.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`${BASE}/api/v1/simulations`);
    expect(init.credentials).toBe("omit");
    expect(JSON.parse(String(init.body))).toEqual(TX);
  });
});

describe("formatação sem float", () => {
  it("formata unidades mínimas e o máximo de uint256", () => {
    expect(formatUnits("1000000000000000000000", 18, "VDT")).toBe("1.000 VDT");
    expect(formatUnits("100000000000000000", 18, "ETH de teste")).toBe("0,1 ETH de teste");
    expect(formatUnits(MAX, 18, "VDT")).toBe("ilimitado (VDT)");
  });
});

describe("painel de execução", () => {
  it("sem simulador configurado, informa uma vez, não consulta a rede e não oferece execução", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    render(<SimulationPanel onAnalyze={vi.fn()} baseUrl={null} />);
    expect(await screen.findByText(/não está configurado nesta publicação/)).toBeTruthy();
    expect(screen.getAllByText(/não está configurado nesta publicação/)).toHaveLength(1);
    expect(screen.queryByText(/Consultando o simulador/)).toBeNull();
    expect(screen.queryByRole("group", { name: "Cenários de demonstração" })).toBeNull();
    expect(screen.queryByText(/Posso executar/)).toBeNull();
    expect(screen.getByText(/Nesta publicação não executo cenários/)).toBeTruthy();
    expect(screen.getByText(/Quando o simulador de demonstração está disponível/)).toBeTruthy();
    expect(screen.queryByText(/Transação executada/)).toBeNull();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("com simulador configurado, mostra os cenários e a Lina oferece a execução", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() => Promise.resolve(json(scenarioList)));
    render(<SimulationPanel onAnalyze={vi.fn()} baseUrl={BASE} />);
    expect(await screen.findByRole("button", { name: "Autorização ilimitada" })).toBeTruthy();
    expect(screen.getByText(/Posso executar um cenário de demonstração/)).toBeTruthy();
    expect(screen.getByText(/Cada cenário é analisado pela VERITY/)).toBeTruthy();
    expect(screen.queryByText(/não está configurado/)).toBeNull();
  });

  it("simulador configurado que não responde a tempo: aviso de timeout, sem oferta de execução", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new DOMException("aborted", "AbortError"));
    render(<SimulationPanel onAnalyze={vi.fn()} baseUrl={BASE} />);
    expect(await screen.findByText(/demorou demais para responder/)).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Cenários de demonstração" })).toBeNull();
    expect(screen.queryByText(/Posso executar/)).toBeNull();
    expect(screen.getByText(/Sem resposta do simulador, não executo cenários/)).toBeTruthy();
    expect(screen.queryByText(/não está configurado/)).toBeNull();
  });

  it("a Lina só oferece execução quando o catálogo do simulador chegou", () => {
    const ok = { kind: "ok" as const, data: scenarioList as never };
    expect(simulationGuide(null)).toMatch(/Assim que o simulador responder/);
    expect(simulationGuide(null, { kind: "unavailable", reason: "NOT_CONFIGURED" })).toMatch(/Nesta publicação não executo cenários/);
    for (const reason of ["STARTING", "UNAVAILABLE", "BUSY", "RATE_LIMITED", "TIMEOUT", "INVALID_RESPONSE"] as const) {
      const text = simulationGuide(null, { kind: "unavailable", reason });
      expect(text).toMatch(/não executo cenários/);
      expect(text).not.toMatch(/Posso executar/);
    }
    expect(simulationGuide(null, ok)).toMatch(/Posso executar/);
  });

  it("executa o cenário, pede a análise estática e mostra antes, depois e hash local", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => Promise.resolve(
      String(input).endsWith("/api/v1/scenarios") ? json(scenarioList) : json(unlimitedResult)));
    const onAnalyze = vi.fn();
    render(<SimulationPanel onAnalyze={onAnalyze} baseUrl={BASE} />);
    fireEvent.click(await screen.findByRole("button", { name: "Autorização ilimitada" }));
    expect(onAnalyze).toHaveBeenCalledWith(TX);
    await waitFor(() => expect(screen.getByText("Transação executada na EVM local de demonstração")).toBeTruthy());
    expect(screen.getByText(unlimitedResult.transaction.hash)).toBeTruthy();
    expect(screen.getByText(/Autorização de Ana .* para Endereço não reconhecido .*200 VDT → ilimitado \(VDT\)/)).toBeTruthy();
    expect(screen.getByText(/a autorização ficou ilimitada/)).toBeTruthy();
    expect(screen.getByText(/não numa blockchain pública/)).toBeTruthy();
  });

  it("simulador indisponível não vira resultado", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => Promise.resolve(
      String(input).endsWith("/api/v1/scenarios") ? json(scenarioList) : json({ error: "SIMULATION_UNAVAILABLE" }, 503)));
    render(<SimulationPanel onAnalyze={vi.fn()} baseUrl={BASE} />);
    fireEvent.click(await screen.findByRole("button", { name: "Autorização ilimitada" }));
    expect(await screen.findByText(/indisponível agora. Nenhum resultado foi inferido/)).toBeTruthy();
    expect(screen.queryByText(/Transação executada/)).toBeNull();
    expect(simulationGuide({ kind: "unavailable", reason: "UNAVAILABLE" })).toMatch(/não mostro antes e depois/);
  });
});

function finding(rule_id: string, reason_code: string, level: Finding["level"], outcome: Finding["outcome"]): Finding {
  return { rule_id, rule_version: "1.0.0", outcome, level, reason_code, evidence: [] };
}
function analysis(findings: Finding[], undetermined = false): AnalysisResult {
  return {
    result: "ANALYZED", mode: "STATIC", abi_catalog_version: "1.0.0", ruleset_version: "1.0.0",
    transaction: { chain_id: 31337, from: ANA, to: TOKEN, value: "0", calldata_bytes: 68 },
    call: { decoding_status: "DECODED", function_id: "F-03", signature: "approve(address,uint256)", selector: "0x095ea7b3", semantic_type: null, semantics_confirmed: true, profile_required: false, params: [] },
    findings, summary: { highest_level: "INFO", undetermined, not_evaluated: undetermined ? ["R-TX-005"] : [] },
    simulation: "NOT_REQUESTED", limitations: [], checked_at: "2026-12-04T10:00:00Z",
  };
}

describe("classificação de risco", () => {
  it("PERIGO com regra HIGH acionada, com justificativa", () => {
    const risk = classifyRisk(analysis([finding("R-TX-001", "UNLIMITED_ALLOWANCE", "HIGH", "TRIGGERED")]));
    expect(risk.level).toBe("PERIGO");
    expect(risk.reasons[0]).toContain("R-TX-001");
  });
  it("ATENÇÃO com regra CAUTION ou com regras não avaliadas", () => {
    expect(classifyRisk(analysis([finding("R-TX-002", "ALLOWANCE_EXCEEDS_BALANCE", "CAUTION", "TRIGGERED")])).level).toBe("ATENÇÃO");
    expect(classifyRisk(analysis([finding("R-TX-005", "X", "UNDETERMINED", "NOT_EVALUATED")], true)).level).toBe("ATENÇÃO");
  });
  it("BAIXO nunca diz que é seguro", () => {
    const risk = classifyRisk(analysis([finding("R-TX-001", "UNLIMITED_ALLOWANCE", "HIGH", "NOT_TRIGGERED")]));
    expect(risk.level).toBe("BAIXO");
    expect(risk.reasons.join(" ")).toMatch(/não quer dizer que a transação é segura/);
  });
});

// Valores de referência gerados com a implementação anterior (regex), antes da troca por funções
// lineares: a formatação não muda. Inclui a peculiaridade existente de "1" com 18 casas.
describe("formatação sem backtracking (Sonar)", () => {
  it.each([
    ["0", 18, "0 U"], ["1", 18, "0,000000 U"], ["999", 0, "999 U"], ["1000", 0, "1.000 U"],
    ["1234567", 0, "1.234.567 U"], ["12345678901234567890", 0, "12.345.678.901.234.567.890 U"],
    ["1000000000000000000000", 18, "1.000 U"], ["100000000000000000", 18, "0,1 U"],
    ["123456789012345678901234", 18, "123.456,789012 U"], ["1", 6, "0,000001 U"],
    ["1500000", 6, "1,5 U"], ["120", 2, "1,2 U"], ["100", 2, "1 U"], ["1000001", 6, "1,000001 U"],
    ["999999999999", 3, "999.999.999,999 U"],
  ] as const)("formatUnits(%s, %i) = %s", (raw, decimals, expected) => {
    expect(formatUnits(raw, decimals, "U")).toBe(expected);
  });

  it.each([
    ["https://a.example/", "https://a.example"], ["https://a.example/api//", "https://a.example/api"],
    ["https://a.example/a/b/", "https://a.example/a/b"], ["https://a.example/a//b", "https://a.example/a//b"],
    ["http://127.0.0.1:7860/x///", "http://127.0.0.1:7860/x"],
  ])("simulatorBaseUrl(%s) = %s", (raw, expected) => {
    expect(simulatorBaseUrl(raw)).toBe(expected);
  });

  it("entradas longas e adversariais terminam rápido e com o resultado certo", () => {
    const n = 50_000;
    const digits = "9".repeat(n);
    const zeros = "1" + "0".repeat(100_000);
    const slashes = "https://a.example/" + "/".repeat(200_000) + "x" + "/".repeat(200_000);
    const started = performance.now();
    const big = formatUnits(digits, 0, "U");
    const fraction = formatUnits(zeros, 100_000, "U");
    const url = simulatorBaseUrl(slashes);
    const elapsed = performance.now() - started;
    expect(big.length).toBe(n + Math.floor((n - 1) / 3) + 2);
    expect(big.startsWith("99.999.999")).toBe(true);
    expect(fraction).toBe("1 U");
    expect(url).toBe("https://a.example/" + "/".repeat(200_000) + "x");
    // Folga ampla para CI lento; com as regex anteriores o caso de barras é quadrático.
    expect(elapsed).toBeLessThan(2000);
  });
});
