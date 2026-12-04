# Threat Model — versão inicial

> **Nota normativa (2026-12-02):** Edital nº 01/2026, **Versão 2** (30/11/2026), itens 4.5 e 20.2 e Anexo I - D-10. A equipe é responsável por montar e executar seu próprio laboratório isolado, utilizando aplicação fictícia própria ou aplicação de treinamento open source. Toda massa de teste será sintética. Nenhum sistema real da GLINA, da Plataforma, de outras equipes ou de terceiros poderá ser testado. Onde este documento mencionar "laboratório oficial", `pending official lab` ou "alvo da organização" (texto da Versão 1, que não é mais regra), leia-se o laboratório da equipe (OWASP Juice Shop por digest, em `lab/`); isso não é bloqueio. Ver ADR-0006 e D-D10-1 em `docs/architecture/decision-register.md`.

## Ativos

- Chave privada de assinatura e cadeia de confiança da chave pública.
- Integridade, sequência e validade do registro.
- Sessões e permissões administrativas.
- Evidências e trilha de auditoria.
- Configuração do endpoint EVM local.
- Dados sintéticos e credenciais descartáveis do laboratório.

## Fronteiras de confiança

1. Navegador ↔ API pública.
2. Operador administrativo ↔ publicação/revogação do registro.
3. Serviço de aplicação ↔ serviço de assinatura.
4. Backend ↔ nó Anvil local.
5. Aplicação principal ↔ laboratório isolado.
6. Código e dependências de terceiros ↔ pipeline CI.

## Abusos a considerar

- Adulteração, replay ou rollback de registro.
- Uso indevido de privilégios administrativos.
- Exposição ou reutilização de sessão.
- Entrada malformada, abuso de endpoint e enumeração.
- RPC configurado para rede não permitida.
- Logs contendo segredos ou dados pessoais.
- Falso positivo que acusa indevidamente um canal; falso negativo que dá confiança indevida.
- Isolamento inadequado entre lab e aplicação principal.

## Controles e evidências

Para cada ameaça, ligar controle a teste automatizado, revisão ou evidência manual. Usar OWASP ASVS 5.0.0 como catálogo de requisitos aplicáveis, sem declarar conformidade integral. Registrar requisito, status (`implemented`, `partial`, `not_implemented`, `not_applicable`), teste e evidência.

## Risco residual

Este documento é um modelo inicial para o protótipo, não uma avaliação independente nem certificação. Atualizar após implementação e revisão.

---
# Análise STRIDE (Lote 2, planned)
Complementa as seções acima sem substituí-las. Todos os controles estão `planned`. Referências: `docs/architecture/c4.md`, `docs/architecture/deployment.md`, `docs/architecture/sequences.md`, `docs/architecture/data-model.md`, `docs/domain/*.md`.

Este documento descreve ameaças e controles defensivos. Não contém instruções de exploração, e nenhum teste ofensivo é realizado fora do laboratório oficialmente autorizado (ADR-0006).

## Fronteiras de confiança numeradas
As fronteiras 1 a 6 da seção acima recebem os identificadores TB-1 a TB-6, na mesma ordem. Duas fronteiras são acrescentadas:
- **TB-7:** distribuição do registro assinado e bootstrap das âncoras de confiança para navegadores e verificadores externos.
- **TB-8:** estação do custodiante (Offline Signer, Q-ARCH-1) ↔ API.

## Atores
| Ator | Confiança | Observação |
|---|---|---|
| Investidor anônimo | Não confiável | Pode enviar qualquer entrada |
| Atacante externo | Hostil | Cria canais falsos, tenta replay, abuso de API, phishing |
| Operadores autenticados (`OPERATOR`, `PUBLISHER`, `KEY_CUSTODIAN`) | Parcialmente confiáveis | Sujeitos a erro, coerção ou sessão roubada; separação de funções |
| Equipe de incidente e `SECURITY_ANALYST` | Parcialmente confiáveis | Ações auditadas |
| `ADMIN` | Parcialmente confiável | Atribui papéis; não acumula os demais |
| `AUDITOR` | Leitura | Sem escrita |
| Dependências de terceiros e CI | Não confiáveis por padrão | Cadeia de suprimentos |
| Laboratório | Hostil por definição | Alvo vulnerável isolado |

## Entradas e saídas
| Entrada | Fronteira | Validação planejada |
|---|---|---|
| URL, identificador, texto de mensagem | TB-1 | Schema, limites de tamanho, normalização ADR-0010, rate limit |
| Requisição de transação sintética | TB-1 | Chain ID 31337, checksum, limite de calldata |
| Login e ações administrativas | TB-2 | Sessão opaca, CSRF, RBAC no servidor (ADR-0011) |
| Assinatura enviada pelo custodiante | TB-8 | Verificação Ed25519 contra o payload aprovado |
| Documento de registro obtido pelo verificador | TB-7 | SQ-03 completo |
| Respostas JSON-RPC do Anvil | TB-4 | ACL com validação de tipos e timeouts |
| Resultados exportados do laboratório | TB-5 | ACL, varredura de segredos, `SECURITY_ANALYST` |

