// Indicador da situação do registro assinado. Vigente: discreto. Qualquer outra situação: aviso
// claro, diferenciando vencido, recusado, ainda não vigente, indisponível e sem conexão.
import { type RegistryView, describeRegistry, formatRegistryDate } from "../registryStatus";

export type { RegistryView };
export { formatRegistryDate };

export function RegistryChip({ status }: { status: RegistryView }) {
  const info = describeRegistry(status);
  if (info.kind === "LOADING") return <span className="registry-chip">{info.short}</span>;
  if (info.kind === "VALID") {
    return (
      <a className="registry-chip registry-on" href="#registro" title={info.detail} data-registry={info.kind}>
        {info.short}
        <span className="visually-hidden">: {info.detail}</span>
      </a>
    );
  }
  return (
    <a className="registry-chip registry-off" href="#registro" data-registry={info.kind}>
      {info.short}
      <span className="visually-hidden">. Toque para ver detalhes.</span>
    </a>
  );
}
