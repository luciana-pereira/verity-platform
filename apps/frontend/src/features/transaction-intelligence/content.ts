// Textos fixos da análise de transação (pt-BR). Os significados seguem o design §5 e §6:
// aprovação nunca é descrita como transferência, e nada é descrito como "seguro".
import type { AmountView, AnalysisResult, Level, MovementView, PermissionView } from "./api";

export const CHAIN_ID = 31337;

// Contas e contrato padrão do Anvil local (sintéticos, só rede 31337), em EIP-55.
export const SAMPLE = {
  sender: "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
  spender: "0x70997970C51812dc3A010C7d01b50e0d17dc79C8",
  token: "0x5FbDB2315678afecb367f032d93F642f64180aa3",
  recipient: "0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC",
} as const;

const word = (address: string) => "0".repeat(24) + address.slice(2).toLowerCase();
const uint = (value: bigint) => value.toString(16).padStart(64, "0");
const MAX = (1n << 256n) - 1n;

export interface Example {
  id: string;
  label: string;
  to: string;
  value: string;
  data: string;
}

export const EXAMPLES: Example[] = [
  { id: "approve-max", label: "Aprovação ilimitada (approve)", to: SAMPLE.token, value: "0",
    data: `0x095ea7b3${word(SAMPLE.spender)}${uint(MAX)}` },
  { id: "transfer", label: "Transferência de token (transfer)", to: SAMPLE.token, value: "0",
    data: `0xa9059cbb${word(SAMPLE.recipient)}${uint(25n * 10n ** 18n)}` },
  { id: "operator", label: "Operador para toda a coleção (setApprovalForAll)", to: SAMPLE.token, value: "0",
    data: `0xa22cb465${word(SAMPLE.spender)}${uint(1n)}` },
  { id: "native", label: "Envio de moeda nativa sem dados", to: SAMPLE.recipient, value: (10n ** 18n).toString(), data: "0x" },
  { id: "unknown", label: "Função fora do catálogo (increaseAllowance)", to: SAMPLE.token, value: "0",
    data: `0x39509351${word(SAMPLE.spender)}${uint(1000n)}` },
];

export const LEVEL_LABEL: Record<Level | "NONE_TRIGGERED", string> = {
  HIGH: "Atenção alta",
  CAUTION: "Cautela",
  INFO: "Informativo",
  UNDETERMINED: "Não determinado",
  NONE_TRIGGERED: "Nenhuma regra acionada",
};

export const OUTCOME_LABEL = {
  TRIGGERED: "Acionada",
  NOT_TRIGGERED: "Não acionada",
  NOT_EVALUATED: "Não avaliada",
} as const;

export const RULE_TEXT: Record<string, string> = {
  UNLIMITED_ALLOWANCE: "Permissão ilimitada: quem recebe a autorização poderá mover todo o saldo atual e futuro desse token, sem pedir de novo.",
  ALLOWANCE_EXCEEDS_BALANCE: "Autorização maior que o saldo atual. Exige leitura do saldo, que só a simulação faz.",
  OPERATOR_ALL_APPROVAL: "O operador poderá mover todos os seus itens desta coleção, agora e no futuro.",
  OPERATOR_APPROVAL_REMOVED: "Remove a autorização do operador para esta coleção.",
  COUNTERPARTY_UNKNOWN: "Contraparte que não consta do registro consultado. Isso não prova fraude.",
  COUNTERPARTY_REVOKED: "Contraparte que já foi reconhecida e teve o reconhecimento revogado.",
  RECOGNITION_UNAVAILABLE: "Não foi possível consultar o registro para a contraparte.",
  TOKEN_MOVEMENT: "Há movimentação de token: confira quanto sai e para quem.",
  THIRD_PARTY_DELEGATED_TRANSFER: "Move tokens de outra conta usando uma autorização dada antes.",
  NATIVE_VALUE_TRANSFER: "Moeda nativa sai junto com a transação.",
  UNEXPECTED_NATIVE_VALUE: "Uma aprovação normalmente não exige envio de moeda nativa.",
  UNKNOWN_FUNCTION: "Função fora do catálogo analisado. O efeito é desconhecido e nada é presumido.",
  CONTRACT_PROFILE_UNKNOWN: "Contrato sem perfil registrado: o mesmo código de função tem significados diferentes em padrões diferentes, então o significado não é confirmado.",
  DECODING_FAILED: "Os dados da transação estão incompletos ou codificados fora do padrão.",
  CALLDATA_TRAILING_BYTES: "Há dados extras além do esperado para essa função; uma implementação fora do padrão poderia lê-los.",
  ZERO_ADDRESS_COUNTERPARTY: "Endereço zero como contraparte: o que for enviado para ele normalmente fica inacessível.",
  SIMULATION_REVERTED: "A transação falharia no estado simulado.",
  UNEXPECTED_STATE_CHANGE: "O contrato muda mais coisas do que a função declara.",
  STATE_EVENT_MISMATCH: "Os eventos emitidos não correspondem ao que mudou de fato.",
  SIMULATION_UNAVAILABLE: "A API principal não executa transações: esta análise é só estática e nada é inferido de uma execução.",
  NO_OPERATION: "A transação não faz nada além de consumir taxa.",
  VALUE_TO_CONTRACT: "O destino é um contrato, que executa código ao receber moeda nativa.",
  NATIVE_TARGET_UNVERIFIED: "Não é possível afirmar se o destino é uma conta ou um contrato. Não trate como transferência simples.",
};

