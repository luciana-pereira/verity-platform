// Tela "Registro de Confiança": mostra, em texto, os campos que a API de registro já devolve e,
// quando o registro não está vigente, o motivo em linguagem simples (códigos só em "Detalhes técnicos").
import { type RegistryView, describeRegistry, formatRegistryDate } from "../registryStatus";

export function RegistryPage({ registry }: { registry: RegistryView }) {
  const info = describeRegistry(registry);
  return (
    <section className="panel" aria-labelledby="registry-title">
      <h2 id="registry-title">Registro assinado</h2>
      <p>
        O registro é a lista de canais e referências que a instituição publicou e assinou. A VERITY confere a assinatura,
        a vigência e a sequência antes de usar qualquer dado, e responde “não foi possível confirmar” quando não consegue.
      </p>
      {info.kind === "LOADING" && <p className="muted">{info.detail}</p>}
      {info.tone === "warn" && (
        <div className="warning-box" role="status" data-registry={info.kind}>
          <p><strong>{info.short}.</strong> {info.detail}</p>
          {info.codes.length > 0 && (
            <details>
              <summary>Detalhes técnicos</summary>
              <p>Motivos informados pelo serviço: {info.codes.map((code) => <code key={code}>{code} </code>)}</p>
            </details>
          )}
        </div>
      )}
      {registry !== "loading" && registry !== "error" && registry.available && (
        <dl className="detail-list">
          <div><dt>Situação</dt><dd>{info.short}</dd></div>
          <div><dt>Identificador</dt><dd>{registry.payload.registry_id}</dd></div>
          <div><dt>Época de confiança</dt><dd>{registry.payload.trust_epoch}</dd></div>
          <div><dt>Sequência</dt><dd>{registry.payload.sequence}</dd></div>
          <div><dt>Emitido em</dt><dd>{formatRegistryDate(registry.payload.issued_at)}</dd></div>
          <div><dt>Válido a partir de</dt><dd>{formatRegistryDate(registry.payload.not_before)}</dd></div>
          <div><dt>Válido até</dt><dd>{formatRegistryDate(registry.payload.expires_at)}</dd></div>
        </dl>
      )}
      <p>
        Um canal que não consta do registro não é, só por isso, fraudulento: significa que a instituição não o publicou.
        Antes de agir, confirme por um canal oficial obtido de forma independente.
      </p>
      <p className="disclaimer"><span aria-hidden="true">ⓘ</span> Dados da demonstração são sintéticos.</p>
    </section>
  );
}