| Saída | Fronteira | Proteção planejada |
|---|---|---|
| Resultado de verificação | TB-1 | Estado, `reason_codes`, versão e horário; sem detalhes internos |
| Registro assinado e âncoras | TB-7 | Assinatura, sequência, vigência |
| Evidências públicas | TB-1 | Somente projeção sanitizada (CQ-02) |
| Logs e eventos | Interna | Sanitização, sem identificador bruto nem texto de mensagem |

## Fluxo de dados

```mermaid
flowchart LR
  INV([Investidor]) -- TB-1 --> WEB[Web App]
  WEB -- TB-1 --> API[API Backend]
  ADM([Operadores]) -- TB-2 --> API
  CUS([Custodiante + Offline Signer]) -- TB-8 --> API
  API --> DB[(Banco)]
  API --> EVS[(Evidence store)]
  API -- TB-4 --> AN[(Anvil)]
  API -- TB-7 --> PUB[Registro público] -- TB-7 --> EXT([Verificadores externos])
  LAB[(Laboratório)] -. TB-5 exportação manual .-> API
  CI[CI e dependências] -- TB-6 --> API
```

## Ameaças STRIDE
Legenda: **S** Spoofing, **T** Tampering, **R** Repudiation, **I** Information disclosure, **D** Denial of service, **E** Elevation of privilege.

