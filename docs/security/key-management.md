# Key Management

## Desenvolvimento

- Gerar chaves de teste por script explícito, nunca automaticamente em cada inicialização.
- Armazenar a chave privada fora do Git, com permissões mínimas do sistema operacional.
- Não montar diretório de chave no frontend.
- Não usar chaves padrão de Anvil fora do ambiente local descartável.

## Publicação

- Serviço de assinatura recebe apenas o payload validado e retorna assinatura e `key_id`.
- A chave privada deve ser isolada do processo web sempre que viável.
- Publicação e revogação são operações auditadas; aprovação dupla é desejável para ações críticas.
- Rotação: publicar chave nova e cadeia de transição assinada por chave confiável anterior, com procedimento de recuperação documentado.

## Incidentes

- Revogar chave comprometida por procedimento de emergência.
- Publicar nova chave e registro, preservar evidências e orientar verificação por canal independente.
- Não apagar logs para ocultar incidente.

## Produção

O protótipo não implementa HSM/KMS por padrão. Uma implantação real deve avaliar KMS/HSM, segregação de funções, backup protegido, rotação, recuperação e auditoria independente.

---
# Offline Signer (ADR-0013, planned)
Complementa as seções acima sem substituí-las. Nada desta seção está implementado; bibliotecas e formatos de arquivo serão escolhidos e justificados na implementação. Referências: ADR-0003, ADR-0010, ADR-0013, ADR-0014, `specs/trust-verification/design.md` (§4 a §9), `docs/architecture/sequences.md` (SQ-05, SQ-06), threat model T-01, T-26.

## 1. Papel na arquitetura
O Offline Signer é a única parte do sistema que manipula a chave privada do registro. Ele faz parte da base confiável: um defeito nele afeta todas as verificações. Por isso tem requisitos, vetores de teste e revisão próprios, e roda separado do backend, na estação do `KEY_CUSTODIAN`.

## 2. Geração e armazenamento da chave
- Geração somente por comando explícito do custodiante, usando o gerador aleatório do sistema operacional, algoritmo Ed25519 (RFC 8032).
- A chave privada é gravada cifrada com senha forte, em arquivo com permissão restrita ao usuário (`0600` ou equivalente), na estação do custodiante.
- Nunca é copiada para o host da aplicação, para containers, para o repositório, para o frontend, para logs ou para eventos (FR-TR-13, I-TR-12).
- Cópia de recuperação cifrada em mídia separada, guardada por pessoa diferente do custodiante principal. No MVP de demonstração, a chave é de teste e essa cópia é opcional; a limitação deve constar no README.
- `key_id` derivado de forma determinística da chave pública (hash SHA-256 da chave pública, truncado e prefixado). O formato exato é definido com os vetores de teste.

## 3. Separação entre chave privada e pública
| Material | Onde fica | Quem acessa |
|---|---|---|
| Chave privada | Arquivo cifrado na estação do custodiante | Somente o Offline Signer, após senha |
| Cópia de recuperação | Mídia cifrada separada | Segundo responsável, apenas em recuperação |
| Chave pública e `key_id` | Âncoras de confiança, configuração do backend, build do frontend, artefato público | Qualquer um |

A chave pública entra no sistema por alteração de confiança com aprovação dupla (ADR-0014). O backend lê as âncoras da configuração, não de dados editáveis pela interface.

## 4. Pedido de assinatura (preparado pelo backend)
Gerado somente para pedido de publicação `APPROVED` (`specs/trust-verification/design.md` §8). Contém:
- bytes a assinar (prefixo de domínio + JCS do payload, ADR-0010) e seu hash SHA-256;
- `registry_id`, `trust_epoch`, `sequence`, `issued_at`, `not_before`, `expires_at`, `key_id` esperado;
- identidade de quem preparou e de quem aprovou, com horários;
- o documento publicado anterior, com assinatura, para o signer calcular a diferença por conta própria.

O pedido é transferido para a estação do custodiante como arquivo. O Offline Signer não precisa de acesso de rede.

