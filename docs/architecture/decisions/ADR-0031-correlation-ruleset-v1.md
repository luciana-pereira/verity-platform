# ADR-0031: CorrelationRuleSet v1
- Status: Accepted (2026-12-04). Implementado em `trust/domain/correlation.py` e testado.
- Data: 2026-12-04
- Relacionados: ADR-0009, ADR-0028.

## Decisão
Regras determinísticas, versionadas (`correlation-v1`) e sem estado. Nenhuma produz `RECOGNIZED`, legitimidade, segurança ou fraude. Ausência de evidência é "não informado".

| Regra | Condição | Efeito |
|---|---|---|
| C-01 | O canal bate exatamente com o registro | `RECOGNIZED` (o veredito existente, sem mudança) |
| C-02 | O domínio registrável bate com uma entrada ativa do registro, mas o canal não | Sinal `SAME_REGISTRABLE_DOMAIN_AS_REGISTERED`; o estado continua o do registro |
| C-03 | RDAP informa titular PJ com CNPJ válido | `HOLDER_IDENTIFIED`; sem isso, `DOMAIN_ACTIVE_HOLDER_UNDISCLOSED` |
| C-04 | O CNPJ do titular existe na base local CVM/BCB | `HOLDER_IN_OFFICIAL_BASE`; não existe: `HOLDER_NOT_IN_LOADED_BASES`; base vazia ou com falha: `CORROBORATION_UNAVAILABLE` |
| C-06 | Nome de marca da lista do ADR-0023 dentro do rótulo, ou a uma edição dele, fora dos domínios da marca | `BRAND_NAME_IN_UNRELATED_DOMAIN` ou `LOOKALIKE_OF_BRAND`. Tokens com menos de 4 letras são ignorados. |
| C-07 | Registro há menos de 30 dias | `RECENTLY_REGISTERED` |
| C-08 | Domínio no feed local | `LISTED_IN_THREAT_FEED` |
| C-09 | Titular corroborado e, ao mesmo tempo, nome que imita uma marca | `EVIDENCE_CONFLICT`; nenhuma versão prevalece |
| C-10 | Fonte indisponível, inválida ou limitada | `completeness: PARTIAL`, com a fonte listada |
| C-11 | Categoria restrita do `.br` (`gov.br`, `b.br` e outras) | `RESTRICTED_CATEGORY_DOMAIN`, informativo |
| C-12 | DNS informa NXDOMAIN | `DOMAIN_DOES_NOT_RESOLVE`, informativo |
| C-13 | Endereço com código; contrato publicado no Sourcify | `ADDRESS_IS_CONTRACT`, `CONTRACT_SOURCE_PUBLISHED` (auxiliar) |
| C-14 | Pix com CRC inválido; chave pessoal (CPF, telefone, e-mail) | `PIX_CRC_INVALID`, `PIX_KEY_IS_PERSONAL` |

Quando o host é o canal exato do registro, a regra C-06 não se aplica.

## Pendências
O limite de 30 dias e os pesos ainda não foram medidos com corpus rotulado (V-08). Os sinais são informativos até essa medição.