| ID | STRIDE | Fronteira | Cenário | Impacto | Requisitos e controles (planned) | Rastreabilidade |
|---|---|---|---|---|---|---|
| T-01 | S, E | TB-3, TB-8 | Comprometimento da chave privada de assinatura | Atacante publica registro falso aceito como válido | Chave fora do processo web (Q-ARCH-1), fora do Git e de imagens; aprovação dupla; revogação de chave e nova âncora por canal independente | ADR-0003, `key-management.md`, UC-TR-06, SQ-06 |
| T-02 | T | TB-7 | Adulteração do documento do registro em trânsito ou no armazenamento | Entradas falsas ou removidas | Verificação Ed25519 sobre bytes JCS antes de usar qualquer campo | ADR-0003, ADR-0010, FR-TR-01, I-TR-06, SQ-03 |
| T-03 | T | TB-7 | Replay ou rollback para versão antiga e válida do registro (por exemplo, anterior a uma revogação) | Canal revogado volta a parecer reconhecido | Marca d'água de sequência, detecção de equivocação, `expires_at` curto | FR-TR-02, FR-TR-07, I-TR-09, AC-TR-04 |
| T-04 | T, I | TB-7 | Cache desatualizado apresentado como confirmação atual | Confiança indevida após revogação | Validade do cache = min(TTL, `expires_at`); cache expirado gera `CACHE_EXPIRED` | I-TR-10, QA-AV-01, Q-TR-2 |
| T-05 | S | TB-1 | Domínio parecido, homógrafo IDN, subdomínio enganoso ou URL com `userinfo` | Falso positivo: canal falso tratado como reconhecido | Normalização ADR-0010, comparação exata por origem, `LOOKALIKE_SUSPECTED`, `USERINFO_PRESENT` | ADR-0010, FR-TR-05, I-TR-11, AC-TR-07 |
| T-06 | S | TB-1 | Phishing que usa `NOT_RECOGNIZED` ou `RECOGNIZED` fora de contexto (captura de tela, mensagem "verificado pela VERITY") | Usuário confia em afirmação que a VERITY não fez | Resultado sempre com versão e horário; textos explicam o limite de `RECOGNIZED`; Lina nunca é selo | ADR-0007, ADR-0009, `product-brief.md` |
| T-07 | I | TB-1 | Falso negativo comunicado como acusação (`NOT_RECOGNIZED` lido como golpe) | Dano a canal legítimo não registrado | Texto sem palavras de fraude; orientação de canal independente | ADR-0009, FR-TR-06, AC-TR-02 |
| T-08 | S, E | TB-2 | Roubo, fixação ou reutilização de sessão administrativa | Publicação ou revogação indevida | Cookie `__Host-` `HttpOnly` `Secure` `SameSite=Strict`, rotação no login, expiração por inatividade e absoluta, revogação no servidor | ADR-0011, QA-SEC-03 |
| T-09 | E | TB-2 | CSRF em ação administrativa | Ação executada sem intenção do operador | Token CSRF sincronizado e `SameSite` | ADR-0011 |
| T-10 | E | TB-2 | Operador com papel indevido ou abuso de privilégio interno | Revogação ou publicação maliciosa | RBAC no servidor, separação de funções, checagem dupla em revogação vinda de Incident Response | `context-map.md` (papéis), FR-IR-03, AC-IR-01 |
| T-11 | R | TB-2 | Operador nega ter publicado ou revogado | Perda de responsabilização | Auditoria encadeada com ator, ação e checkpoints assinados | ADR-0012, QA-SEC-06 |
| T-12 | T | Interna | Alteração ou truncamento da auditoria por quem tem acesso ao banco | Ocultação de ações | Cadeia de hash, checkpoints assinados com chave separada e exportados fora do banco; ancoragem independente como evolução | ADR-0012 |
| T-13 | T | TB-1 | Manipulação da transação: a calldata analisada difere da que a carteira vai assinar | Usuário aprova algo diferente do analisado | Exibir `to`, selector, parâmetros e `value` para comparação; avisar que a análise vale só para os dados enviados | FR-TX-07, `transaction-intelligence.md` |
| T-14 | T, I | TB-4 | Simulação reporta sucesso ou delta que não ocorreu (nó indisponível, revert não executado) | Confiança falsa no efeito da transação | `SIMULATION_UNAVAILABLE` em qualquer falha; verificação do revert; nada inferido | ADR-0005, FR-TX-08, I-TX-10, I-TX-11, QA-OB-04 |
| T-15 | T | TB-4 | Estado de uma simulação vaza para a próxima | Resultados incorretos entre usuários | Snapshot e revert por execução; falha no revert descarta o resultado e reinicia o nó | AC-TX-06, I-TX-11 |
| T-16 | S, E | TB-4 | Configuração aponta o adaptador para RPC externo ou rede pública | Interação com rede real | Allowlist de endpoint e chain ID validada em runtime; rede `evm_net` interna | ADR-0005, FR-TX-06, QA-SEC-05, DP-02 |
| T-17 | I | TB-1 | `approve` ilimitado ou `setApprovalForAll` explicado como inofensivo | Usuário concede permissão total sem perceber | Achados `UNLIMITED_ALLOWANCE` e `OPERATOR_ALL_APPROVAL`; nenhum nível "seguro" | I-TX-05 a I-TX-07, AC-TX-01, AC-TX-03 |
| T-18 | D | TB-1 | Abuso de rotas públicas (volume, payload grande, mensagens com muitos identificadores) | Indisponibilidade da demo | Rate limit por IP, limites de payload e de identificadores por mensagem, timeouts | Blueprint §9, QA-PF-04 |
| T-19 | I | TB-1 | Enumeração do registro ou detalhes internos em erros | Mapeamento facilitado para atacante | Erros genéricos externamente; resposta sem lista de entradas parecidas | Blueprint §5, `trust-identity.md` §10 |
| T-20 | I | Interna | Segredos, tokens, PII ou texto de mensagem em logs e eventos | Vazamento | Sanitização de logs, eventos com dados mínimos, mensagem nunca persistida | QA-SEC-07, `data-model.md` §6, SQ-02 |
| T-21 | T | TB-1 | Texto de mensagem colado é renderizado como HTML | Execução de script no navegador do usuário | Tratar todo texto do usuário como dado; sem renderização HTML | SQ-02 |
| T-22 | E, I | TB-5 | Falta de isolamento do laboratório (rede, volume, credencial) | Comprometimento da aplicação a partir do alvo | Projeto Compose separado, sem recurso compartilhado, evidência de isolamento antes do primeiro achado | ADR-0006, FR-LAB-02, I-SA-03, DP-03 |
| T-23 | T | TB-5 | Teste contra alvo não autorizado | Violação das regras do desafio e da lei | Alvo único: laboratório isolado da equipe (Juice Shop por digest); guarda em `lab/tests/conftest.py` recusa outro host; massa sintética; achado `LAB` só contra esse alvo | ADR-0006, FR-LAB-01, FR-LAB-04, I-SA-01 |
| T-24 | T, E | TB-6 | Dependência comprometida ou vulnerável | Execução de código malicioso | Versões fixadas, auditoria de dependências, CI bloqueando críticos, revisão de novas dependências | Blueprint §9, QA-SEC-08 |
| T-25 | T | Interna | Manipulação do relógio do servidor | Registro expirado aceito ou válido rejeitado | `ClockPort` único; fonte de tempo do host sincronizada; limites de tolerância documentados no Lote 3 | I-TR-02, I-TR-06 |
| T-26 | S | TB-7 | Âncora de confiança falsa entregue ao verificador no bootstrap | Verificador aceita chave do atacante | Chave pública fixada no build do frontend e publicada em canal independente; rotação só por declaração assinada | ADR-0003, SQ-06, Q-ARCH-4 |
| T-27 | D | Interna | Incidente: revogação emergencial atrasada por indisponibilidade de Trust ou perda de evento | Canal falso continua reconhecido por mais tempo | Ação `FAILED`/`IN_PROGRESS` visível, nova tentativa idempotente, reconciliação | I-IR-04, SQ-08, Q-ARCH-6 |

