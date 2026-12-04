import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { App } from "../App";
import type { PhishingAnalysis } from "../api";
import { STATE_TEXT } from "../content";
import { AI_LABEL, AiSummary } from "../features/lina-summary/AiSummary";
import { type EvidenceInput, SUMMARY_PATH, evidenceFrom, isSummaryResponse } from "../features/lina-summary/api";
import { jsonResponse, recognized } from "./fixtures";

const AVAILABLE = {
  available: true, outcome: "OK", label: "GENERATED_BY_AI",
  summary: {
    overview: "O canal consultado foi reconhecido no registro assinado da VERITY.",
    points: [{ code: "EXACT_MATCH", text: "O valor consultado corresponde exatamente a uma entrada do registro." }],
  },
};
const DISABLED = { available: false, outcome: "DISABLED", label: "GENERATED_BY_AI", summary: null };
const EVIDENCE: EvidenceInput = { status: "RECOGNIZED", reason_codes: ["EXACT_MATCH"], signals: [], language: "pt-BR" };

function stubFetch(routes: Record<string, () => Response>) {
  const fn = vi.fn<typeof fetch>(async (input) => {
    const route = routes[String(input)];
    if (!route) throw new TypeError(`rota não simulada: ${String(input)}`);
    return route();
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  window.location.hash = "";
  vi.unstubAllGlobals();
});

describe("entrada do resumo: só códigos", () => {
  it("monta estado, motivos e sinais sem repetição, ordenados", () => {
    const analysis: PhishingAnalysis = {
      rules_version: "1", brands_version: "1", heuristic: true, correlation: "X", summary: "s", limitations: [],
      indicators: [{ code: "URGENCY_THREAT", level: "ATTENTION", occurrences: 1, spans: [], justification: "j" }],
      links: [{ start: 0, end: 1, host: "banco.example", obfuscated: false, registry_state: null,
        signals: ["SHORTENED_LINK", "LOOKALIKE_SUSPECTED"], justification: "j" }],
    };
    const input = evidenceFrom("NOT_RECOGNIZED", ["NO_MATCH", "NO_MATCH", "LOOKALIKE_SUSPECTED"], analysis);
    expect(input).toEqual({
      status: "NOT_RECOGNIZED", reason_codes: ["LOOKALIKE_SUSPECTED", "NO_MATCH"],
      signals: ["LOOKALIKE_SUSPECTED", "SHORTENED_LINK", "URGENCY_THREAT"], language: "pt-BR",
    });
    expect(JSON.stringify(input)).not.toContain("banco.example");
  });

  it("descarta o que não é código e não pede resumo sem estado ou com códigos demais", () => {
    expect(evidenceFrom("UNABLE_TO_CONFIRM", ["NO_MATCH", "https://x.example", "texto livre"])?.reason_codes)
      .toEqual(["NO_MATCH"]);
    expect(evidenceFrom(null, ["NO_MATCH"])).toBeNull();
    const many = Array.from({ length: 13 }, (_, i) => `CODE_${String.fromCharCode(65 + i)}`);
    expect(evidenceFrom("NOT_RECOGNIZED", many)).toBeNull();
  });
});

describe("contrato da resposta", () => {
  it("aceita só resumos rotulados e bem formados", () => {
    expect(isSummaryResponse(AVAILABLE)).toBe(true);
    expect(isSummaryResponse(DISABLED)).toBe(true);
    expect(isSummaryResponse({ ...AVAILABLE, label: "OFFICIAL" })).toBe(false);
    expect(isSummaryResponse({ ...AVAILABLE, summary: null })).toBe(false);
    expect(isSummaryResponse({ ...DISABLED, available: false, summary: AVAILABLE.summary })).toBe(false);
    expect(isSummaryResponse({ ...AVAILABLE, summary: { ...AVAILABLE.summary, overview: "x".repeat(401) } })).toBe(false);
    expect(isSummaryResponse({ ...AVAILABLE, summary: { ...AVAILABLE.summary, points: [{ code: "<b>", text: "t" }] } })).toBe(false);
  });
});

describe("bloco do resumo", () => {
  it("mostra o texto rotulado como IA, separado e com o aviso de que não é o resultado", async () => {
    const fetchMock = stubFetch({ [SUMMARY_PATH]: () => jsonResponse(AVAILABLE) });
    render(<AiSummary evidence={EVIDENCE} />);
    const block = await screen.findByRole("complementary", { name: AI_LABEL });
    expect(block.getAttribute("data-generated-by")).toBe("ai");
    expect(block.textContent).toContain("Não é o resultado da verificação");
    expect(block.textContent).toContain(AVAILABLE.summary.overview);
    expect(JSON.parse(String(fetchMock.mock.calls[0]![1]!.body))).toEqual(EVIDENCE);
  });

  it.each([
    ["desligado", () => jsonResponse(DISABLED)],
    ["erro do servidor", () => jsonResponse({ detail: "x" }, 500)],
    ["resposta fora do contrato", () => jsonResponse({ available: true, summary: "texto" })],
    ["limite de consultas", () => jsonResponse({ detail: "x" }, 429)],
  ])("%s: nada é exibido", async (_name, reply) => {
    const fetchMock = stubFetch({ [SUMMARY_PATH]: reply });
    const { container } = render(<AiSummary evidence={EVIDENCE} />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(container.querySelector(".ai-summary")).toBeNull();
  });

  it("não faz pedido sem evidência", () => {
    const fetchMock = stubFetch({});
    render(<AiSummary evidence={null} />);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("o texto é exibido como texto, nunca como HTML", async () => {
    const hostile = { ...AVAILABLE, summary: { ...AVAILABLE.summary, overview: "<img src=x onerror=alert(1)> texto" } };
    stubFetch({ [SUMMARY_PATH]: () => jsonResponse(hostile) });
    const { container } = render(<AiSummary evidence={EVIDENCE} />);
    await screen.findByRole("complementary", { name: AI_LABEL });
    expect(container.querySelector(".ai-summary img")).toBeNull();
    expect(container.textContent).toContain("<img src=x onerror=alert(1)>");
  });
});

describe("tela de verificação", () => {
  function verifyDomain() {
    window.location.hash = "#verificacao";
    render(<App />);
    fireEvent.click(screen.getByRole("radio", { name: /Instituição/ }));
    fireEvent.change(screen.getByLabelText("Tipo de identificador"), { target: { value: "DOMAIN" } });
    fireEvent.change(screen.getByLabelText("Valor recebido"), { target: { value: "glina.example" } });
    fireEvent.click(screen.getByRole("button", { name: /Verificar agora/ }));
  }

  it("o resultado e a fala determinística da Lina vêm primeiro; o resumo é acréscimo", async () => {
    const fetchMock = stubFetch({
      "/api/v1/registry/current": () => jsonResponse({}, 503),
      "/api/v1/verifications": () => jsonResponse(recognized),
      [SUMMARY_PATH]: () => jsonResponse(AVAILABLE),
    });
    verifyDomain();
    expect(await screen.findByText(STATE_TEXT.RECOGNIZED)).toBeTruthy();
    const speech = document.querySelector(".lina-guide .speech")!.textContent;
    await screen.findByRole("complementary", { name: AI_LABEL });
    expect(document.querySelector(".lina-guide .speech")!.textContent).toBe(speech);  // fala intacta
    const call = fetchMock.mock.calls.find(([url]) => url === SUMMARY_PATH)!;
    const body = JSON.parse(String(call[1]!.body));
    expect(Object.keys(body).sort()).toEqual(["language", "reason_codes", "signals", "status"]);
    expect(String(call[1]!.body)).not.toContain("glina.example");
    const urls = fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls.indexOf("/api/v1/verifications")).toBeLessThan(urls.indexOf(SUMMARY_PATH));
  });

  it("com a IA desligada ou fora do ar, a tela fica igual, só com a explicação da Lina", async () => {
    stubFetch({
      "/api/v1/registry/current": () => jsonResponse({}, 503),
      "/api/v1/verifications": () => jsonResponse(recognized),
    });  // o pedido de resumo falha (rota não simulada)
    verifyDomain();
    expect(await screen.findByText(STATE_TEXT.RECOGNIZED)).toBeTruthy();
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(document.querySelector(".lina-guide .speech")!.textContent).toContain("Lina:");
    expect(document.querySelector(".ai-summary")).toBeNull();
  });
});
