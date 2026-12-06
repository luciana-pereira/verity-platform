// Fala e pose da Lina na análise de transação, escolhidas por regras fixas sobre os reason_codes
// das regras acionadas (ADR-0007, AC-TX-10). A Lina explica; não aprova nem classifica.
import type { LinaGuide } from "../../linaContext";
import type { AnalysisResponse } from "./api";

export type TransactionLinaContext =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "unavailable" }
  | { kind: "rateLimited" }
  | { kind: "done"; response: AnalysisResponse };

const PERMISSION_REASONS = new Set(["UNLIMITED_ALLOWANCE", "OPERATOR_ALL_APPROVAL"]);
const NOT_UNDERSTOOD_REASONS = new Set(["UNKNOWN_FUNCTION", "DECODING_FAILED", "CALLDATA_TRAILING_BYTES"]);

export function transactionGuide(context: TransactionLinaContext): LinaGuide {
  switch (context.kind) {
    case "idle":
      return { pose: "cofrinho", speech: "Antes de assinar uma transação, vamos ver o que ela autoriza. Eu só leio e explico: nunca peço sua chave nem envio nada." };
    case "loading":
      return { pose: "pensando", speech: "Estou lendo os dados da transação." };
    case "unavailable":
      return { pose: "comparando", speech: "Não consegui analisar agora. Não assine até entender o que está sendo pedido." };
    case "rateLimited":
      return { pose: "pensando", speech: "Foram muitas análises seguidas. Espere um pouco e tente de novo." };
    case "done": {
      const { response } = context;
      if (response.result === "REJECTED") {
        return { pose: "prancheta", speech: "Um dos campos está fora do formato aceito. Corrija e tente de novo; nada foi analisado." };
      }
      const reasons = response.findings.filter((f) => f.outcome === "TRIGGERED").map((f) => f.reason_code);
      if (reasons.some((reason) => PERMISSION_REASONS.has(reason))) {
        return { pose: "alerta", speech: "Atenção: isso dá uma permissão ampla, que continua valendo depois. Só assine se souber quem recebe e por quê." };
      }
      if (reasons.includes("UNEXPECTED_STATE_CHANGE") || reasons.includes("STATE_EVENT_MISMATCH")) {
        return { pose: "alerta", speech: "Na simulação local, o contrato fez algo diferente do que a função declara. Isso foi medido num estado de teste, não numa execução real: não assine sem entender o porquê." };
      }
      if (reasons.includes("COUNTERPARTY_REVOKED")) {
        return { pose: "alerta", speech: "A instituição revogou o reconhecimento dessa contraparte no registro assinado. Não assine sem confirmar por um canal oficial." };
      }
      if (reasons.some((reason) => NOT_UNDERSTOOD_REASONS.has(reason))) {
        return { pose: "comparando", speech: "Não consegui entender essa chamada por completo. Quando o efeito é desconhecido, o mais prudente é não assinar." };
      }
      return { pose: "explicando", speech: "Expliquei o que os dados pedem. Regra não acionada não quer dizer que a transação é segura: veja também o que não foi avaliado." };
    }
  }
}