## Requisitos de segurança derivados
Os requisitos derivados são as colunas "Requisitos e controles" acima. Eles serão consolidados no catálogo de controles do Lote 5 (`docs/security/security-controls.md`) e na matriz de rastreabilidade do Lote 9. Nenhum está implementado.

## Questões abertas do threat model
- **Q-TM-1 (decidida em 2026-11-28, Lote 5):** status unificados como `planned`, `partial`, `implemented`, `not_applicable`, `out_of_scope` e `pending official lab` (`docs/security/security-controls.md`, seção "Status documental"). O termo `not_implemented`, usado na seção "Controles e evidências" acima, vira `planned` quando há intenção de implementar e `out_of_scope` quando não há. O texto original daquela seção foi mantido como registro histórico.
- **Q-TM-2 (decidida em 2026-11-28):** tolerância inicial de 60 s, somente em `not_before` e `issued_at`; `expires_at` estrito (`specs/trust-verification/design.md` §6.2). Parâmetro documentado e sujeito a teste, não garantia.
- **Atualização de 2026-11-28 (Lote 3):** T-01 passa a ser mitigada pelo Offline Signer (ADR-0013) e pela aprovação dupla (ADR-0014); T-03 também pela marca d'água por época; T-27 pela outbox (ADR-0015). Novos riscos registrados em `specs/trust-verification/design.md` §13: reutilização de código de referência em mensagem falsa e janela de replay de até 24 h para verificador sem histórico.

## Ameaças adicionais de Transaction Intelligence (Lote 4, planned)
Complementa T-13 a T-17. Referência: `specs/transaction-intelligence/design.md`.

| ID | STRIDE | Fronteira | Cenário | Impacto | Requisitos e controles (planned) | Rastreabilidade |
|---|---|---|---|---|---|---|
| T-28 | S, I | TB-1 | Seletor compartilhado entre padrões: `approve` de ERC-721 interpretado como quantidade de ERC-20 | Explicação errada da permissão concedida | Catálogo fechado; semântica só com perfil de contrato; sem perfil, `UNDETERMINED` | ADR-0016, FR-TX-09, I-TX-15, R-TX-013 |
| T-29 | T | TB-4 | Contrato com comportamento divergente do nome da função ou que emite eventos falsos | Usuário confia em descrição que não corresponde ao efeito | Delta por leitura de estado; comparação com tipo semântico e eventos | I-TX-17, R-TX-018, R-TX-019 |
| T-30 | S | TB-1 | Phishing por assinatura fora da cadeia (`permit`, EIP-712, Permit2), sem transação | Permissão concedida sem passar pela análise | Fora do catálogo v1; interface informa a limitação | Design §10, Q-TX-6 |
| T-31 | S | TB-1 | Contrato declara símbolo ou `decimals` enganosos | Valor exibido diferente do real | Símbolo e `decimals` vêm do perfil do catálogo, nunca do contrato; sem perfil, unidade-base | Design §2.5, I-TX-04 |
| T-32 | D | TB-4 | Transações pesadas ou volume de pedidos esgotam o simulador | Indisponibilidade da simulação | Limite de gás, timeouts, fila serializada, rate limit e recursos do container | P-TX-05 a P-TX-08, P-TX-11, P-TX-12, I-TX-16 |
| T-33 | I | TB-1 | Resultado de simulação lido como garantia do que acontecerá na rede real | Confiança indevida | Modo `SIMULATED` sempre rotulado com limitações; texto proíbe "garante" | FR-TX-07, design §10 |
| T-34 | T | TB-4 | Simulações simultâneas interferem no snapshot uma da outra | Delta incorreto atribuído a outra análise | Execução serializada; conferência do revert | I-TX-16, AC-TX-18, complementa T-15 |
| T-35 | I | TB-1 | Ausência de evidência (regra não avaliada, simulação indisponível) apresentada como resultado favorável | Falsa sensação de segurança | `NOT_EVALUATED` explícito; `SIMULATION_UNAVAILABLE` como `UNDETERMINED`; sem nível `SAFE` | FR-TX-11, I-TX-14, R-TX-020 |

## Ameaças adicionais de autenticação, entrada e auditoria (Lote 5, planned)
Referência: `specs/security-lab/design.md`; controles em `docs/security/security-controls.md`.

