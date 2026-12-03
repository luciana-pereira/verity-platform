import { render, screen, within } from "@testing-library/react";
import type { MessageResponse, PhishingAnalysis } from "../api";
import { MessageResult } from "../components/ResultCard";
import { message } from "./fixtures";

const analysis: PhishingAnalysis = {
  rules_version: "phishing-rules-1.0.0",
  brands_version: "brands-2026-12-03",
  heuristic: true,
  indicators: [
    { code: "URGENCY_THREAT", level: "ATTENTION", occurrences: 2, spans: [[0, 7]], justification: "Justificativa de urgência vinda do backend." },
    { code: "CALL_TO_ACTION", level: "INFO", occurrences: 1, spans: [[8, 14]], justification: "Justificativa de ação vinda do backend." },
  ],
  links: [
    {
      start: 20, end: 45, host: "itau-seguro.example", obfuscated: false, registry_state: "NOT_RECOGNIZED",
      signals: ["BRAND_IN_DOMAIN"], justification: "Justificativa do link vinda do backend.",
    },
    {
      start: 50, end: 66, host: "banco.example", obfuscated: true, registry_state: null,
      signals: ["OBFUSCATED_LINK"], justification: "Link disfarçado.",
    },
  ],
  correlation: "CONVERGING_INDICATORS",
  summary: "Resumo da análise vindo do backend.",
  limitations: ["Limitação A do backend.", "Limitação B do backend."],
};

const withAnalysis: MessageResponse = { ...message, analysis };

test("mostra resumo, indícios, links e limitações da análise heurística", () => {
  render(<MessageResult result={withAnalysis} />);
  const panel = screen.getByRole("region", { name: "Análise heurística de phishing" });
  expect(within(panel).getByText("Resumo da análise vindo do backend.")).toBeTruthy();
  expect(within(panel).getByText("Urgência ou ameaça de bloqueio")).toBeTruthy();
  expect(within(panel).getByText(/2 vezes/)).toBeTruthy();
  expect(within(panel).getByText("Justificativa de urgência vinda do backend.")).toBeTruthy();
  expect(within(panel).getByText("itau-seguro.example")).toBeTruthy();
  expect(within(panel).getByText(/Não consta do registro/)).toBeTruthy();
  expect(within(panel).getByText(/não conferido no registro/)).toBeTruthy();
  expect(within(panel).getByText("Limitação A do backend.")).toBeTruthy();
});

test("endereços da mensagem aparecem só como texto, nunca como link clicável", () => {
  render(<MessageResult result={withAnalysis} />);
  const panel = screen.getByRole("region", { name: "Análise heurística de phishing" });
  expect(panel.querySelector("a")).toBeNull();
});

test("a análise não altera os estados exibidos para os itens", () => {
  const { rerender } = render(<MessageResult result={message} />);
  const before = screen.getAllByText(/Reconhecido|Não reconhecido|Não foi possível confirmar/).length;
  rerender(<MessageResult result={withAnalysis} />);
  const panel = screen.getByRole("region", { name: "Análise heurística de phishing" });
  const outside = screen.getAllByText(/Reconhecido|Não reconhecido|Não foi possível confirmar/)
    .filter((node) => !panel.contains(node));
  expect(outside.length).toBe(before);
});

test("sem análise, nada é exibido", () => {
  render(<MessageResult result={message} />);
  expect(screen.queryByRole("region", { name: "Análise heurística de phishing" })).toBeNull();
});

test("os textos da análise não usam as palavras vetadas", () => {
  render(<MessageResult result={withAnalysis} />);
  const panel = screen.getByRole("region", { name: "Análise heurística de phishing" });
  expect(panel.textContent ?? "").not.toMatch(/golpe|fraude|falso/i);
});