## 5. Verificações do Offline Signer antes de assinar
O signer não confia no backend. Antes de assinar, ele:
1. Analisa o payload e recalcula o JCS; os bytes precisam ser idênticos aos recebidos.
2. Confere o prefixo de domínio (`VERITY-REGISTRY-v1`, ou o prefixo da declaração correspondente).
3. Confere `schema_version` conhecida, `key_id` igual ao da chave carregada e `trust_epoch` atual.
4. Confere `expires_at − not_before ≤` validade máxima (P-TR-01) e `not_before` não anterior ao relógio local menos a tolerância (P-TR-03).
5. Verifica a assinatura do documento anterior com a chave pública conhecida e confere `sequence` maior que a anterior e `previous_document_hash` correto.
6. Calcula e mostra ao custodiante um resumo legível: entradas adicionadas, revogadas e alteradas, validade, `sequence`, aprovadores e marca de emergência.
7. Só assina após confirmação explícita do custodiante.

Qualquer falha impede a assinatura e é mostrada ao custodiante.

## 6. Assinatura
- Assinatura Ed25519 sobre os bytes exatos do pedido.
- Saída: `key_id`, assinatura e hash dos bytes assinados.
- O signer mantém um registro local das assinaturas que emitiu (`sequence`, hash, horário), útil para auditoria e recuperação.

## 7. Verificação no backend antes da publicação
O backend publica somente se:
1. o hash dos bytes assinados for igual ao hash aprovado (I-TR-14);
2. a aprovação não tiver expirado (P-TR-08);
3. `key_id` for de chave `ACTIVE` na época atual;
4. a assinatura for válida com a chave pública (Ed25519);
5. a `sequence` ainda for a próxima esperada.

Se qualquer item falhar, a assinatura é rejeitada (`SIGNATURE_REJECTED`), nenhuma sequência é consumida e o evento é auditado.

## 8. Rotação planejada
1. O custodiante gera a nova chave no Offline Signer (§2).
2. O signer cria uma `KeyTransitionStatement` (chave antiga, chave nova, `key_id` novo, início de vigência, horário), com prefixo de domínio próprio, assinada pela **chave atual**.
3. O pedido de alteração de confiança é preparado por um custodiante e aprovado por outra pessoa (ADR-0014).
4. A nova chave fica `ACTIVE`; a anterior fica `RETIRED` após um período de sobreposição em que verificadores atualizam as âncoras.
5. As âncoras públicas passam a incluir a declaração. O frontend recebe a nova chave fixada no próximo build.
6. Intervalo planejado de rotação: P-TR-10 (proposta de 90 dias).

## 9. Revogação de chave
- O signer cria uma `KeyRevocationStatement` (chave revogada, motivo, horário). Pode ser assinada pela própria chave revogada, o que prova que quem tem a chave quer revogá-la, ou pela nova chave após recuperação.
- Revogação é permanente: uma chave revogada nunca volta a `ACTIVE`.
- Fora de incidente: aprovação dupla. Em incidente: aprovação única por `KEY_CUSTODIAN`, com `incident_id` e revisão posterior obrigatória (ADR-0014).
- Verificadores rejeitam documentos assinados por chave revogada (`KEY_REVOKED`), independentemente da `sequence`.

## 10. Recuperação em caso de comprometimento
Uma chave comprometida não pode assinar a própria substituta de forma confiável, porque o atacante também pode. A recuperação usa canal independente e uma nova época:
1. Declarar incidente `SEV1` (`docs/domain/incident-response.md`) e preservar evidências.
2. Marcar a chave como `REVOKED` no backend (via emergencial) e publicar a `KeyRevocationStatement`.
3. Gerar nova chave numa estação limpa, diferente da comprometida.
4. Criar nova âncora com `trust_epoch + 1` e a nova chave pública.
5. Distribuir a nova âncora por canal independente: novo build do frontend com a chave fixada, atualização da configuração do backend e aviso no canal oficial do projeto.
6. Publicar o registro assinado pela nova chave na nova época. A marca d'água recomeça para a época nova (`specs/trust-verification/design.md` §6.3). Assim, uma `sequence` inflada pelo atacante na época anterior não bloqueia a recuperação.
7. Revisar a auditoria e o registro local do signer para identificar documentos assinados durante a janela de comprometimento.
8. Encerrar o incidente apenas após a revisão emergencial (ADR-0014, I-IR-07).