| ID | STRIDE | Fronteira | Cenário | Impacto | Requisitos e controles (planned) | Rastreabilidade |
|---|---|---|---|---|---|---|
| T-36 | S | TB-2 | Tentativas em massa de senha contra contas administrativas | Tomada de conta | Atraso crescente por conta, limite por IP, senha longa, MFA proposta | SC-08, SC-15, P-SEC-05, Q-SEC-1 |
| T-37 | I | TB-2 | Enumeração de contas por mensagem ou tempo de resposta do login | Lista de alvos para ataque | Mensagem única, tempo semelhante com hash fictício, `403` uniforme | SC-16, design C.5 |
| T-38 | E | TB-2 | `ADMIN` atribui papéis a si mesmo ou concentra papéis privilegiados | Contorno da separação de funções | SoD-03, SoD-04, auditoria de mudança de papel | SC-05, Q-SEC-2 |
| T-39 | T | Interna | Comprometimento da chave de checkpoint de auditoria | Checkpoints forjados ocultam alterações | Chave offline, custodiante diferente do registro, rotação, recuperação a partir do último checkpoint confiável | SC-18, design E.2, ADR-0012 (nota) |
| T-40 | T | Interna | Injeção de quebras de linha ou caracteres de controle em logs | Registros falsos ou ilegíveis | Logs estruturados com escape de controle | SC-17 |
| T-41 | T, D, E | TB-2 | Arquivo de evidência malicioso (compactado expansivo, SVG com script, tipo disfarçado) | Indisponibilidade ou script no navegador do operador | Lista de tipos, conferência de bytes, sem compactados e SVG, download como anexo, `nosniff` | SC-14, P-SEC-10 |
| T-42 | D, T | TB-1 | JSON com aninhamento profundo, chaves duplicadas ou números enormes | Indisponibilidade ou interpretação ambígua | Limites de profundidade e itens, chaves duplicadas rejeitadas, inteiros grandes como texto | SC-12, P-SEC-09, ADR-0010 |
| T-43 | E | TB-2 | Sessão administrativa aberta usada por terceiro para ação crítica | Publicação ou revogação indevida | Reautenticação recente, CSRF com conferência de `Origin`, expiração por inatividade | SC-10, SC-11, P-SEC-01, P-SEC-03 |

## Ameaças adicionais de Incident Response (Lote 6, planned)
Referência: `specs/incident-response/design.md`.

| ID | STRIDE | Fronteira | Cenário | Impacto | Requisitos e controles (planned) | Rastreabilidade |
|---|---|---|---|---|---|---|
| T-44 | T, R | Interna | Incidente encerrado com revogação apenas solicitada ou não verificada | Canal ou chave comprometidos continuam reconhecidos | Rastreamento até `VERIFIED`; critérios CL-03 e CL-04 bloqueiam o encerramento; a exceção `RISK_ACCEPTED` não conta como verificada e força o resultado `CLOSED_WITH_ACCEPTED_RISK`, nunca `RESOLVED` (decisão Q-IR-2) | FR-IR-08, FR-IR-12, I-IR-13, I-IR-14, I-IR-18, SC-34, SC-40 |
| T-45 | T | Interna | Evidência alterada, substituída ou perdida durante ou depois do incidente | Conclusões sem base verificável | Hash na coleta, cadeia de custódia, reconferência no acesso e no encerramento, retenção, checkpoint assinado | FR-IR-09, I-IR-15, I-IR-16, SC-35 |
| T-46 | D, R | Interna | Alerta recebido e ignorado, sem dono nem decisão | Incidente real não tratado | Sinal com dono obrigatório, prazo de triagem, destaque de vencidos | FR-IR-07, I-IR-12, P-IR-01, SC-36 |
| T-47 | S | TB-1 | Atacante imita uma comunicação de incidente da VERITY para pedir credenciais ou assinaturas | Phishing apoiado no próprio incidente | Comunicação só por canal independente, modelos aprovados que nunca pedem credenciais, códigos ou assinaturas | FR-IR-05, I-IR-11, SC-37 |
| T-48 | I | Interna | Coleta excessiva de dados pessoais em evidências | Exposição de terceiros | Coleta mínima, remoção antes do armazenamento, acesso restrito ao original | FR-IR-06, SC-38 |
| T-49 | R, E | Interna | Comandante encerra incidente para ocultar falhas, ou declara falso alarme indevidamente | Perda de responsabilização | Critérios CL-01 a CL-09, checkpoint assinado por custodiante distinto, confirmação obrigatória de falso alarme por segunda pessoa independente (decisão Q-IR-3), equipe mínima de três pessoas com segregação (decisão Q-IR-6), ampliada por cenário e com SoD-IR-05 impedindo que o comandante, o aprovador de risco ou o confirmador de falso alarme assine o checkpoint (decisão Q-IR-7) | FR-IR-11, FR-IR-13, FR-IR-14, I-IR-17, I-IR-19, I-IR-20, SC-39, SC-41 |
| T-50 | T, E | Interna | Projeção de incidentes desatualizada: incidente encerrado ainda aparece ativo e permite revogação emergencial, ou incidente recém-declarado ainda não aparece | Revogação pela via emergencial fora de incidente ativo, ou atraso na contenção | Projeção alimentada só por eventos idempotentes; `IncidentClosed` aplicado antes de novas emergências; rejeição segura e retentável; monitoramento de atraso e falhas; reconstrução idempotente (Lote 7) | ADR-0017, I-TR-21, AC-TR-19, SC-42 |
| T-51 | S, E | TB-8 | Chave de um perfil usada para assinar documento de outro tipo (por exemplo, chave de auditoria assinando registro) | Documento forjado aceito | Perfis de chave com lista de prefixos permitidos no signer; verificação no backend do `key_id` esperado por tipo de documento (Lote 7) | ADR-0013 (nota do Lote 7), SC-44 |
| T-52 | E | TB-2 | `AUDIT_CUSTODIAN` acumulado com `KEY_CUSTODIAN` ou `ADMIN`, concentrando custódia das duas chaves ou o poder de atribuir papéis | Checkpoints e registro sob controle de uma só pessoa | SoD-07 validada no backend na atribuição e no caso de uso (Lote 7) | Q-SEC-5, SoD-07, CN-33, SC-43 |