export const LIMITATION_TEXT: Record<string, string> = {
  STATIC_ONLY: "Análise estática: lê os dados enviados, sem executar a transação.",
  NO_CONTRACT_PROFILES: "Nenhum contrato tem perfil registrado nesta versão; o padrão do contrato não é confirmado.",
  WALLET_RECOGNITION_NOT_AVAILABLE: "O registro assinado ainda não inclui carteiras e contratos: contrapartes não são consultadas.",
  OFF_CHAIN_SIGNATURES_NOT_ANALYZED: "Assinaturas fora da cadeia (permit, EIP-712) não são analisadas.",
  SIGNED_DATA_MAY_DIFFER: "A análise vale para os dados colados aqui; confira se a carteira vai assinar os mesmos dados.",
};

export const REJECTION_TEXT: Record<string, string> = {
  CHAIN_NOT_ALLOWED: "Rede não aceita. São aceitas a rede local de teste (31337), Ethereum (1), Polygon PoS (137), BNB Smart Chain (56), Arbitrum One (42161) e Base (8453).",
  ADDRESS_CHECKSUM_INVALID: "O endereço não está no formato EIP-55 com checksum válido. Ele não é corrigido automaticamente.",
  INPUT_INVALID: "Valor fora do formato aceito.",
};

export const FIELD_LABEL: Record<string, string> = {
  chain_id: "Rede", from: "Remetente", to: "Destino", value: "Valor nativo", data: "Dados (calldata)",
};

const PARAM_LABEL: Record<string, string> = {
  to: "Destinatário", from: "Conta de origem", spender: "Quem recebe a autorização",
  operator: "Operador", amount: "Quantidade (unidade mínima)", approved: "Autorizar",
};

export function paramLabel(name: string): string {
  return PARAM_LABEL[name] ?? name;
}

/** Inteiro decimal em texto com separador de milhar; sem conversão para número de ponto flutuante. */
export function groupDigits(decimal: string): string {
  return /^\d+$/.test(decimal) ? BigInt(decimal).toLocaleString("pt-BR") : decimal;
}

/** Valor nativo (wei) em ETH da rede local, com aritmética inteira. */
export function formatNative(wei: string): string {
  if (!/^\d+$/.test(wei)) return wei;
  const value = BigInt(wei);
  const whole = value / 10n ** 18n;
  const fraction = (value % 10n ** 18n).toString().padStart(18, "0").replace(/0+$/, "");
  return `${whole.toLocaleString("pt-BR")}${fraction ? `,${fraction}` : ""} ETH (rede local de teste)`;
}

