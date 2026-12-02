import type { IconName } from "../components/Icon";

/** Telas da aplicação. Cada uma vive numa âncora (hash) para manter links e botão Voltar. */
export const VIEWS = [
  {
    id: "inicio",
    label: "Início",
    icon: "home",
    hash: "#inicio",
    aliases: [],
    title: "Início",
    description: "Visão geral da plataforma, atalhos e situação do protocolo de confiança.",
  },
  {
    id: "verificacao",
    label: "Verificação",
    icon: "shield",
    hash: "#verificacao",
    aliases: ["#verificar"],
    title: "Verificação",
    description: "Confira mensagens, sites, e-mails e códigos de referência contra o registro assinado.",
  },
  {
    id: "transacoes",
    label: "Transações",
    icon: "layers",
    hash: "#transacao",
    aliases: ["#transacoes"],
    title: "Transações",
    description: "Entenda o que uma transação autoriza antes de assinar. A análise é estática.",
  },
  {
    id: "incidentes",
    label: "Incidentes",
    icon: "alert",
    hash: "#incidentes",
    aliases: [],
    title: "Incidentes",
    description: "Registro, classificação e acompanhamento de incidentes de segurança.",
  },
  {
    id: "registro",
    label: "Registro de Confiança",
    icon: "database",
    hash: "#registro",
    aliases: [],
    title: "Registro de Confiança",
    description: "Situação do registro assinado consultado pela VERITY.",
  },
  {
    id: "laboratorio",
    label: "Laboratório",
    icon: "flask",
    hash: "#seguranca-lab",
    aliases: ["#laboratorio"],
    title: "Laboratório",
    description: "Evidências de segurança produzidas no laboratório isolado.",
  },
  {
    id: "sobre",
    label: "Sobre",
    icon: "info",
    hash: "#sobre",
    aliases: ["#como-funciona", "#seguranca"],
    title: "Sobre",
    description: "Propósito, funcionamento e limites da VERITY.",
  },
] as const satisfies readonly {
  id: string;
  label: string;
  icon: IconName;
  hash: string;
  aliases: readonly string[];
  title: string;
  description: string;
}[];

export type ViewId = (typeof VIEWS)[number]["id"];

export function viewFromHash(hash: string): ViewId | null {
  const found = VIEWS.find((view) => view.hash === hash || (view.aliases as readonly string[]).includes(hash));
  return found ? found.id : null;
}