## Ameaças adicionais do resumo opcional por IA (2026-12-04)

Escopo: ADR-0008, ADR-0007 e ADR-0020 (emendas de 2026-12-04). O resumo está desligado por padrão. Os controles abaixo estão implementados e testados com provedor simulado; a validação com o provedor real está pendente.

| ID | STRIDE | Fronteira | Cenário | Impacto | Controles | Rastreabilidade |
|---|---|---|---|---|---|---|
| T-53 | I | Saída para o Gemini | Dado do usuário (mensagem, link, domínio, carteira) ou dado individualizado enviado ao provedor; no uso gratuito, ele pode ser usado pelo Google e lido por revisores | Exposição de dados pessoais a terceiro | Allowlist estrita de códigos dos enums do domínio na borda e no domínio. Campo desconhecido recusado com 422 sem eco. Nenhum identificador, horário ou contador no pedido. Teste de que o corpo enviado não contém o valor consultado | `trust/domain/evidence_summary.py`, `test_evidence_summary_domain.py`, `test_evidence_summary_api.py` |
| T-54 | T, S | Resposta do Gemini | Resposta que contradiz o estado, inventa motivo, recomenda ação, traz link, comando ou afirmação absoluta, ou tenta injeção por marcação | Usuário engana-se com texto que parece resultado da VERITY | Validação determinística em camadas (schema, eco, cobertura, sustentação, coerência, conteúdo, idioma) com descarte integral. Texto exibido como texto, em bloco rotulado como IA, abaixo da explicação determinística | `validate_summary`, `AiSummary.tsx`, `ai_summary.test.tsx` |
| T-55 | D | Saída para o Gemini | Provedor lento, fora do ar, sem cota ou com credencial inválida atrasa ou derruba a verificação | Indisponibilidade do fluxo principal | Endpoint separado, chamado depois da resposta principal. Timeout de 2 s e prazo absoluto de 2,5 s, sem nova tentativa. Breaker, 10 chamadas por minuto, 2 simultâneas e rate limit por cliente. Falha vira `available: false` sem mudar o resultado | `SummarizeEvidence`, `test_evidence_summary_use_case.py` |
| T-56 | I | Configuração e logs | Chave do Gemini exposta em código, Git, frontend, log ou mensagem de erro | Uso indevido da cota ou da conta | Chave só em variável de ambiente ou secret do backend, enviada só no cabeçalho `x-goog-api-key`. Logs só com resultado e duração. `repr` do adaptador sem a chave. Testes de que a chave não aparece em log | `gemini_summary.py`, `test_gemini_adapter.py`, `test_evidence_summary_api.py` |
| T-57 | S, T | Saída para o Gemini | SSRF ou DNS rebinding usando o adaptador; redirecionamento para outro host | Conexão a destino interno ou não autorizado | Host fixo em allowlist, endereços públicos obrigatórios, conexão ao endereço validado com SNI, TLS verificado, sem redirecionamento nem proxy, resposta limitada a 64 KiB | `PinnedHttpsPost`, `test_gemini_adapter.py` |
| T-58 | T | Cache | Resumo de uma entrada reaproveitado para outra, ou de outro modelo ou versão de prompt | Texto incompatível com o resultado mostrado | Chave do cache por hash dos códigos, do idioma, da versão do prompt e do modelo. Só resumos validados entram, com TTL e limite de entradas, apenas em memória | `SummaryCache`, `cache_key`, testes de cache |

