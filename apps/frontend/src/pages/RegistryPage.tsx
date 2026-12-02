// Tela "Registro de Confiança": mostra, em texto, os campos que a API de registro já devolve.
import { type RegistryView, formatRegistryDate } from "../components/RegistryChip";

export function RegistryPage({ registry }: { registry: RegistryView }) {
  return (
    <section className="panel" aria-labelledby="registry-title">
      <h2 id="registry-title">Registro assinado</h2>
      <p>
        O registro é a lista de canais e referências que a instituição publicou e assinou. A VERITY confere a assinatura,
        a vigência e a sequência antes de usar qualquer dado, e responde “não foi possível confirmar” quando não consegue.
      </p>
      {registry === "loading" && <p className="muted">Consultando o registro…</p>}
      {registry === "error" && (
        <p className="warning-box" role="status">Não foi possível consultar o registro assinado agora. Nenhuma verificação deve ser tratada como confirmada.</p>
      )}
      {registry !== "loading" && registry !== "error" && !registry.available && (
        <p className="warning-box" role="status">O registro assinado não está disponível agora. As verificações respondem “não foi possível confirmar”.</p>
      )}
      {registry !== "loading" && registry !== "error" && registry.available && (
        <dl className="detail-list">
          <div><dt>Identificador</dt><dd>{registry.payload.registry_id}</dd></div>
          <div><dt>Época de confiança</dt><dd>{registry.payload.trust_epoch}</dd></div>
          <div><dt>Sequência</dt><dd>{registry.payload.sequence}</dd></div>
          <div><dt>Emitido em</dt><dd>{formatRegistryDate(registry.payload.issued_at)}</dd></div>
          <div><dt>Válido a partir de</dt><dd>{formatRegistryDate(registry.payload.not_before)}</dd></div>
          <div><dt>Válido até</dt><dd>{formatRegistryDate(registry.payload.expires_at)}</dd></div>
        </dl>
      )}
      <p className="disclaimer"><span aria-hidden="true">ⓘ</span> Dados da demonstração são sintéticos.</p>
    </section>
  );
}