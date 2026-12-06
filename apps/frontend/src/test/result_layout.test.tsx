// Organização visual do resultado: cabeçalho, conclusão, evidências, explicação do titular,
// sinais da mensagem e detalhes técnicos recolhidos. Só apresentação: os estados, motivos e
// evidências vêm da API sem alteração.
import { render, screen, within } from "@testing-library/react";
import type { MessageResponse, PhishingAnalysis, VerificationResponse } from "../api";
import { MessageResult, ResultCard } from "../components/ResultCard";
import { STATE_TEXT } from "../content";
import { message } from "./fixtures";

const verdict = {
  state: "NOT_RECOGNIZED", reason_codes: ["NO_MATCH"], registry_version: { trust_epoch: 1, sequence: 7 },
  checked_at: "2026-12-06T02:00:00Z", next_safe_action: "Confirme por um canal oficial obtido de forma independente.", reference_code: null,
} as const;

const rdapOk = { source: "RDAP", source_name: "rdap.verisign.com", queried_at: "2026-12-06T02:00:00Z", duration_ms: 300, outcome: "OK", cache_age_s: null };
const dnsOk = { source: "DNS", source_name: "cloudflare-dns.com", queried_at: "2026-12-06T02:00:00Z", duration_ms: 80, outcome: "OK", cache_age_s: null,
  dns: { resolves: true, nameserver_count: 4, has_mx: true, has_spf: true, has_dmarc: true } };
const official = { source: "OFFICIAL_BASE", source_name: "CVM_BCB_LOCAL", queried_at: "2026-12-06T02:00:00Z", duration_ms: 0, outcome: "DISABLED", cache_age_s: null };

const undisclosed = {
  ruleset_version: "correlation-v1", notice: "Identificação técnica não equivale a canal oficial nem a segurança.",
  findings: ["INCONCLUSIVE"], domain_identification: "DOMAIN_ACTIVE_HOLDER_UNDISCLOSED", institution: "NOT_APPLICABLE",
  holder: { kind: "UNDISCLOSED", name: null, cnpj: null }, signals: [], completeness: "COMPLETE", unavailable_sources: [],
  evidence: [rdapOk, dnsOk, official],
  domain: { host: "www.exemplo-ativo.com", registrable: "exemplo-ativo.com", subdomain: true, suffix: "com", restricted_category: null, private_suffix: false },
};

const card = (identification?: unknown, extra: Record<string, unknown> = {}) =>
  ({ ...verdict, ...(identification ? { identification } : {}), ...extra }) as unknown as VerificationResponse;