Até a nova âncora chegar a um verificador, ele continua rejeitando documentos da chave revogada e responde `UNABLE_TO_CONFIRM`. Isso é falha segura.

## 11. Chave de checkpoint de auditoria
A chave que assina checkpoints de auditoria (ADR-0012) é separada da chave do registro. Como os checkpoints são frequentes e o Offline Signer é manual, a localização dessa chave está em aberto (Q-KM-1): assinar checkpoints na cerimônia de publicação, ou manter uma chave de menor criticidade no backend com o risco documentado.

**Decisão Q-KM-1 (2026-11-28, Lote 5; registrada aqui na revisão integrada):** a chave de checkpoint é independente da chave do registro e fica no Offline Signer de um custodiante de auditoria, que não é o custodiante do registro (SoD-05). O backend nunca a recebe. Checkpoints são assinados no mínimo em cada cerimônia de publicação e em cada encerramento de incidente (P-SEC-15); entre eles, o hash da cabeça da cadeia é exportado para fora do banco. Detalhes em `specs/security-lab/design.md` §E.2 e na nota de 2026-11-28 do ADR-0012. O papel do sistema que submete essa assinatura (`AUDITOR`) depende de Q-SEC-5.

**Atualização de 2026-12-04 (ADR-0013, emenda):** implementado o perfil `AUDIT_CHECKPOINT`.
- O backend exporta o pedido (`scripts/audit-checkpoint.py export`).
- O signer assina com a chave de auditoria (`verity-signer checkpoint`). Ele recusa uma chave que esteja nas âncoras do registro (SoD-05) e pode rodar sem custodiante presente.
- O backend verifica a assinatura e o hash contra a cadeia (`scripts/audit-checkpoint.py verify`).

## 12. Assinatura automatizada isolada (ADR-0013, emenda de 2026-12-04)
- **O que roda sem custodiante:** a renovação operacional (`REGISTRY_RENEWAL`, conteúdo idêntico) e o checkpoint de auditoria (`AUDIT_CHECKPOINT`).
- **Credencial:** um arquivo de senha `0600` no host isolado, fora do repositório; a chave continua cifrada.
- **Não automatizáveis:** a publicação com conteúdo novo e a custódia raiz (transição, rotação e revogação).
- **Infraestrutura necessária para rodar continuamente** (não provisionada):
  - um host dedicado, ou a estação do custodiante, sem serviço exposto, com disco cifrado e atualizações;
  - o usuário do signer sem privilégios;
  - um agendamento (systemd timer ou cron) de `scripts/renew-registry.sh --unattended` com antecedência de 6 h do vencimento.
- **Publicação do registro renovado:** hoje o `registry.json` vai na imagem e o Render publica cada commit em `master`. Automatizar a publicação exige uma credencial de escrita no repositório restrita a `deploy/registry/registry.json` (por exemplo, uma deploy key num branch protegido com PR e checks). Isso não foi configurado e é decisão separada.
- **Checkpoint:** o pedido precisa ser exportado numa máquina de operação com acesso ao banco (o script não está na imagem publicada) e levado ao host do signer. O checkpoint assinado volta para um armazenamento independente e somente acrescentável.
- **Contingência:** sem a automação, o registro vence em até 24 h e as verificações falham de forma segura. A renovação manual continua disponível. Em caso de comprometimento do host, remova o arquivo de senha e siga a revogação de chave (§9 e ADR-0014).

## 13. Limites
- Não há HSM ou KMS. A proteção depende da segurança da estação do custodiante e da senha.
- A cerimônia manual é no mínimo diária por causa da validade de 24 horas; se ela não acontecer, as verificações falham de forma segura para `UNABLE_TO_CONFIRM`.
- Estes procedimentos são planejados e não foram exercitados. Só podem ser descritos como efetivos após teste registrado.
