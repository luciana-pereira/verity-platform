import { fireEvent, render, screen } from "@testing-library/react";
import { type VerificationResponse, verifyIdentifier, verifyMessage } from "../api";
import { MessageResult, ResultCard } from "../components/ResultCard";
import { VerificationPage } from "../pages/VerificationPage";
import { jsonResponse } from "./fixtures";

// Formato real do bloco `identification` de POST /api/v1/verifications (ADR-0028).
const identification = {
  ruleset_version: "correlation-v1",
  notice: "Identificação técnica não equivale a canal oficial nem a segurança.",
  findings: ["IDENTIFIED", "INCONCLUSIVE"],
  domain_identification: "HOLDER_IDENTIFIED",
  institution: "CORROBORATION_UNAVAILABLE",
  holder: { kind: "LEGAL_ENTITY", name: "Google Brasil Internet Ltda", cnpj: "06990590000123" },
  official_matches: [],
  signals: [{ code: "LOOKALIKE_OF_BRAND", rule: "C-06", source: "BRAND_LIST", detail: "Itaú" }],
  completeness: "PARTIAL",
  unavailable_sources: ["OFFICIAL_BASE:CVM_BCB_LOCAL"],
  evidence: [
    { source: "RDAP", source_name: "rdap.registro.br", queried_at: "2026-12-04T12:00:00Z", duration_ms: 120, outcome: "OK", cache_age_s: null },
    { source: "OFFICIAL_BASE", source_name: "CVM_BCB_LOCAL", queried_at: "2026-12-04T12:00:00Z", duration_ms: 1, outcome: "UNAVAILABLE", cache_age_s: null },
  ],
  domain: { host: "www.google.com.br", registrable: "google.com.br", subdomain: true, suffix: "com.br", restricted_category: null },
};
const verdict = {
  state: "NOT_RECOGNIZED", reason_codes: ["NO_MATCH"], registry_version: { trust_epoch: 1, sequence: 4 },
  checked_at: "2026-12-04T12:00:00Z", next_safe_action: "Confirme por um canal oficial.", reference_code: null,
};

