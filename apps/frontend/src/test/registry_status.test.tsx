import { render, screen, within } from "@testing-library/react";
import { RegistryChip } from "../components/RegistryChip";
import { RegistryPage } from "../pages/RegistryPage";
import { type RegistryView, describeRegistry } from "../registryStatus";

const valid: RegistryView = {
  available: true,
  payload: { registry_id: "verity-demo", trust_epoch: 1, sequence: 3, issued_at: "2026-12-03T12:00:00Z",
    not_before: "2026-12-03T12:00:00Z", expires_at: "2026-12-04T12:00:00Z" },
} as RegistryView;
const off = (...codes: string[]): RegistryView => ({ available: false, reason_codes: codes });

test.each([
  [off("REGISTRY_EXPIRED"), "EXPIRED", "Registro vencido"],
  [off("SIGNATURE_INVALID"), "INTEGRITY", "Registro recusado"],
  [off("ROLLBACK_DETECTED"), "INTEGRITY", "Registro recusado"],
  [off("KEY_UNKNOWN"), "INTEGRITY", "Registro recusado"],
  [off("REGISTRY_NOT_YET_VALID"), "NOT_YET_VALID", "Registro ainda não vigente"],
  [off("REGISTRY_UNAVAILABLE"), "UNAVAILABLE", "Verificação indisponível"],
  [off("CACHE_EXPIRED", "REGISTRY_UNAVAILABLE"), "UNAVAILABLE", "Verificação indisponível"],
  [off(), "UNAVAILABLE", "Verificação indisponível"],
  ["error", "CONNECTION", "Sem conexão com a verificação"],
  [valid, "VALID", "Registro vigente"],
] as const)("situação %#: %s vira %s", (view, kind, short) => {
  const info = describeRegistry(view as RegistryView);
  expect(info.kind).toBe(kind);
  expect(info.short).toBe(short);
  expect(info.short).not.toMatch(/[A-Z]{2,}_[A-Z]/); // nenhum código técnico no texto principal
  if (kind !== "VALID") expect(info.tone).toBe("warn");
});

test("registro vigente: indicador discreto, sem alerta e sem código técnico", () => {
  render(<RegistryChip status={valid} />);
  const chip = screen.getByRole("link", { name: /Registro vigente/ });
  expect(chip.className).toContain("registry-on");
  expect(chip.className).not.toContain("registry-off");
  expect(chip.textContent).toMatch(/sequência 3/);
  expect(chip.getAttribute("href")).toBe("#registro");
});

test("registro vencido: aviso claro no indicador, sem o código REGISTRY_EXPIRED", () => {
  render(<RegistryChip status={off("REGISTRY_EXPIRED")} />);
  const chip = screen.getByRole("link", { name: /Registro vencido/ });
  expect(chip.className).toContain("registry-off");
  expect(chip.textContent).not.toContain("REGISTRY_EXPIRED");
});

test("tela do registro: explica o motivo e guarda o código só em Detalhes técnicos", () => {
  render(<RegistryPage registry={off("REGISTRY_EXPIRED")} />);
  const box = screen.getByRole("status");
  expect(within(box).getByText(/venceu e ainda não foi renovado/)).toBeTruthy();
  expect(within(box).getByText(/não indica que algum canal seja falso/)).toBeTruthy();
  const details = box.querySelector("details")!;
  expect(details.open).toBe(false);
  expect(details.textContent).toContain("REGISTRY_EXPIRED");
  expect(box.querySelector("p")!.textContent).not.toContain("REGISTRY_EXPIRED");
});

test("assinatura inválida e falha de conexão têm mensagens diferentes do vencimento", () => {
  const { rerender } = render(<RegistryPage registry={off("SIGNATURE_INVALID")} />);
  expect(screen.getByText(/não passou na conferência de assinatura/)).toBeTruthy();
  rerender(<RegistryPage registry="error" />);
  expect(screen.getByText(/Não foi possível falar com o serviço de verificação/)).toBeTruthy();
  expect(screen.getByRole("status").querySelector("details")).toBeNull(); // sem códigos inventados
});

test("a tela explica que não constar do registro não significa fraude", () => {
  render(<RegistryPage registry={valid} />);
  expect(screen.getByText(/não é, só por isso, fraudulento/)).toBeTruthy();
  expect(screen.queryByRole("status")).toBeNull(); // vigente: nenhum aviso permanente
});