## Ameaças adicionais da ABI complementar do Sourcify (ADR-0021, 2026-12-04)

Integração desligada por padrão. Os controles abaixo estão implementados e testados com respostas gravadas e com Anvil; nenhum teste chama o serviço real.

| ID | STRIDE | Fronteira | Cenário | Impacto | Controles | Rastreabilidade |
|---|---|---|---|---|---|---|
| T-59 | S, T | Saída para o Sourcify | Resposta de outra rede, outro endereço ou outro bytecode (cache envenenado, erro da fonte, contrato reimplantado) | Parâmetros com nomes e tipos errados | Conferência de `chainId` e `address`, keccak-256 do `onchainBytecode` igual ao `eth_getCode` da rede, correspondência do runtime obrigatória, chave do cache com o hash do bytecode | `ExternalAbiDecoder._validate`, `test_external_abi_use_case.py` |
| T-60 | T | Saída para o Sourcify | ABI maliciosa ou malformada (seletor colidindo, tipos estranhos, nomes com marcação) leva a uma decodificação enganosa | Usuário vê uma função ou parâmetro inexistente | Validação da ABI inteira, seletor ambíguo descartado, só tipos estáticos, comprimento exato e codificação canônica. Divergência com o catálogo descarta a auxiliar. Exibição como texto | `domain/external_abi.py`, `test_external_abi_domain.py`, `external_abi.test.tsx` |
| T-61 | E | Interpretação | Contrato "verificado" apresentado como seguro ou legítimo, ou ABI externa reduzindo o risco | Falsa confiança | Bloco separado, rotulado como fonte externa e ABI auxiliar, com aviso de que verificação não é prova de legitimidade. `analysis` fica idêntica com e sem Sourcify. Contrato não encontrado não indica fraude | `ExternalAbiPanel.tsx`, `test_external_abi_lookup.py` |
| T-62 | D | Saída para o Sourcify | Fonte lenta, limitada (429) ou fora do ar atrasa a consulta ou é sobrecarregada | Lentidão ou bloqueio da VERITY pela fonte | Prazo restante da consulta (ADR-0020), timeout de 2,5 s, breaker, 30 pedidos por minuto, 2 simultâneos, espera depois de 429 ou 5xx com `Retry-After`, cache com consulta única por chave | `SourcifyClient`, `AbiCache`, `test_sourcify_adapter.py` |
| T-63 | S, T | Saída para RPC | Slot EIP-1967 apontando para outro contrato, slot malformado ou proxy beacon usados para trocar a ABI | Decodificação com a ABI errada | Slot validado (12 bytes altos zero, endereço não zero, implementação com código e com ABI própria validada pelo hash), beacon não resolvido (`IMPLEMENTATION_NOT_DETERMINED`), só leitura por `eth_getStorageAt` | `ExternalAbiDecoder._proxy`, testes de proxy |
| T-64 | T | Saída para RPC | Provedor devolve transação, receipt e bloco que não se correspondem (outro bloco, outro hash, gás acima do limite) e a tela mostra fatos misturados | Usuário vê bloco, horário ou taxa de outra transação | Conferência de número e hash do bloco entre transação, receipt e cabeçalho, transação presente no bloco, `gasUsed` dentro do limite; divergência descarta a resposta (`RPC_INVALID_RESPONSE`) e tenta o secundário | `evm_rpc._check_receipt`, `EndpointClient._block`, `test_blockchain_reader.py` |
| T-65 | D | Saída para RPC | Rajada de consultas esgota a cota do provedor e a VERITY é bloqueada por ele | Leitura indisponível para todos | Limite de saída por endpoint (30 de rajada, 10 por segundo), sem penalizar o breaker, com o limite por cliente da API; redes fora de `EVM_RPC_ENABLED_CHAINS` não geram chamada | `OutboundRateLimiter`, `test_blockchain_reader.py` |
| T-66 | I | Saída para o Gemini (Lina conversacional) | Pessoa escreve dados pessoais, credenciais ou dados de carteira no chat, e o texto vai ao provedor gratuito, que pode usá-lo e revisá-lo | Exposição de dados pessoais a terceiro | Desligado por padrão, com opção própria (`LINA_CHAT_AI_ENABLED`); remoção determinística de link, e-mail, CPF, CNPJ, telefone, cartão, carteira, hashes, números longos e segredos antes do envio e do histórico; aviso na tela; logs sem conteúdo. Residual: nomes, endereços e frases por extenso | `lina_chat/domain/privacy.py`, `test_conversation.py`, `test_lina_conversation_api.py` |
| T-67 | T, E | Instruções da Lina conversacional | Prompt injection para mudar o papel, revelar instruções, afirmar que um canal é reconhecido ou inventar recursos | Falsa confiança ou orientação errada | Mensagem e histórico só como dados JSON; contexto autorizado fixo; pedido de decisão recusado antes do modelo; saída só no JSON esperado, sem link, contato, número longo nem marcador das instruções; sem ferramentas; rótulo de IA sem valor de verificação; o chat não acessa resultados | `ConverseWithLina`, `validate_reply`, teste de arquitetura da Lina |
| T-69 | T, E | Contexto das análises (Lina, Fase 4) | Metadado de análise (nome de função de ABI externa, texto de evidência) usado para injetar instruções, ou contexto forjado pelo navegador para a Lina "confirmar" um resultado que não existe | Explicação enganosa atribuída à VERITY | O contexto só nasce no servidor, a partir da resposta determinística, e o navegador envia só o identificador; projeção por allowlist, com códigos validados e nomes externos só como identificador simples; formato inesperado recusa o contexto; instrução de autoridade determinística; saída validada e rotulada como IA | `lina_chat/domain/analysis_context.py`, `test_analysis_context.py`, `test_lina_analysis_context_api.py` |
| T-70 | I | Contexto das análises (Lina, Fase 4) | Uma pessoa usa o identificador de contexto de outra para ler a análise dela, ou o contexto leva dados consultados ao provedor | Vazamento entre sessões ou ao provedor | Identificador aleatório preso à primeira conversa; expiração de 30 min e teto de 1000; valores consultados, textos, hosts, endereços e hashes fora da projeção; nada no banco nem no log | `AnalysisContextStore`, testes de isolamento |
| T-71 | S | Identificação de domínio | Golpista registra um domínio com o próprio CNPJ, ou um CNPJ indevido, e aparece como "titular identificado" | Falsa confiança | Titular identificado nunca vira `RECOGNIZED`; aviso fixo na resposta; regra C-06 quando imita marca; C-09 para conflito | `correlation.py`, `test_entity_router_domain.py` |
| T-72 | T | Saída para RDAP | Resposta RDAP adulterada ou de servidor errado | Titular errado | Só servidores do bootstrap validado, HTTPS verificado, allowlist por chamada; formato inválido vira `INVALID` | `rdap.py`, `test_identification_adapters.py` |
| T-73 | I | Dados do RDAP | Dados de titular pessoa física chegam a cache, log, resposta ou Lina | Exposição de dado pessoal | Descarte no adaptador quando não há CNPJ válido; testes com pessoa física sintética | `holder_from`, `test_rdap_discards_natural_person_data_before_anything_else` |
| T-74 | D | Saída para RDAP e DoH | Cotas gratuitas esgotadas pelo IP compartilhado | Identificação indisponível | Cache por fonte, máximo de 5 domínios por pedido, prazo global, `PARTIAL` | `entity_router.py` |
| T-75 | E | Bootstrap da IANA | Bootstrap manipulado aponta para destino interno (SSRF) | Acesso a rede interna | Entradas sem HTTPS, com IP literal, porta, credencial ou consulta são ignoradas; IP público fixado a cada conexão | `parse_bootstrap`, `EgressClient`, testes de SSRF |
| T-76 | R | Evidências | Não saber qual fonte sustentou cada fato | Conclusão sem rastro | `EvidenceItem` com fonte, horário, duração, resultado e idade do cache em cada resposta; log só com códigos | `entity_api.py` |
| T-77 | T | Sinais de imitação | Falso positivo contra domínio legítimo | Alarme indevido | Domínios oficiais da marca não geram sinal; tokens curtos ignorados; sinais só informativos até a medição (V-08) | `test_brand_own_domains_and_unrelated_domains_have_no_signal` |
| T-78 | I | Fontes externas | Telefone, códigos, Pix, texto ou parte local do e-mail enviados a terceiros | Vazamento (LGPD) | Só tipos elegíveis (D-D7) chegam às portas de rede; o payload Pix é mascarado antes da extração | `test_only_registrable_domains_leave_the_verity` |
| T-68 | I | Memória da conversa | Uma sessão lê o histórico de outra, ou o histórico persiste além do necessário | Vazamento entre pessoas | `conversation_id` aleatório emitido pelo servidor; formato validado na borda; histórico só em memória, limitado a 12 mensagens e 6000 caracteres, com expiração de 30 min e teto de 500 conversas; nada no banco nem no log | `ConversationStore`, `test_conversation.py` |
