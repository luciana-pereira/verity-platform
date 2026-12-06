// Textos determinísticos da interface (ADR-0007, ADR-0009, docs/product/product-brief.md).
// Nenhuma decisão é tomada aqui: os estados e motivos vêm do backend.
import type { InputType, VerificationState } from "./api";

export const STATE_LABEL: Record<VerificationState, string> = {
  RECOGNIZED: "Reconhecido no registro",
  NOT_RECOGNIZED: "Não reconhecido",
  UNABLE_TO_CONFIRM: "Não foi possível confirmar",
};

// Textos oficiais dos estados (product-brief.md, "Estados de linguagem").
export const STATE_TEXT: Record<VerificationState, string> = {
  RECOGNIZED:
    "Este identificador corresponde ao registro assinado consultado. Isso não garante a segurança de um investimento ou de toda a mensagem.",
  NOT_RECOGNIZED:
    "Não encontramos correspondência neste registro. Confirme por um canal oficial obtido independentemente.",
  UNABLE_TO_CONFIRM:
    "Não foi possível confirmar agora. Não prossiga com a autorização até verificar por outro canal.",
};

export const INPUT_TYPES: { value: InputType; label: string; placeholder: string }[] = [
  { value: "URL_ORIGIN", label: "Site (endereço completo)", placeholder: "https://banco.example" },
  { value: "DOMAIN", label: "Domínio", placeholder: "banco.example" },
  { value: "EMAIL", label: "E-mail", placeholder: "atendimento@banco.example" },
  { value: "PHONE_TEST", label: "Telefone (ambiente de teste)", placeholder: "+5511999990000" },
  { value: "INSTITUTION_REFERENCE_CODE", label: "Código de referência", placeholder: "Código fornecido pela instituição" },
  { value: "WALLET", label: "Carteira (endereço EVM)", placeholder: "0x…" },
];

// Redes para as evidências de carteira (leitura pública, ADR-0028). O servidor só consulta as que
// estiverem habilitadas e configuradas.
export const WALLET_NETWORKS: { chainId: number; label: string }[] = [
  { chainId: 1, label: "Ethereum" },
  { chainId: 137, label: "Polygon" },
  { chainId: 8453, label: "Base" },
];

// Limitações de evidência por item da mensagem; código desconhecido não é exibido.
export const EVIDENCE_LIMITATION_TEXT: Record<string, string> = {
  WALLET_NETWORK_NOT_SELECTED: "Nenhuma rede foi consultada para esta carteira porque nenhuma rede foi escolhida. Para ver evidências públicas de leitura, escolha a rede da carteira e verifique de novo.",
};

// E-mail (ADR-0028, D-D7): o que a VERITY verifica e o que não verifica. Textos fixos; a parte
// local do endereço nunca entra aqui. A caixa postal nunca é testada (sem SMTP nem envio).
export const EMAIL_EVIDENCE_TEXT = {
  title: "Este endereço de e-mail",
  format: "Formato aceito pelas regras da VERITY.",
  domainFound: (domain: string) => `O domínio ${domain} existe e respondeu no DNS.`,
  domainNotFound: (domain: string) => `O domínio ${domain} não foi encontrado no DNS.`,
  domainUnavailable: "Não foi possível consultar o DNS agora. Nada se conclui sobre o domínio.",
  domainNotQueried: "O DNS não foi consultado.",
  mxPublished: "Publicado: o domínio informa servidores de recebimento de e-mail.",
  mxNotPublished: "Não publicado: o domínio não informa servidores de recebimento de e-mail.",
  spfPublished: "Publicado.",
  spfNotPublished: "Não publicado.",
  dmarcPublished: "Publicado.",
  dmarcNotPublished: "Não publicado.",
  recordsUnknown: "Não consultado agora (DNS sem resposta). A falta de informação não indica que o registro não exista.",
  scope: (domain: string) => `Registros verificados no domínio registrável ${domain}. MX, SPF e DMARC são informativos e não comprovam quem usa o endereço.`,
  mailbox: "Não verificada. A VERITY não testa se a caixa postal existe nem envia mensagens.",
  ownerUnproven: "O domínio não identifica a pessoa ou a instituição dona deste endereço. A identidade não foi comprovada.",
  ownerDomainHolder: "O titular do domínio aparece acima, mas isso não comprova quem usa este endereço.",
  noMatch: "Este endereço não consta do registro assinado. Isso não quer dizer que o endereço seja inválido nem que não exista.",
};