test("ordem do cartão: cabeçalho, conclusão, evidências, explicação do titular e detalhes recolhidos", () => {
  const { container } = render(<ResultCard result={card(undisclosed)} kind="Domínio" title="www.exemplo-ativo.com" />);
  const article = screen.getByRole("article", { name: "Resultado: Não reconhecido" });
  const header = article.querySelector("header")!;
  expect(within(header).getByText("Resultado da verificação")).toBeTruthy();
  expect(within(header).getByText("Domínio")).toBeTruthy();
  expect(within(header).getByRole("heading", { level: 3 }).textContent).toBe("www.exemplo-ativo.com");
  expect(within(header).getByText("Não reconhecido")).toBeTruthy();
  const conclusion = screen.getByRole("region", { name: "Conclusão" });
  expect(within(conclusion).getByText(STATE_TEXT.NOT_RECOGNIZED)).toBeTruthy();
  expect(within(conclusion).getByText(/Nenhuma correspondência/)).toBeTruthy();
  expect(within(conclusion).getByText(verdict.next_safe_action)).toBeTruthy();
  // Ordem no DOM: conclusão antes da identificação, que vem antes dos detalhes.
  const order = ["header", '[aria-label="Conclusão"]', '[aria-label="Identificação técnica"]', "details.result-details"]
    .map((selector) => container.querySelector(selector)!);
  for (let i = 1; i < order.length; i += 1) {
    expect(order[i - 1]!.compareDocumentPosition(order[i]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  }
  // A explicação do titular aparece uma única vez.
  expect(screen.getAllByRole("note", { name: /titular não divulgado/ })).toHaveLength(1);
  // Detalhes técnicos recolhidos, mas presentes: fontes, horários, versão do registro.
  const details = container.querySelector("details.result-details") as HTMLDetailsElement;
  expect(details.open).toBe(false);
  expect(within(details).getByText("Detalhes técnicos").tagName).toBe("SUMMARY");
  expect(within(details).getByText("época 1 · sequência 7")).toBeTruthy();
  expect(details.textContent).toMatch(/\(rdap\.verisign\.com\): respondeu/);
  expect(details.textContent).toMatch(/correlation-v1/);
});

test("cada evidência tem nome da fonte, resultado e disponibilidade", () => {
  render(<ResultCard result={card(undisclosed)} kind="Domínio" title="exemplo-ativo.com" />);
  const grid = document.querySelector(".evidence-grid")!;
  const rdap = grid.querySelector('[data-evidence-source="RDAP"]')!;
  expect(within(rdap as HTMLElement).getByText("Registro de domínios (RDAP)")).toBeTruthy();
  expect(within(rdap as HTMLElement).getByText("Consulta concluída")).toBeTruthy();
  expect(within(rdap as HTMLElement).getByText("Disponível")).toBeTruthy();
  const dns = grid.querySelector('[data-evidence-source="DNS"]') as HTMLElement;
  expect(within(dns).getByText("O domínio responde no DNS.")).toBeTruthy();
  const base = grid.querySelector('[data-evidence-source="OFFICIAL_BASE"]') as HTMLElement;
  expect(within(base).getByText("Desligada")).toBeTruthy();
  expect(within(grid.querySelector('[data-evidence-source="HOLDER"]') as HTMLElement).getByText(/titular não divulgado publicamente/)).toBeTruthy();
  expect(grid.querySelector('[data-evidence-source="INSTITUTION"]')).toBeTruthy();
});

test("fonte indisponível não é apresentada como ausência de registro", () => {
  const down = { ...undisclosed, completeness: "PARTIAL", unavailable_sources: ["DNS:cloudflare-dns.com"], findings: ["INCONCLUSIVE"],
    domain_identification: "DOMAIN_NOT_FOUND",
    evidence: [{ ...rdapOk, outcome: "NOT_FOUND" }, { ...dnsOk, outcome: "UNAVAILABLE", dns: undefined }, official] };
  render(<ResultCard result={card(down)} kind="Domínio" title="exemplo-ativo.com" />);
  const rdap = document.querySelector('[data-evidence-source="RDAP"]') as HTMLElement;
  const dns = document.querySelector('[data-evidence-source="DNS"]') as HTMLElement;
  expect(within(rdap).getByText("Consulta concluída: sem registro")).toBeTruthy();
  expect(within(rdap).getByText("Disponível")).toBeTruthy();
  expect(within(dns).getByText("Sem resposta")).toBeTruthy();
  expect(within(dns).getByText("Indisponível")).toBeTruthy();
  expect(within(dns).getByText("A falta de resposta não indica que o registro não exista.")).toBeTruthy();
  expect(dns.textContent).not.toMatch(/sem registro/);
  expect(screen.getByText(/Análise parcial/)).toBeTruthy();
  expect(document.querySelector('[data-finding="INCONCLUSIVE"]')?.textContent).toMatch(/alguma fonte não respondeu/);
});

const mailItem = (identification: unknown) => ({
  ...verdict, input_type: "EMAIL", value_normalized: "contato@provedor-exemplo.com", start: 0, end: 20, identification,
});
const asMessage = (items: unknown[], analysis?: PhishingAnalysis) =>
  ({ items, notices: [], state: null, checked_at: "2026-12-06T02:00:00Z", next_safe_action: "Confirme.", ...(analysis ? { analysis } : {}) }) as unknown as MessageResponse;

test("e-mail com MX, SPF e DMARC: a seção de e-mail fica junto das evidências", () => {
  render(<MessageResult result={asMessage([mailItem(undisclosed)])} />);
  const section = screen.getByRole("region", { name: "Este endereço de e-mail" });
  expect(within(section).getByText("Recebimento (MX)")).toBeTruthy();
  expect(within(section).getAllByText("Publicado.")).toHaveLength(2); // SPF e DMARC
  expect(within(section).getByText(/^Não verificada\./)).toBeTruthy();
  const panel = screen.getByRole("region", { name: "Identificação técnica" });
  expect(panel.contains(section)).toBe(true);
  expect(document.querySelector("[data-email-no-match]")).toBeTruthy();
});

test("e-mail sem resposta do DNS: nada se conclui sobre MX, SPF e DMARC", () => {
  const down = { ...undisclosed, completeness: "PARTIAL", unavailable_sources: ["DNS:cloudflare-dns.com"],
    evidence: [rdapOk, { ...dnsOk, outcome: "UNAVAILABLE", dns: undefined }] };
  render(<MessageResult result={asMessage([mailItem(down)])} />);
  const section = screen.getByRole("region", { name: "Este endereço de e-mail" });
  expect(within(section).getAllByText(/^Não consultado agora/)).toHaveLength(3);
  expect(section.textContent).not.toMatch(/Publicado|Não publicado/);
});

test("identificador ausente do registro assinado: NO_MATCH na conclusão, sem bloco de identificação", () => {
  render(<ResultCard result={card()} kind="Site" title="https://exemplo.example" />);
  const conclusion = screen.getByRole("region", { name: "Conclusão" });
  expect(within(conclusion).getByText(STATE_TEXT.NOT_RECOGNIZED)).toBeTruthy();
  expect(conclusion.querySelector('[data-reason="NO_MATCH"]')).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Identificação técnica" })).toBeNull();
  expect(document.querySelector("details.result-details")).toBeTruthy();
});

test("mensagem com vários identificadores: cada um com tipo, identificador e estado próprios", () => {
  const site = { ...verdict, input_type: "URL_ORIGIN", value_normalized: "https://exemplo.example", start: 30, end: 53 };
  const phone = { ...verdict, state: "RECOGNIZED", reason_codes: ["EXACT_MATCH"], input_type: "PHONE_TEST", value_normalized: "+5511999990000", start: 60, end: 74 };
  const wallet = { ...verdict, state: "UNABLE_TO_CONFIRM", reason_codes: ["INPUT_TYPE_NOT_SUPPORTED"], input_type: "WALLET",
    value_normalized: "0x" + "ab".repeat(20), start: 80, end: 122, evidence_limitation: "WALLET_NETWORK_NOT_SELECTED" };
  render(<MessageResult result={asMessage([mailItem(undisclosed), site, phone, wallet])} />);
  expect(screen.getByRole("heading", { level: 3, name: "Identificadores encontrados na mensagem: 4" })).toBeTruthy();
  const list = screen.getByRole("region", { name: "Identificadores da mensagem" });
  const cards = within(list).getAllByRole("article");
  expect(cards).toHaveLength(4);
  expect(cards.map((c) => c.querySelector(".result-kind")?.textContent)).toEqual(["E-mail", "Site", "Telefone (teste)", "Carteira"]);
  expect(cards.map((c) => c.querySelector("h3")?.textContent)).toEqual(
    ["contato@provedor-exemplo.com", "https://exemplo.example", "+5511999990000", "0x" + "ab".repeat(20)]);
  expect(cards.map((c) => c.getAttribute("aria-label"))).toEqual(
    ["Resultado: Não reconhecido", "Resultado: Não reconhecido", "Resultado: Reconhecido no registro", "Resultado: Não foi possível confirmar"]);
  expect(document.querySelector('[data-limitation="WALLET_NETWORK_NOT_SELECTED"]')).toBeTruthy();
});

test("sinais da mensagem: seção própria, com título, relevância em texto e explicação", () => {
  const analysis: PhishingAnalysis = {
    rules_version: "r1", brands_version: "b1", heuristic: true,
    indicators: [
      { code: "URGENCY_THREAT", level: "ATTENTION", occurrences: 2, spans: [[0, 5]], justification: "Pede ação imediata." },
      { code: "CREDENTIAL_REQUEST", level: "ATTENTION", occurrences: 1, spans: [[6, 9]], justification: "Pede senha ou código." },
      { code: "CALL_TO_ACTION", level: "INFO", occurrences: 1, spans: [[10, 14]], justification: "Pede para clicar." },
    ],
    links: [{ start: 20, end: 40, host: "nao-confirmado.example", obfuscated: false, registry_state: null, signals: ["SHORTENED_LINK"], justification: "Link não conferido." }],
    correlation: "CONVERGING_INDICATORS", summary: "Resumo do backend.", limitations: ["Limitação do backend."],
  };
  render(<MessageResult result={{ ...message, analysis }} />);
  const panel = screen.getByRole("region", { name: "Análise heurística de phishing" });
  expect(within(panel).getByRole("heading", { name: "Sinais identificados na mensagem" })).toBeTruthy();
  const cards = panel.querySelectorAll(".signal-card[data-indicator]");
  expect(cards).toHaveLength(3);
  const urgency = panel.querySelector('[data-indicator="URGENCY_THREAT"]') as HTMLElement;
  expect(within(urgency).getByText("Urgência ou ameaça de bloqueio")).toBeTruthy();
  expect(within(urgency).getByText("Atenção")).toBeTruthy();
  expect(within(urgency).getByText("(2 vezes)")).toBeTruthy();
  expect(within(urgency).getByText("Pede ação imediata.")).toBeTruthy();
  expect(within(panel.querySelector('[data-indicator="CALL_TO_ACTION"]') as HTMLElement).getByText("Informativo")).toBeTruthy();
  const link = panel.querySelector('[data-link-host="nao-confirmado.example"]') as HTMLElement;
  expect(within(link).getByText(/não conferido no registro/)).toBeTruthy();
  expect(link.querySelector("a")).toBeNull();
  expect(panel.textContent ?? "").not.toMatch(/golpe|fraude|falso/i);
});

test("layout responsivo: identificadores longos e todas as evidências aparecem completos", () => {
  // O CSS (quebra com overflow-wrap e grades com minmax(min(100%, …))) não é carregado pelo
  // ambiente de testes; aqui se confere que nada é truncado nem omitido e que os elementos
  // usam as classes das regras responsivas de styles.css.
  const long = "https://" + "subdominio-muito-longo.".repeat(12) + "exemplo.example/caminho";
  const { container } = render(<ResultCard result={card(undisclosed)} kind="Site" title={long} />);
  const heading = screen.getByRole("heading", { level: 3 });
  expect(heading.textContent).toBe(long); // nada truncado
  expect(heading.classList.contains("result-identifier")).toBe(true);
  const grid = container.querySelector("dl.evidence-grid")!;
  expect(grid.querySelectorAll(".evidence-card")).toHaveLength(undisclosed.evidence.length + 2); // fontes + titular + base
  for (const card of grid.querySelectorAll(".evidence-card")) {
    expect(card.querySelector("dt")?.textContent).toBeTruthy();
    expect(card.querySelector("dd")?.textContent).toBeTruthy();
  }
  // Conteúdo recolhido continua no documento e acessível por teclado (summary nativo).
  const summary = container.querySelector("details.result-details > summary")!;
  expect(summary.textContent).toBe("Detalhes técnicos");
  expect(container.querySelector("details.result-details")!.textContent).toMatch(/\(cloudflare-dns\.com\)/);
});
