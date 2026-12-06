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
  SIMULATION_UNAVAILABLE: "A simulação foi pedida, mas não foi concluída: esta análise é só estática e nada é inferido de uma execução.",
  NO_OPERATION: "A transação não faz nada além de consumir taxa.",
  VALUE_TO_CONTRACT: "O destino é um contrato, que executa código ao receber moeda nativa.",
  NATIVE_TARGET_UNVERIFIED: "Não é possível afirmar se o destino é uma conta ou um contrato. Não trate como transferência simples.",
};

export const LIMITATION_TEXT: Record<string, string> = {
  STATIC_ONLY: "Análise estática: lê os dados enviados, sem executar a transação.",
  SIMULATED_LOCAL_STATE_ONLY: "Inclui uma simulação no Anvil local do simulador, com contas e contratos sintéticos e estado restaurado: o resultado vale só para esse estado de teste, não é execução real nem dado de rede pública.",
  NO_CONTRACT_PROFILES: "Este contrato não tem perfil técnico aplicado; o padrão do contrato não é confirmado. Só o DemoToken da rede local de teste tem perfil.",
  PROFILE_CODE_NOT_CHECKED: "Existe perfil técnico para esta rede e este endereço, mas a verificação do código do contrato não foi realizada nesta análise estática: o perfil não foi aplicado e as quantidades ficam em unidades mínimas.",
  WALLET_RECOGNITION_NOT_AVAILABLE: "Não foi possível consultar o registro assinado para as contrapartes nesta análise: o reconhecimento de carteiras e contratos não foi feito.",
  OFF_CHAIN_SIGNATURES_NOT_ANALYZED: "Assinaturas fora da cadeia (permit, EIP-712) não são analisadas.",
  SIGNED_DATA_MAY_DIFFER: "A análise vale para os dados colados aqui; confira se a carteira vai assinar os mesmos dados.",
};

// Reconhecimento de contrapartes (design §7). Fonte única: entradas WALLET do registro assinado.
// Desconhecida quer dizer só "não consta do registro"; reconhecida não quer dizer "segura".
export const RECOGNITION_TEXT: Record<string, string> = {
  KNOWN: "Consta do registro assinado da instituição. Isso não torna a transação segura: confira o que ela pede.",
  UNKNOWN: "Não consta do registro assinado consultado. Isso, por si só, não indica problema: confirme por um canal oficial antes de assinar.",
  REVOKED: "Já constou do registro assinado e o reconhecimento foi revogado pela instituição. Não assine sem confirmar por um canal oficial.",
  UNAVAILABLE: "Não foi possível consultar o registro assinado agora. Nada foi presumido sobre esta contraparte.",
};
export const RECOGNITION_LABEL: Record<string, string> = {
  KNOWN: "Reconhecida",
  UNKNOWN: "Não consta do registro",
  REVOKED: "Reconhecimento revogado",
  UNAVAILABLE: "Consulta indisponível",
};
// Motivo de a simulação pedida não ter sido concluída (D-TX-5). Nada é inferido em nenhum caso.
export const SIMULATION_REASON_TEXT: Record<string, string> = {
  SIMULATOR_NOT_CONFIGURED: "O simulador não está configurado nesta publicação.",
  SIMULATION_NOT_SUPPORTED: "Só os cenários sintéticos da rede local de teste (chain ID 31337) podem ser simulados.",
  SIMULATOR_TIMEOUT: "O simulador não respondeu a tempo (ele pode estar acordando, o que leva cerca de um minuto). Tente de novo em instantes.",
  SIMULATOR_BUSY: "O simulador está ocupado com outra execução. Tente de novo em instantes.",
  SIMULATOR_RATE_LIMITED: "Muitas simulações em pouco tempo. Espere um minuto e tente de novo.",
  SIMULATOR_UNAVAILABLE: "O simulador está indisponível agora.",
  SIMULATOR_INVALID_RESPONSE: "O simulador respondeu fora do formato esperado e o resultado foi descartado.",
  SIMULATOR_TEMPORARILY_DISABLED: "A simulação foi suspensa por alguns segundos depois de falhas seguidas.",
};
// Origem de cada evidência: dados enviados, registro assinado ou simulação local.
export const ORIGIN_LABEL: Record<string, string> = {
  STATIC_ANALYSIS: "análise estática",
  TRUST_REGISTRY: "registro assinado",
  SIMULATION: "simulação local (não é execução real)",
};
// Perfil técnico do contrato (ADR-0016): descreve ABI e unidades, nunca legitimidade.
export const PROFILE_STATUS_TEXT: Record<string, string> = {
  PROFILE_MATCHED: "rede, endereço e código conferidos",
  PROFILE_NOT_CHECKED: "existe perfil técnico para esta rede e este endereço, mas a verificação do código não foi realizada nesta análise estática: perfil não aplicado, padrão não confirmado",
  PROFILE_CODE_MISMATCH: "o código no endereço não corresponde ao perfil registrado: perfil não aplicado, padrão não confirmado",
  PROFILE_STALE: "a revisão do perfil venceu: perfil não aplicado até nova revisão, padrão não confirmado",
  NO_PROFILE: "sem perfil registrado para esta rede e este endereço: padrão não confirmado",
};
const ORIGIN_TEXT: Record<string, string> = { SYNTHETIC_FIXTURE: "contrato sintético de teste" };