export const INPUT_TYPE_LABEL: Record<string, string> = {
  URL_ORIGIN: "Site",
  DOMAIN: "Domínio",
  EMAIL: "E-mail",
  PHONE_TEST: "Telefone (teste)",
  INSTITUTION_REFERENCE_CODE: "Código de referência",
  WALLET: "Carteira",
};

// Todos os motivos de apps/backend/src/verity/trust/domain/reason_codes.py.
export const REASON_TEXT: Record<string, string> = {
  EXACT_MATCH: "Correspondência exata com um canal ativo do registro.",
  NO_MATCH: "Nenhuma correspondência no registro consultado.",
  CHANNEL_REVOKED: "O canal consta do registro, mas foi revogado.",
  ENTRY_EXPIRED: "O canal consta do registro, mas a vigência dele terminou.",
  ENTRY_NOT_YET_VALID: "O canal consta do registro, mas ainda não está vigente.",
  SIGNATURE_INVALID: "A assinatura do registro não confere.",
  KEY_UNKNOWN: "O registro foi assinado por uma chave que não está entre as âncoras de confiança.",
  KEY_REVOKED: "A chave que assinou o registro foi revogada.",
  REGISTRY_EXPIRED: "O registro assinado expirou.",
  REGISTRY_NOT_YET_VALID: "O registro assinado ainda não está vigente.",
  VALIDITY_TOO_LONG: "A vigência do registro passa do máximo permitido.",
  CLOCK_SKEW_DETECTED: "A data de emissão do registro está no futuro.",
  ROLLBACK_DETECTED: "Foi apresentado um registro mais antigo que o último aceito.",
  SEQUENCE_CONFLICT: "Há dois registros diferentes com a mesma sequência.",
  SCHEMA_INVALID: "O registro não está no formato esperado.",
  REVOCATION_STATE_INCONSISTENT: "O estado de revogação do registro é inconsistente.",
  CACHE_EXPIRED: "A cópia local do registro expirou e não pôde ser atualizada.",
  REGISTRY_UNAVAILABLE: "O registro de confiança não está disponível.",
  TIMEOUT: "A consulta passou do tempo limite.",
  INPUT_INVALID: "O valor informado não é válido para este tipo.",
  UNSUPPORTED_SCHEME: "O tipo de endereço não é aceito na verificação.",
  USERINFO_PRESENT: "O endereço tem usuário ou senha antes do domínio, recurso comum em links enganosos.",
  NORMALIZATION_FAILED: "Não foi possível interpretar o valor informado.",
  INPUT_TYPE_NOT_SUPPORTED: "Este tipo de identificador ainda não é verificado.",
  ADDRESS_CHECKSUM_INVALID: "O endereço da carteira não tem a verificação EIP-55 (letras maiúsculas e minúsculas) válida. Confira se foi copiado sem alterações; ele não é corrigido automaticamente.",
  CHAIN_ID_REQUIRED: "Para verificar uma carteira, informe a rede: o mesmo endereço pode existir em redes diferentes.",
  NO_IDENTIFIER_FOUND: "Nenhum identificador verificável foi encontrado na mensagem.",
  SCHEME_ASSUMED: "O endereço apareceu sem o esquema e foi verificado como https.",
  IDENTIFIERS_TRUNCATED: "A mensagem tem mais identificadores que o limite; só os primeiros foram verificados.",
  CODE_CHANNEL_MISMATCH: "O código de referência não está vinculado ao canal encontrado na mesma mensagem.",
  LOOKALIKE_SUSPECTED: "O endereço se parece com um canal do registro, mas não é igual.",
  MIXED_SCRIPT: "O endereço mistura alfabetos diferentes (por exemplo, latino e cirílico).",
};

// Sinais adicionais: nunca mudam o estado calculado, mas pedem destaque.
export const WARNING_REASONS = new Set(["LOOKALIKE_SUSPECTED", "MIXED_SCRIPT", "USERINFO_PRESENT"]);

export function reasonText(code: string): string {
  return REASON_TEXT[code] ?? "Motivo informado pelo serviço.";
}

export const DISCLAIMER =
  "A verificação confirma se um canal consta do registro assinado. Ela não garante que uma mensagem, um investimento ou uma operação seja segura.";

export function rateLimitedText(retryAfterSeconds: number | null): string {
  const wait = retryAfterSeconds === null ? "alguns segundos" : `${retryAfterSeconds} segundos`;
  return `Você fez muitas consultas em pouco tempo. Aguarde ${wait} e tente novamente. Nenhuma verificação foi feita agora, e isso não é um resultado sobre a sua mensagem.`;
}
export const UNAVAILABLE_TEXT =
  "O serviço de verificação não respondeu. Não prossiga até confirmar por um canal oficial obtido de forma independente.";
