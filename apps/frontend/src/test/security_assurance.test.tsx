import { render, screen, waitFor } from "@testing-library/react";
import { fetchFindings, type FindingsResponse } from "../features/security-assurance/api";
import { SecurityAssurance } from "../features/security-assurance/SecurityAssurance";
import { jsonResponse } from "./fixtures";

// Formato real de GET /api/v1/security-assurance/findings (amostra reduzida, com os campos
// que a tela exige: CWE, ASVS, status, severidade e seções de texto).
const sample: FindingsResponse = {
  lab_status: "ACTIVE",
  findings: [
    {
      finding_id: "LAB-001",
      title: "Bypass de autenticação por SQL injection no login",
      origin: "LAB",
      status: "VERIFIED",
      severity: "CRITICAL (qualitativa; impacto: autenticação sem credencial válida)",
      cwe: "CWE-89",
      asvs_refs: ["V1.2.4"],
      sections: [
        { heading: "Impacto demonstrado", body: "O servidor autentica sem senha válida." },
        { heading: "Evidência", body: "19 de 19 testes PASSED." },
      ],
    },
  ],
};

function mockFetch(response: Response | Error) {
  const fn = vi.fn<typeof fetch>();
  if (response instanceof Error) fn.mockRejectedValue(response);
  else fn.mockResolvedValue(response);
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

test("fetchFindings consulta a rota pública, na mesma origem", async () => {
  const fetchMock = mockFetch(jsonResponse(sample));
  await fetchFindings();
  const [url, init] = fetchMock.mock.calls[0]!;
  expect(url).toBe("/api/v1/security-assurance/findings");
  expect(init?.credentials).toBe("same-origin");
});

test("uma resposta fora do contrato nunca é tratada como achado real", async () => {
  expect(await fetchFindings().then(async () => {
    mockFetch(jsonResponse({ findings: "não é uma lista" }));
    return fetchFindings();
  })).toEqual({ lab_status: "UNKNOWN", findings: [] });
});

test("falha de rede nunca lança, e a tela não quebra: mostra a mensagem de vazio", async () => {
  mockFetch(new TypeError("offline"));
  render(<SecurityAssurance />);
  await waitFor(() => expect(screen.getByText(/Nenhum achado disponível/)).toBeTruthy());
});

test("exibe CWE, ASVS, status, severidade e as seções do achado real, sem inventar nada", async () => {
  mockFetch(jsonResponse(sample));
  render(<SecurityAssurance />);
  const card = await screen.findByRole("article", { name: "Achado LAB-001" });
  expect(card.textContent).toContain("LAB-001");
  expect(card.textContent).toContain("Bypass de autenticação por SQL injection no login");
  expect(card.textContent).toContain("CWE-89");
  expect(card.textContent).toContain("V1.2.4");
  expect(card.textContent).toContain("Verificado");
  expect(card.querySelector('a[href*="cwe.mitre.org/data/definitions/89"]')).not.toBeNull();
  expect(screen.getByText("Impacto demonstrado")).toBeTruthy();
  expect(screen.getByText("O servidor autentica sem senha válida.")).toBeTruthy();
  expect(screen.getByText("19 de 19 testes PASSED.")).toBeTruthy();
});

test("a nota de catálogo de referência aparece e nunca declara conformidade", async () => {
  mockFetch(jsonResponse(sample));
  render(<SecurityAssurance />);
  await screen.findByRole("article", { name: "Achado LAB-001" });
  expect(screen.getByText(/catálogo de referência/)).toBeTruthy();
  expect(document.body.textContent?.toLowerCase()).not.toContain("conformidade integral com o asvs confirmada");
});
