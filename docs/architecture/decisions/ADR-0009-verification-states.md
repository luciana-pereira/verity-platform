# ADR-0009: Vocabulário e semântica dos estados de verificação
- Status: Accepted
- Data: 2026-11-28
## Contexto
Durante o planejamento surgiram nomes alternativos para os estados (`OFFICIAL`, `UNABLE_TO_VERIFY`). Nomes diferentes entre API, interface, testes e documentação geram interpretação errada. Um termo como `OFFICIAL` sugere endosso da organização ou segurança do investimento, quando a verificação só prova correspondência com um registro assinado.
## Decisão
Os únicos estados externos de verificação de Trust & Identity são:
- `RECOGNIZED`: um registro assinado, vigente, com sequência aceita e não revogado contém correspondência exata do identificador normalizado.
- `NOT_RECOGNIZED`: o registro consultado é válido, mas não contém o identificador. Ausência no registro não é prova de fraude ou golpe.
- `UNABLE_TO_CONFIRM`: não foi possível concluir com segurança. Inclui assinatura inválida, chave desconhecida ou revogada, registro expirado ou ainda não vigente, rollback de sequência, revogação inconsistente, cache expirado, entrada impossível de normalizar, timeout e indisponibilidade de serviço.
Regras:
1. Falha nunca produz `RECOGNIZED`. Na dúvida entre estados, prevalece `UNABLE_TO_CONFIRM`.
2. Erros não são colapsados em `NOT_RECOGNIZED`; esse estado exige registro válido consultado.
3. Toda resposta inclui `reason_codes`, `registry_version`, `checked_at` e a próxima ação segura.
4. Os nomes são idênticos em API, eventos, código, testes, mensagens da Lina e documentação. Traduções mudam só o texto exibido, nunca o identificador.
5. Proibido apresentar sinônimos como `OFFICIAL`, `VERIFIED`, `SAFE`, `FRAUD` ou `SCAM`.
## Consequências
- Mantém o vocabulário já usado em `blueprint.md` §5, `product-brief.md` e `specs/trust-verification/requirements.md`; esses documentos não precisam de alteração.
- Testes de contrato devem verificar que cada falha conhecida resulta em `UNABLE_TO_CONFIRM`.
- Textos de interface precisam deixar claro que `RECOGNIZED` não garante a segurança de um investimento ou de toda a mensagem.
## Nota de esclarecimento — 2026-11-28 (decisões Q-TR-1, Q-TR-2, Q-ARCH-2)
Esta nota acrescenta regras sem alterar as decisões acima.
- **Entrada revogada ou fora da vigência individual** dentro de um registro válido gera `NOT_RECOGNIZED`, com `CHANNEL_REVOKED`, `ENTRY_EXPIRED` ou `ENTRY_NOT_YET_VALID`. A definição de `NOT_RECOGNIZED` passa a ser: o registro consultado é válido e não contém entrada `ACTIVE` e vigente para o identificador.
- **Registro inteiro expirado, ainda não vigente, com validade acima do máximo, assinatura inválida ou atualidade não comprovada** gera `UNABLE_TO_CONFIRM`.
- Validade máxima inicial do registro de 24 horas e TTL de cache de 5 minutos são parâmetros de projeto configuráveis, não garantias medidas (`specs/trust-verification/design.md`).
- **Mensagem colada (`MESSAGE_TEXT`)**: a mensagem como um todo nunca recebe estado positivo; cada identificador extraído recebe seu próprio estado. Se nenhum identificador for encontrado, o resultado é `UNABLE_TO_CONFIRM` com `NO_IDENTIFIER_FOUND`, o que não indica fraude.
- **Código de referência institucional (`INSTITUTION_REFERENCE_CODE`)**: `RECOGNIZED` significa apenas que o código consta do registro; não prova que a mensagem que o contém veio da instituição.

## Nota — 2026-12-02 (decisão D1: completude e sinais de ameaça)
Esta nota acrescenta campos sem alterar os três estados nem as regras acima.
- Os únicos estados de veredito continuam `RECOGNIZED`, `NOT_RECOGNIZED` e `UNABLE_TO_CONFIRM`. Não são criados estados como `OFFICIAL_CHANNEL_VERIFIED`, `HIGH_RISK`, `REPORTED_MALICIOUS`, `PARTIAL_ANALYSIS`, `SIGNATURE_INVALID`, `REGISTRY_EXPIRED` ou `INVALID_INPUT`.
- **Reconhecimento institucional e avaliação de risco são dimensões distintas.** O estado diz só se o registro assinado reconhece o identificador. O risco aparece em campos separados, sem mudar o estado.
- Campos novos da resposta (propostos; implementação futura):
  - `completeness`: `COMPLETE` ou `PARTIAL`. `PARTIAL` quando alguma fonte consultada falhou ou não foi consultada; lista as fontes indisponíveis com o horário da tentativa.
  - `threat_signals`: lista de sinais com tipo, fonte, horário e referência da evidência (por exemplo, ocorrência em lista de ameaças, permissão de alto risco). Um sinal exige evidência concreta de fonte nomeada; a ausência de sinal não significa segurança.
- Correspondência com os termos que surgiram no planejamento: `OFFICIAL_CHANNEL_VERIFIED` = `RECOGNIZED`; `SIGNATURE_INVALID` e `REGISTRY_EXPIRED` = `UNABLE_TO_CONFIRM` com o motivo já existente; `INVALID_INPUT` = `UNABLE_TO_CONFIRM` com `INPUT_INVALID`; `PARTIAL_ANALYSIS` = `completeness: PARTIAL`; `REPORTED_MALICIOUS` e `HIGH_RISK` = `threat_signals`.
- Falha de fonte externa nunca vira `RECOGNIZED` e não vira `NOT_RECOGNIZED` por si só (o estado `NOT_RECOGNIZED` continua exigindo registro válido consultado). Nenhum texto de interface chama alguém ou algo de fraude ou golpe.

## Emenda — 2026-12-04 (ADR-0028: Roteador Unificado de Entidades)
- Os três estados continuam sendo o único veredito, sempre calculado de forma local no registro assinado. Nenhuma fonte externa produz `RECOGNIZED`.
- Duas dimensões novas e separadas ficam no bloco aditivo `identification`, nunca como estado:
  - identificação técnica do domínio: `HOLDER_IDENTIFIED`, `DOMAIN_ACTIVE_HOLDER_UNDISCLOSED`, `DOMAIN_NOT_FOUND`, `IDENTIFICATION_UNAVAILABLE`, `NOT_REQUESTED`;
  - corroboração institucional: `HOLDER_IN_OFFICIAL_BASE`, `HOLDER_NOT_IN_LOADED_BASES`, `CORROBORATION_UNAVAILABLE`, `NOT_APPLICABLE`.
- Selo (`SEAL`): o estado é o da entrada apontada no registro vigente, depois de conferida a assinatura do selo. Código de sessão: `UNABLE_TO_CONFIRM` com `INPUT_TYPE_NOT_SUPPORTED`.
