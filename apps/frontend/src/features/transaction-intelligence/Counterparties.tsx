// Contrapartes consultadas no registro assinado (design §7). Mostra exatamente o estado recebido
// da API; o rótulo só aparece com KNOWN e é o texto assinado pela instituição. O estado é escrito
// por extenso, nunca comunicado só por cor.
import type { CounterpartyView } from "./api";
import { RECOGNITION_LABEL, RECOGNITION_TEXT, paramLabel } from "./content";

export function Counterparties({ items }: { items: CounterpartyView[] | null | undefined }) {
  if (items === null || items === undefined || items.length === 0) return null;
  return (
    <section aria-label="Contrapartes no registro assinado">
      <h4>Contrapartes no registro assinado ({items.length})</h4>
      <ul className="reason-list">
        {items.map((c) => (
          <li key={`${c.role}-${c.address}`} className={`tx-recognition tx-recognition-${c.recognition.toLowerCase()}`}>
            <strong>{paramLabel(c.role)}: {RECOGNITION_LABEL[c.recognition] ?? c.recognition}</strong>{" "}
            <span className="tx-mono">{c.address}</span>
            {c.recognition === "KNOWN" && c.label !== null && (
              <> — “{c.label}” <span className="muted">(rótulo assinado pela instituição{c.registry_version ? `, registro ${c.registry_version.trust_epoch}.${c.registry_version.sequence}` : ""})</span></>
            )}
            <p>{RECOGNITION_TEXT[c.recognition] ?? RECOGNITION_TEXT.UNAVAILABLE}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
