// Escolha determinística da pose e da fala da Lina conforme o contexto (ADR-0007).
import type { VerificationState } from "./api";
import { WARNING_REASONS } from "./content";
import type { LinaPose } from "./components/Lina";

export type LinaContext =
  | { kind: "welcome" }
  | { kind: "loading" }
  | { kind: "result"; state: VerificationState; reasons: string[] }
  | { kind: "message"; state: VerificationState | null; reasons: string[] }
  | { kind: "unavailable" }
  | { kind: "rateLimited" };

export interface LinaGuide {
  pose: LinaPose;
  speech: string;
}

export function linaGuide(context: LinaContext): LinaGuide {
  switch (context.kind) {
    case "welcome":
      return { pose: "ola", speech: "Oi, eu sou a Lina. Antes de confiar em uma mensagem ou em um link, vamos conferir no registro assinado." };
    case "loading":
      return { pose: "pensando", speech: "Estou consultando o registro assinado." };
    case "unavailable":
      return { pose: "comparando", speech: "O serviço não respondeu agora. É melhor não prosseguir até confirmar por outro canal." };
    case "rateLimited":
      return { pose: "pensando", speech: "Foram muitas consultas seguidas. Espere um pouco e tente de novo; enquanto isso, não confie nem desconfie da mensagem só por isso." };
    case "message":
      if (context.reasons.some((reason) => WARNING_REASONS.has(reason))) {
        return { pose: "alerta", speech: "Atenção: um dos endereços da mensagem se parece com um canal do registro, mas não é igual." };
      }
      return { pose: "prancheta", speech: "Conferi cada identificador da mensagem. Veja o resultado de cada um antes de agir." };
    case "result":
      if (context.reasons.some((reason) => WARNING_REASONS.has(reason))) {
        return { pose: "alerta", speech: "Atenção: esse endereço se parece com um canal do registro, mas não é igual." };
      }
      if (context.state === "RECOGNIZED") {
        return { pose: "explicando", speech: "Encontrei no registro assinado. Isso não garante que a operação seja segura: confira o que está sendo pedido." };
      }
      if (context.state === "NOT_RECOGNIZED") {
        return { pose: "alerta", speech: "Não encontrei no registro. Procure o canal oficial por conta própria antes de agir." };
      }
      return { pose: "comparando", speech: "Não consegui confirmar agora. Não prossiga até verificar por outro canal." };
  }
}
