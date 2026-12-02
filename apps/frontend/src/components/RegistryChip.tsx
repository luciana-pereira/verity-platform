import type { RegistryStatus } from "../api";

export type RegistryView = RegistryStatus | "loading" | "error";

export function formatRegistryDate(iso: string): string {
  return new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

export function RegistryChip({ status }: { status: RegistryView }) {
  if (status === "loading") return <span className="registry-chip">Consultando o registro…</span>;
  if (status === "error") {
    // Falha de rede ou resposta fora do contrato: nunca exibido como registro vigente.
    return <span className="registry-chip registry-off">Não foi possível confirmar o registro assinado</span>;
  }
  if (!status.available) {
    return <span className="registry-chip registry-off">Registro assinado indisponível</span>;
  }
  return (
    <span className="registry-chip registry-on">
      Registro assinado vigente · sequência {status.payload.sequence} · válido até {formatRegistryDate(status.payload.expires_at)}
    </span>
  );
}