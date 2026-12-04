// Textos fixos da tela de resposta a incidentes (pt-BR). Os dados de cada incidente vêm da API;
// aqui ficam só rótulos, listas de opções do formulário e mensagens de interface.
import type { EventType, IncidentStatus, Priority, Severity } from "./api";

export const SEVERITY_LABEL: Record<Severity, string> = {
  LOW: "Baixa",
  MEDIUM: "Média",
  HIGH: "Alta",
  CRITICAL: "Crítica",
};

export const PRIORITY_LABEL: Record<Priority, string> = {
  P1: "P1 (mais urgente)",
  P2: "P2",
  P3: "P3",
  P4: "P4 (menos urgente)",
};

export const STATUS_LABEL: Record<IncidentStatus, string> = {
  OPEN: "Aberto",
  INVESTIGATING: "Em investigação",
  CONTAINMENT: "Em contenção",
  RESOLVED: "Resolvido",
  CLOSED: "Encerrado",
};

export const EVENT_LABEL: Record<EventType, string> = {
  CREATED: "Incidente registrado",
  STATUS_CHANGED: "Status alterado",
};

// Sugestões do formulário. A API aceita qualquer código em maiúsculas (A-Z, 0-9, _), até 64 caracteres.
export const CATEGORY_OPTIONS: readonly { value: string; label: string }[] = [
  { value: "CHANNEL_IMPERSONATION", label: "Canal ou site que imita o oficial" },
  { value: "TRANSACTION_SECURITY", label: "Transação suspeita" },
  { value: "REGISTRY_INTEGRITY", label: "Integridade do registro assinado" },
  { value: "KEY_MANAGEMENT", label: "Chaves de assinatura" },
  { value: "OTHER", label: "Outra" },
];

// Origens descritas em docs/domain/incident-response.md.
export const SOURCE_OPTIONS: readonly { value: string; label: string }[] = [
  { value: "USER_REPORT", label: "Relato de usuário" },
  { value: "OPERATOR", label: "Operador" },
  { value: "SECURITY_FINDING", label: "Achado de segurança" },
  { value: "ROLLBACK_SIGNAL", label: "Sinal de rollback do registro" },
];

export function optionLabel(options: readonly { value: string; label: string }[], value: string): string {
  return options.find((option) => option.value === value)?.label ?? value;
}

export const LIMITS = { title: 160, description: 5000, reason: 500, search: 100 } as const;

export const DEMO_NOTICE =
  "API administrativa sem autenticação (ainda não implementada): ela só funciona quando o servidor a liga " +
  "de propósito, em ambiente local. Quem alcançar este endereço pode registrar e alterar incidentes. Use " +
  "somente dados sintéticos e nunca informe dados pessoais, financeiros ou segredos. A timeline só recebe " +
  "novos registros, e um incidente encerrado não pode ser reaberto.";

export const CLOSED_TERMINAL_TEXT =
  "Incidente encerrado: o estado é terminal e não há mudanças de status. Uma nova ocorrência exige um novo " +
  "incidente.";

export const CLOSE_WARNING =
  "Encerrar é definitivo: o incidente não poderá ser reaberto. Uma nova ocorrência exigirá um novo " +
  "incidente. Ele deixa de contar como crítico ativo.";

export const ERROR_TEXT = {
  writeRestricted: "Nesta publicação os incidentes podem ser consultados, mas criar e alterar exige a credencial administrativa da equipe, verificada pelo servidor. Não há login para investidores.",
  adminDisabled:
    "A API administrativa de incidentes está desligada neste ambiente. Ela não tem autenticação e só deve " +
    "ser ligada em ambiente local, com dados sintéticos.",
  load: "Não foi possível carregar os incidentes agora. Nenhum dado foi inventado: tente novamente em instantes.",
  detail: "Não foi possível carregar os detalhes deste incidente.",
  timeline: "Não foi possível carregar a timeline deste incidente.",
  notFound: "Este incidente não foi encontrado.",
  create: "Não foi possível registrar o incidente. Nada foi salvo: tente novamente.",
  transition: "Não foi possível alterar o status. Nada foi alterado: tente novamente.",
  conflict: "Este incidente foi alterado por outra requisição. Os dados foram recarregados; revise e tente de novo.",
  invalidTransition: "Esta mudança de status não é permitida para o estado atual. Os dados foram recarregados.",
  invalidInput: "Os dados informados foram recusados pelo servidor. Revise os campos.",
} as const;

export function rateLimitText(seconds: number | null): string {
  const wait = seconds === null ? "alguns segundos" : `${seconds} segundos`;
  return `Muitos registros em pouco tempo. Aguarde ${wait} e tente de novo. Nada foi salvo.`;
}

// Mesma regra do servidor: texto simples, sem marcação.
const MARKUP = /<\s*\/?\s*[A-Za-z!]/;
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/;

export function textProblem(value: string, max: number): string | null {
  if (value.length > max) return `Use no máximo ${max} caracteres.`;
  if (MARKUP.test(value)) return "Não use marcação HTML.";
  if (CONTROL.test(value)) return "Remova caracteres de controle.";
  return null;
}
