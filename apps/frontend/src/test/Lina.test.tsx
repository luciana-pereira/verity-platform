import { render } from "@testing-library/react";
import sources from "../assets/lina/SOURCES.md?raw";
import { LINA_POSES, Lina, linaSource } from "../components/Lina";
import { linaGuide } from "../linaContext";

const inlined = import.meta.glob<string>("../assets/lina/*.png", { eager: true, query: "?inline", import: "default" });

async function sha256Hex(bytes: Uint8Array<ArrayBuffer>): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

test("as 10 poses usam os arquivos originais, byte a byte, com transparência", async () => {
  expect(LINA_POSES).toHaveLength(10);
  for (const pose of LINA_POSES) {
    const file = `lina-${pose}.png`;
    const dataUrl = inlined[`../assets/lina/${file}`];
    expect(dataUrl, file).toMatch(/^data:image\/png;base64,/);
    const bytes = Uint8Array.from(atob(dataUrl!.split(",")[1]!), (c) => c.charCodeAt(0));
    expect(String.fromCharCode(...bytes.subarray(1, 4))).toBe("PNG");
    expect(bytes[25]).toBe(6); // tipo de cor 6: RGBA, fundo transparente preservado
    expect(sources).toContain(`| \`${file}\` |`);
    expect(sources).toContain(await sha256Hex(bytes));
    expect(linaSource(pose)).toContain(file);
  }
});

test("a imagem mantém a proporção original", () => {
  const img = render(<Lina pose="ola" width={200} />).container.querySelector("img")!;
  expect(img.getAttribute("width")).toBe("200");
  expect(img.getAttribute("height")).toBe("300"); // 1024x1536
  const face = render(<Lina pose="rosto" width={56} />).container.querySelector("img")!;
  expect(face.getAttribute("height")).toBe("56"); // 1254x1254
});

test("a pose segue o contexto e nunca usa comemoração para resultado", () => {
  expect(linaGuide({ kind: "welcome" }).pose).toBe("ola");
  expect(linaGuide({ kind: "loading" }).pose).toBe("pensando");
  expect(linaGuide({ kind: "result", state: "RECOGNIZED", reasons: ["EXACT_MATCH"] }).pose).toBe("explicando");
  expect(linaGuide({ kind: "result", state: "NOT_RECOGNIZED", reasons: ["NO_MATCH"] }).pose).toBe("alerta");
  expect(linaGuide({ kind: "result", state: "NOT_RECOGNIZED", reasons: ["LOOKALIKE_SUSPECTED"] }).pose).toBe("alerta");
  expect(linaGuide({ kind: "result", state: "UNABLE_TO_CONFIRM", reasons: [] }).pose).toBe("comparando");
  expect(linaGuide({ kind: "unavailable" }).pose).toBe("comparando");
  expect(linaGuide({ kind: "message", state: null, reasons: ["EXACT_MATCH"] }).pose).toBe("prancheta");
  for (const state of ["RECOGNIZED", "NOT_RECOGNIZED", "UNABLE_TO_CONFIRM"] as const) {
    expect(linaGuide({ kind: "result", state, reasons: [] }).pose).not.toBe("comemorando");
  }
});