/** Frase que explica o que a chamada faz (design §5). Sem perfil, o significado é condicional. */
export function explainCall(result: AnalysisResult): string {
  const { call, transaction } = result;
  const param = (name: string) => call.params.find((p) => p.name === name)?.value ?? "?";
  const unconfirmed = call.profile_required && !call.semantics_confirmed;
  const conditional = (sentence: string) => unconfirmed
    ? `Se o contrato seguir o padrão ERC-20 (não confirmado): ${sentence}`
    : sentence.charAt(0).toUpperCase() + sentence.slice(1);
  const notInterpreted = "Os dados não puderam ser interpretados. Não assine sem entender o que está sendo pedido.";
  switch (call.decoding_status) {
    case "NO_OPERATION":
      return "Sem dados e sem valor: a transação não faz nada além de consumir taxa.";
    case "NATIVE_VALUE":
      return `Envia ${formatNative(transaction.value)} para ${transaction.to}. Sem perfil nem simulação, não dá para saber se o destino é uma conta ou um contrato.`;
    case "UNKNOWN_FUNCTION":
      return `A função ${call.selector ?? ""} está fora do catálogo. O que ela faz não é conhecido, e a VERITY não tenta adivinhar.`;
    case "DECODED":
      break;
    default:
      return notInterpreted;
  }
  switch (call.semantic_type) {
    case "ALLOWANCE_SET":
      return conditional(`autoriza ${param("spender")} a mover até ${groupDigits(param("amount"))} unidades mínimas do seu token no futuro. Nada é transferido agora.`);
    case "TOKEN_TRANSFER":
      return conditional(`move ${groupDigits(param("amount"))} unidades mínimas do seu saldo para ${param("to")}.`);
    case "DELEGATED_TRANSFER":
      return conditional(`move ${groupDigits(param("amount"))} unidades mínimas de ${param("from")} para ${param("to")}, consumindo uma autorização dada a quem envia a transação.`);
    case "OPERATOR_APPROVAL":
      return param("approved") === "true"
        ? `Autoriza ${param("operator")} a mover todos os seus itens desta coleção, agora e no futuro.`
        : `Remove a autorização de ${param("operator")} para esta coleção.`;
    default:
      return notInterpreted;
  }
}

/** Número decimal do backend ("1234.5") em pt-BR ("1.234,5"), sem passar por ponto flutuante. */
export function localizeDecimal(display: string): string {
  const match = /^(\d+)(?:\.(\d+))?$/.exec(display);
  if (!match) return display;
  const whole = BigInt(match[1] ?? "0").toLocaleString("pt-BR");
  return match[2] ? `${whole},${match[2]}` : whole;
}

/** Quantidade com unidade quando os decimais são conhecidos; senão, em unidades mínimas. */
export function formatAmount(amount: AmountView): string {
  if (amount.display !== null && amount.unit !== null) {
    return `${localizeDecimal(amount.display)} ${amount.unit}`;
  }
  return `${groupDigits(amount.raw)} unidades mínimas (decimais do token não confirmados)`;
}

const NOT_CONFIRMED = " Significado não confirmado: o contrato não tem perfil registrado.";

export function permissionText(permission: PermissionView): string {
  const note = permission.confirmed ? "" : NOT_CONFIRMED;
  switch (permission.kind) {
    case "TOKEN_ALLOWANCE":
      return permission.unlimited
        ? `Permissão ilimitada: ${permission.grantee} poderá mover qualquer quantidade deste token da conta ${permission.owner}, agora e no futuro, até a permissão ser revogada.${note}`
        : `${permission.grantee} poderá mover até ${permission.amount ? formatAmount(permission.amount) : "?"} deste token da conta ${permission.owner}. O valor substitui a autorização anterior.${note}`;
    case "OPERATOR_FOR_ALL":
      return `${permission.grantee} poderá mover todos os itens desta coleção da conta ${permission.owner}, agora e no futuro.`;
    case "OPERATOR_REVOKED":
      return `Remove a autorização de ${permission.grantee} sobre os itens desta coleção.`;
    case "ALLOWANCE_CONSUMED":
      return `Usa uma autorização que ${permission.owner} deu antes a ${permission.grantee}.${note}`;
  }
}

export function movementText(movement: MovementView): string {
  const what = movement.kind === "NATIVE" ? "moeda nativa" : "token";
  const note = movement.confirmed ? "" : NOT_CONFIRMED;
  return `Sai ${formatAmount(movement.amount)} (${what}) de ${movement.from} para ${movement.to}.${note}`;
}

