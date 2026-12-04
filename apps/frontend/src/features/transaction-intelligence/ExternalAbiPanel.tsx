// Bloco da decodificação auxiliar (ADR-0021), separado da análise determinística. Sem cor ou
// selo de aprovação: código verificado não é prova de legitimidade nem de segurança.
import { MATCH_TEXT, REASON_TEXT, STATUS_TEXT, isExternalDecoding } from "./externalAbi";

export const EXTERNAL_TITLE = "Decodificação auxiliar — Fonte externa: Sourcify";
export const EXTERNAL_NOTICE =
  "Código verificado diz que o código-fonte publicado gera o bytecode do contrato. Não diz que o contrato é seguro, " +
  "legítimo ou de uma instituição, nem que o destinatário da autorização é confiável. A classificação de risco acima " +
  "vem só das regras da VERITY e não muda com esta informação.";

const HIDDEN = new Set(["EXTERNAL_ABI_AUXILIARY_ONLY", "EXTERNAL_ABI_NOT_PROOF_OF_LEGITIMACY"]);

function formatTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "medium" });
}

export function ExternalAbiPanel({ value, networkName }: { value: unknown; networkName: string }) {
  if (!isExternalDecoding(value) || value.status === "DISABLED" || value.status === "NOT_APPLICABLE") return null;
  const reasons = value.reasons.filter((r) => !HIDDEN.has(r));
  return (
    <section className="tx-external" aria-label={EXTERNAL_TITLE} data-source="sourcify" data-status={value.status}>
      <h4>{EXTERNAL_TITLE}</h4>
      <p className="tx-external-kind">
        <span className="tx-external-tag">ABI auxiliar</span> {STATUS_TEXT[value.status]}
      </p>
      <dl className="result-meta">
        <div><dt>Rede</dt><dd>{networkName} (chain ID {value.chain_id})</dd></div>
        <div><dt>Contrato consultado</dt><dd className="tx-mono">{value.contract}</dd></div>
        {value.abi_address && value.abi_address.toLowerCase() !== value.contract.toLowerCase() && (
          <div><dt>ABI da implementação</dt><dd className="tx-mono">{value.abi_address}</dd></div>
        )}
        {value.proxy && (
          <div><dt>Proxy (EIP-1967)</dt><dd className="tx-mono">
            implementação: {value.proxy.implementation ?? "não determinada"}
            {value.proxy.beacon ? ` · beacon: ${value.proxy.beacon}` : ""}
            {value.proxy.admin ? ` · administrador: ${value.proxy.admin}` : ""}
          </dd></div>
        )}
        <div><dt>Correspondência</dt><dd>{value.runtime_match ? MATCH_TEXT[value.runtime_match] : "sem correspondência informada"}</dd></div>
        <div><dt>Consultado em</dt><dd><time dateTime={value.checked_at}>{formatTime(value.checked_at)}</time></dd></div>
      </dl>
      {value.function && (
        <>
          <p><strong>Função (segundo a ABI externa):</strong> <code>{value.function.signature}</code></p>
          {value.params.length > 0 && (
            <ul className="reason-list">
              {value.params.map((p, i) => (
                <li key={`p-${i}`}><code>{p.name || `parâmetro ${i + 1}`}</code> ({p.type}): <span className="tx-mono">{String(p.value)}</span></li>
              ))}
            </ul>
          )}
        </>
      )}
      {reasons.length > 0 && (
        <ul className="reason-list">{reasons.map((r) => <li key={r} data-reason={r}>{REASON_TEXT[r] ?? r}</li>)}</ul>
      )}
      <p className="tx-external-notice">{EXTERNAL_NOTICE}</p>
    </section>
  );
}