function mockFetch(body: unknown) {
  const fn = vi.fn<typeof fetch>(() => Promise.resolve(jsonResponse(body)));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

test("o bloco de identificação aparece separado do veredito do registro", () => {
  render(<ResultCard result={{ ...verdict, identification } as VerificationResponse} title="Site" />);
  expect(screen.getByText("Identificação técnica (evidências dinâmicas)")).toBeTruthy();
  expect(screen.getByText(/não equivale a canal oficial/)).toBeTruthy();
  expect(screen.getByText(/Google Brasil Internet Ltda \(CNPJ 06\.990\.590\/0001-23\)/)).toBeTruthy();
  expect(screen.getByText(/google\.com\.br \(subdomínio www\.google\.com\.br\)/)).toBeTruthy();
  expect(screen.getByText(/Identificado:/)).toBeTruthy();
  expect(screen.getByText(/Inconclusivo ou parcial/)).toBeTruthy();
  expect(screen.getByText(/Domínio parecido com o de uma marca conhecida \(Itaú\)/)).toBeTruthy();
  expect(screen.getByText(/A falta de informação não indica fraude/)).toBeTruthy();
});

// Caso real de produção (titular não divulgado pelo RDAP, fontes completas): só apresentação.
const undisclosed = {
  ...identification,
  findings: ["INCONCLUSIVE"],
  domain_identification: "DOMAIN_ACTIVE_HOLDER_UNDISCLOSED",
  institution: "NOT_APPLICABLE",
  holder: { kind: "UNDISCLOSED", name: null, cnpj: null },
  signals: [],
  completeness: "COMPLETE",
  unavailable_sources: [],
  evidence: [
    { source: "RDAP", source_name: "rdap.verisign.com", queried_at: "2026-12-06T00:50:00Z", duration_ms: 310, outcome: "OK", cache_age_s: null },
    { source: "DNS", source_name: "cloudflare-dns.com", queried_at: "2026-12-06T00:50:00Z", duration_ms: 95, outcome: "OK", cache_age_s: null },
  ],
  domain: { host: "www.exemplo-ativo.com", registrable: "exemplo-ativo.com", subdomain: true, suffix: "com", restricted_category: null, private_suffix: false },
};

test("domínio ativo com titular não divulgado: explica sem sugerir fraude nem erro de consulta", () => {
  render(<ResultCard result={{ ...verdict, identification: undisclosed } as VerificationResponse} title="Site" />);
  const note = screen.getByRole("note", { name: "Domínio ativo — titular não divulgado publicamente" });
  const text = note.textContent ?? "";
  expect(text).toMatch(/respondeu à consulta e confirmou informações sobre o domínio/);
  expect(text).toMatch(/não disponibilizou publicamente os dados do titular/);
  expect(text).toMatch(/ainda não foi comprovada por fontes independentes/);
  expect(text).toMatch(/não indica fraude nem erro na consulta/);
  expect(text).toMatch(/confirme o endereço nos canais oficiais/);
  for (const word of [/golpe/i, /fraudulent/i, /falsific/i, /falhou/i, /erro ao consultar/i, /indisponível/i, /legítim/i, /oficial confirmad/i, /seguro/i]) {
    expect(text).not.toMatch(word);
  }
  // A categoria continua INCONCLUSIVE, com o texto de fontes completas (sem "fonte não respondeu").
  const finding = document.querySelector('[data-finding="INCONCLUSIVE"]')?.textContent ?? "";
  expect(finding).toMatch(/as fontes consultadas responderam/);
  expect(finding).not.toMatch(/não respondeu/);
  expect(document.querySelector('[data-finding="IDENTIFIED"]')).toBeNull();
  expect(screen.getByText("Domínio ativo — titular não divulgado publicamente", { selector: "dd" })).toBeTruthy();
  // Fontes, horários e estados preservados.
  expect(screen.getByText(/rdap\.verisign\.com/)).toBeTruthy();
  expect(screen.getByText(/cloudflare-dns\.com/)).toBeTruthy();
  const body = document.body.textContent ?? "";
  expect(body).toMatch(/\(rdap\.verisign\.com\): respondeu/);
  expect(body).toMatch(/\(cloudflare-dns\.com\): respondeu/);
  expect(body.match(/06\/12\/2026/g)?.length).toBeGreaterThanOrEqual(2);
  expect(screen.queryByText(/Análise parcial/)).toBeNull();
});

test("a explicação de titular não divulgado só aparece nesse caso", () => {
  render(<ResultCard result={{ ...verdict, identification } as VerificationResponse} title="Site" />);
  expect(screen.queryByRole("note", { name: /titular não divulgado/ })).toBeNull();
});

test("inconclusivo com fonte sem resposta mantém o texto de análise parcial", () => {
  const partial = { ...undisclosed, completeness: "PARTIAL", unavailable_sources: ["DNS:cloudflare-dns.com"],
    evidence: [undisclosed.evidence[0], { ...undisclosed.evidence[1], outcome: "UNAVAILABLE" }] };
  render(<ResultCard result={{ ...verdict, identification: partial } as VerificationResponse} title="Site" />);
  expect(document.querySelector('[data-finding="INCONCLUSIVE"]')?.textContent).toMatch(/alguma fonte não respondeu/);
  expect(screen.getByText(/Análise parcial/)).toBeTruthy();
});

test("sem o bloco, o cartão continua igual (recurso desligado)", () => {
  render(<ResultCard result={verdict as VerificationResponse} title="Site" />);
  expect(screen.queryByText(/Identificação técnica/)).toBeNull();
});

test("bloco fora do contrato é descartado e o veredito continua valendo", async () => {
  mockFetch({ ...verdict, identification: { findings: "IDENTIFIED" } });
  const result = await verifyIdentifier("URL_ORIGIN", "https://www.google.com.br/");
  expect(result.state).toBe("NOT_RECOGNIZED");
  expect(result.identification).toBeUndefined();
});

test("itens da mensagem mantêm o bloco válido", async () => {
  mockFetch({ items: [{ ...verdict, input_type: "URL_ORIGIN", value_normalized: "https://www.google.com.br", start: 0, end: 10, identification }],
    notices: [], state: null, checked_at: "x", next_safe_action: "Confirme." });
  const result = await verifyMessage("https://www.google.com.br");
  expect(result.items[0]?.identification?.domain_identification).toBe("HOLDER_IDENTIFIED");
});

test("carteira envia a rede escolhida; os outros tipos não enviam chain_id", async () => {
  const fetchMock = mockFetch({ ...verdict, state: "UNABLE_TO_CONFIRM", reason_codes: ["INPUT_TYPE_NOT_SUPPORTED"] });
  await verifyIdentifier("WALLET", "0x" + "ab".repeat(20), 137);
  await verifyIdentifier("DOMAIN", "google.com.br", 137);
  const calls = fetchMock.mock.calls as unknown as [string, RequestInit][];
  expect(JSON.parse(String(calls[0]![1].body))).toEqual({ input_type: "WALLET", value: "0x" + "ab".repeat(20), chain_id: 137 });
  expect(JSON.parse(String(calls[1]![1].body))).toEqual({ input_type: "DOMAIN", value: "google.com.br" });
});

test("a tela oferece carteira com seletor de rede", () => {
  render(<VerificationPage />);
  fireEvent.click(screen.getByRole("radio", { name: /Instituição/ }));
  fireEvent.change(screen.getByLabelText("Tipo de identificador"), { target: { value: "WALLET" } });
  const network = screen.getByLabelText("Rede da carteira") as HTMLSelectElement;
  expect(Array.from(network.options).map((o) => o.value)).toEqual(["1", "137", "8453"]);
});

test("mensagem sem rede escolhida envia só o texto; com rede, envia chain_id", async () => {
  const fetchMock = mockFetch({ items: [], notices: ["NO_IDENTIFIER_FOUND"], state: "UNABLE_TO_CONFIRM", checked_at: "x", next_safe_action: "Confirme." });
  await verifyMessage("texto");
  await verifyMessage("texto", 8453);
  const calls = fetchMock.mock.calls as unknown as [string, RequestInit][];
  expect(JSON.parse(String(calls[0]![1].body))).toEqual({ text: "texto" });
  expect(JSON.parse(String(calls[1]![1].body))).toEqual({ text: "texto", chain_id: 8453 });
});

test("a tela de mensagem oferece rede opcional, sem rede por padrão", () => {
  render(<VerificationPage />);
  const network = screen.getByLabelText(/Rede das carteiras citadas na mensagem/) as HTMLSelectElement;
  expect(network.value).toBe("");
  expect(Array.from(network.options).map((o) => o.value)).toEqual(["", "1", "137", "8453"]);
});

test("carteira da mensagem sem rede mostra a limitação, sem bloco de identificação", () => {
  const wallet = { ...verdict, state: "UNABLE_TO_CONFIRM", reason_codes: ["INPUT_TYPE_NOT_SUPPORTED"], input_type: "WALLET",
    value_normalized: "0x" + "ab".repeat(20), start: 0, end: 42, evidence_limitation: "WALLET_NETWORK_NOT_SELECTED" };
  render(<MessageResult result={{ items: [wallet], notices: [], state: null, checked_at: "2026-12-04T12:00:00Z", next_safe_action: "Confirme." } as never} />);
  expect(screen.getByText(/Nenhuma rede foi consultada para esta carteira/)).toBeTruthy();
  expect(screen.queryByText(/Identificação técnica/)).toBeNull();
});

test("correspondência na base oficial mostra a atribuição ODbL e a fonte", () => {
  const match = { dataset: "cvm-intermed", legal_name: "Exemplo S.A.", institution_type: "BANCO",
    provenance: { publisher: "Comissão de Valores Mobiliários (CVM)", title: "Participantes Intermediários: Informação Cadastral",
      url: "https://dados.cvm.gov.br/dataset/intermed-cad", license: "ODbL-1.0", license_url: "https://opendatacommons.org/licenses/odbl/1-0/",
      attribution: "Contém informações de Participantes Intermediários: Informação Cadastral (Comissão de Valores Mobiliários (CVM)), disponibilizadas sob a Open Database License (ODbL) 1.0." } };
  render(<ResultCard result={{ ...verdict, identification: { ...identification, official_matches: [match] } } as VerificationResponse} title="Site" />);
  expect(screen.getByText(/Base oficial: fonte e licença/)).toBeTruthy();
  expect(screen.getByText(/disponibilizadas sob a Open Database License/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Conjunto de dados" }).getAttribute("href")).toBe("https://dados.cvm.gov.br/dataset/intermed-cad");
  expect(screen.getByRole("link", { name: /Licença ODbL-1.0/ }).getAttribute("href")).toBe("https://opendatacommons.org/licenses/odbl/1-0/");
});

test("a correspondência distingue a fonte original da base derivada da VERITY e aponta o pacote", () => {
  const derived = { name: "Base derivada regulatória da VERITY (CVM/BCB)", license: "ODbL-1.0", license_url: "https://opendatacommons.org/licenses/odbl/1-0/",
    manifest_url: "/api/v1/regulatory/derived-database", package_url: "/api/v1/regulatory/derived-database/package.zip",
    notice: "Resultado obtido da base derivada da VERITY, disponibilizada sob a Open Database License (ODbL) 1.0." };
  const match = { dataset: "cvm-intermed", legal_name: "Exemplo S.A.", institution_type: "BANCO", derived_database: derived,
    provenance: { publisher: "CVM", title: "Participantes", url: "https://dados.cvm.gov.br/dataset/intermed-cad", license: "ODbL-1.0",
      license_url: "https://opendatacommons.org/licenses/odbl/1-0/", attribution: "Contém informações de Participantes (CVM)." } };
  render(<ResultCard result={{ ...verdict, identification: { ...identification, official_matches: [match] } } as VerificationResponse} title="Site" />);
  expect(screen.getByText(/Fonte original: Contém informações de Participantes/)).toBeTruthy();
  expect(screen.getByText(/Base derivada da VERITY:/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Manifesto da base derivada" }).getAttribute("href")).toBe("/api/v1/regulatory/derived-database");
  const zip = screen.getByRole("link", { name: "Baixar pacote ODbL (ZIP)" });
  expect(zip.getAttribute("href")).toBe("/api/v1/regulatory/derived-database/package.zip");
  expect(zip.hasAttribute("download")).toBe(true);
});

test("endereço da base derivada fora da API da VERITY não vira link", () => {
  const match = { dataset: "cvm-intermed", legal_name: "Exemplo S.A.", institution_type: "BANCO",
    derived_database: { name: "x", license: "ODbL-1.0", license_url: "x", manifest_url: "javascript:alert(1)", package_url: "https://outro.example/p.zip", notice: "n" },
    provenance: { publisher: "CVM", title: "P", url: "https://dados.cvm.gov.br/dataset/intermed-cad", license: "ODbL-1.0",
      license_url: "https://opendatacommons.org/licenses/odbl/1-0/", attribution: "Contém informações." } };
  render(<ResultCard result={{ ...verdict, identification: { ...identification, official_matches: [match] } } as VerificationResponse} title="Site" />);
  expect(screen.queryByRole("link", { name: "Manifesto da base derivada" })).toBeNull();
  expect(screen.queryByRole("link", { name: /Baixar pacote/ })).toBeNull();
});
