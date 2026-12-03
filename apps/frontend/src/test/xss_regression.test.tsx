// Regressão de LAB-002 (lab/findings/LAB-002.md): XSS persistente no Juice Shop, reproduzido
// armazenando um payload de markup num campo de texto (comment) e devolvendo-o intacto para
// ser renderizado como HTML. A VERITY não persiste texto do usuário (SQ-02), mas renderiza
// campos vindos da API em vários lugares (título da verificação, valor normalizado de um
// identificador, valor e rótulo de canal vinculado a um código). Este teste prova a defesa
// equivalente já aplicada: o React escapa todo texto inserido via JSX (sem
// dangerouslySetInnerHTML em nenhum componente), então o mesmo payload que compromete o Juice
// Shop nunca se torna um elemento executável na VERITY.
import { render, screen } from "@testing-library/react";
import { ResultCard } from "../components/ResultCard";
import { codeRecognized, recognized } from "./fixtures";

// O mesmo payload documentado na "Pwning OWASP Juice Shop" guide, usado em LAB-002.
const XSS_PAYLOAD = "<<a>script>alert(`xss`)<</a>/script>";

afterEach(() => {
  // Qualquer execução real do payload chamaria isto; falhar alto se acontecesse.
  vi.restoreAllMocks();
});

test("um valor de título com o payload de LAB-002 nunca se torna um <script> no DOM", () => {
  const alertSpy = vi.spyOn(window, "alert").mockImplementation(() => {});
  render(<ResultCard result={recognized} title={XSS_PAYLOAD} />);

  // O texto aparece como TEXTO (React escapa por padrão); não existe um nó <script> real.
  const heading = screen.getByRole("heading", { level: 3 });
  expect(heading.textContent).toBe(XSS_PAYLOAD);
  expect(heading.querySelector("script")).toBeNull();
  expect(document.querySelectorAll("script").length).toBe(0);
  expect(alertSpy).not.toHaveBeenCalled();
});

test("o valor e o rótulo de um canal vinculado ao código também são escapados", () => {
  const withPayload = {
    ...codeRecognized,
    reference_code: {
      ...codeRecognized.reference_code!,
      bound_channels: [
        { channel_type: "EMAIL", value: XSS_PAYLOAD, display_label: XSS_PAYLOAD,
         state: "RECOGNIZED" as const, reason_code: "EXACT_MATCH" },
      ],
    },
  };
  const { container } = render(<ResultCard result={withPayload} title="Código de referência" />);

  // Não usar getAllByText(XSS_PAYLOAD) aqui: se o payload fosse inserido como HTML (a falha que
  // este teste precisa detectar), o navegador parseia a tag <a> aninhada do payload e QUEBRA o
  // texto em pedaços (nenhum nó teria o texto completo), e getAllByText não encontraria nada —
  // o teste passaria "sem testar nada" (achado na revisão de 2026-12-01, prova em
  // ~/recovery/scripts/270-investigate-a7.sh e 271-why-test2.sh, fora deste repositório).
  // Em vez disso, lê os nós pelo seletor estrutural e confere o conteúdo bruto diretamente.
  const value = container.querySelector(".bound-list .bound-value");
  const label = container.querySelector(".bound-list .muted");
  expect(value).not.toBeNull();
  expect(label).not.toBeNull();
  expect(value!.textContent).toBe(XSS_PAYLOAD);
  expect(label!.textContent).toBe(XSS_PAYLOAD);
  // O ponto central do achado: nenhuma tag do payload foi parseada como elemento real.
  expect(value!.children.length).toBe(0);
  expect(label!.children.length).toBe(0);
  expect(document.querySelectorAll("script, iframe, a").length).toBe(0);
});

test("nenhum componente usa dangerouslySetInnerHTML (a defesa não depende de sanitizar texto)", async () => {
  // Importa os módulos de componentes já carregados pelo bundler de teste e inspeciona o
  // código-fonte deles em runtime, sem precisar de acesso ao sistema de arquivos no teste.
  const modules = await Promise.all([
    import("../components/ResultCard"),
    import("../components/Lina"),
    import("../components/Logo"),
    import("../components/PhishingAnalysisPanel"),
    import("../layout/Sidebar"),
    import("../layout/Header"),
  ]);
  for (const mod of modules) {
    for (const exported of Object.values(mod)) {
      if (typeof exported === "function") {
        expect(exported.toString()).not.toContain("dangerouslySetInnerHTML");
      }
    }
  }
});