/** Linha "Perfil do contrato". O perfil é técnico e não diz se o contrato é legítimo. */
export function profileText(contract: AnalysisResult["contract"]): string {
  const status = contract?.profile_status;
  const profile = contract?.profile;
  // O cliente só mostra características do perfil quando o backend o aplicou (PROFILE_MATCHED).
  if (!profile || (status !== undefined && status !== "PROFILE_MATCHED")) {
    const detail = PROFILE_STATUS_TEXT[status ?? "NO_PROFILE"] ?? PROFILE_STATUS_TEXT.NO_PROFILE!;
    return `Sem perfil aplicado (${detail}).`;
  }
  const units = profile.decimals === null ? "" : `, ${profile.decimals} decimais`;
  const origin = profile.origin ? `, ${ORIGIN_TEXT[profile.origin] ?? profile.origin}` : "";
  // Resposta sem estado (versão anterior do backend): nada é dito sobre a conferência do código.
  const detail = status === undefined ? "" : `: ${PROFILE_STATUS_TEXT.PROFILE_MATCHED!}`;
  return `Perfil técnico ${profile.standard} (${profile.symbol}${units}${origin})${detail}. Perfil técnico não atesta legitimidade do contrato.`;
}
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
  // Símbolo e decimais só com o perfil aplicado pelo backend (PROFILE_MATCHED) e a quantidade já
  // formatada por ele; nos demais casos, a quantidade fica em unidades mínimas.
  const profiled = result.contract?.profile_status === "PROFILE_MATCHED" && !!result.contract.profile;
  const effect = call.semantic_type === "ALLOWANCE_SET"
    ? result.permissions?.find((p) => p.kind === "TOKEN_ALLOWANCE")?.amount
    : result.movements?.find((m) => m.kind === "TOKEN")?.amount;
  const converted = profiled && call.semantics_confirmed && !!effect?.display && !!effect.unit;
  const quantity = (suffix = "") => converted && effect
    ? formatAmount(effect)
    : `${groupDigits(param("amount"))} unidades mínimas${suffix}`;
  const conditional = (sentence: string) => unconfirmed
    ? `Se o contrato seguir o padrão ERC-20 (não confirmado): ${sentence}`
    : sentence.charAt(0).toUpperCase() + sentence.slice(1);
  const notInterpreted = "Os dados não puderam ser interpretados. Não assine sem entender o que está sendo pedido.";
  switch (call.decoding_status) {
    case "NO_OPERATION":
      return "Sem dados e sem valor: a transação não faz nada além de consumir taxa.";
    case "NATIVE_VALUE":
      return profiled
        ? `Envia ${formatNative(transaction.value)} para ${transaction.to}, que tem perfil técnico de contrato com código conferido: o contrato executa código ao receber.`
        : `Envia ${formatNative(transaction.value)} para ${transaction.to}. Sem perfil aplicado nem simulação, não dá para saber se o destino é uma conta ou um contrato.`;
    case "UNKNOWN_FUNCTION":
      return `A função ${call.selector ?? ""} está fora do catálogo. O que ela faz não é conhecido, e a VERITY não tenta adivinhar.`;
    case "DECODED":
      break;
    default:
      return notInterpreted;
  }
  switch (call.semantic_type) {
    case "ALLOWANCE_SET":
      return conditional(`autoriza ${param("spender")} a mover até ${quantity(" do seu token")} no futuro. Nada é transferido agora.`);
    case "TOKEN_TRANSFER":
      return conditional(`move ${quantity()} do seu saldo para ${param("to")}.`);
    case "DELEGATED_TRANSFER":
      return conditional(`move ${quantity()} de ${param("from")} para ${param("to")}, consumindo uma autorização dada a quem envia a transação.`);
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

const NOT_CONFIRMED = " Significado não confirmado: o contrato não tem perfil técnico aplicado.";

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

