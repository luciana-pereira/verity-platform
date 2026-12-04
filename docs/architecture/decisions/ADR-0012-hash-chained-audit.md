# ADR-0012: Auditoria encadeada por hash
- Status: Accepted
- Data: 2026-11-28
## Contexto
`blueprint.md` §9 proíbe alegar imutabilidade sem encadeamento e verificação. Publicação, revogação, sessões e ações de incidente precisam de trilha cuja alteração possa ser detectada.
## Decisão
- Cada registro de auditoria contém `sequence`, `prev_hash` e `entry_hash = SHA-256(prefixo "VERITY-AUDIT-v1\n" + JCS(registro sem entry_hash))`, conforme ADR-0010. O primeiro registro usa `prev_hash` de zeros.
- A aplicação só insere registros; não há operação de atualização ou exclusão exposta.
- Checkpoints periódicos e em eventos críticos: `{sequence, entry_hash, timestamp}` assinado com uma chave Ed25519 de auditoria, distinta da chave do registro.
- Um comando de verificação recalcula a cadeia e confere os checkpoints, reportando o primeiro ponto divergente.
- Registros não contêm segredos, tokens, chaves nem PII desnecessária.
## Ameaças e limites
- **Reescrita completa:** quem tem escrita no banco pode recalcular toda a cadeia. A cadeia sozinha não impede isso; checkpoints assinados e guardados fora do banco reduzem o risco.
- **Truncamento do final:** remover os últimos registros mantém a cadeia válida. Só é detectado comparando com o último checkpoint conhecido.
- **Comprometimento da chave de auditoria:** permite forjar checkpoints. A chave fica fora do Git e do processo web quando viável; rotação segue `docs/security/key-management.md`.
- **Relógio:** timestamps vêm do servidor e não provam tempo real sem fonte independente.
## Ancoragem independente
Publicar periodicamente o hash do checkpoint em local fora do controle do banco (repositório separado, armazenamento somente-escrita ou serviço de carimbo de tempo RFC 3161) aumenta a garantia. Não faz parte do MVP. Ancoragem em Anvil local não é independente e não deve ser apresentada como tal (ADR-0005).
## Consequências
- A documentação deve dizer "alterações são detectáveis até o último checkpoint verificado", nunca "imutável" ou "à prova de adulteração".
- Inserções são serializadas para manter a sequência; adequado ao SQLite em instância única.
## Nota — 2026-11-28 (Lote 5, decisão Q-KM-1)
Acrescenta detalhes sem alterar a decisão acima. Especificação em `specs/security-lab/design.md` §E.2 e §F.
- A chave de checkpoint é independente da chave do registro e fica no Offline Signer de um custodiante de auditoria, que não é o custodiante do registro (SoD-05). O backend nunca a recebe (mesmo princípio do ADR-0013).
- O backend prepara o pedido de checkpoint com prefixo `VERITY-AUDIT-CHECKPOINT-v1`; o custodiante revalida a cadeia exportada, assina e submete a assinatura.
- Cadência mínima: em cada cerimônia de publicação do registro e no encerramento de cada incidente (P-SEC-15).
- Entre checkpoints, o hash da cabeça da cadeia é exportado após cada evento crítico para arquivo fora do banco, somente acrescentável. Isso reduz, mas não elimina, o risco de truncamento.
- Gatilhos no banco bloqueiam `UPDATE` e `DELETE` como defesa adicional; acesso direto ao arquivo ainda permite alteração, detectável até o último checkpoint.
- O trecho "fora do Git e do processo web quando viável", na seção Ameaças e limites, passa a ser incondicional: a chave de auditoria nunca fica no processo web.
## Nota — 2026-11-28 (Lote 7, decisão Q-SEC-5)
- A submissão da assinatura de checkpoint é feita exclusivamente pelo papel `AUDIT_CUSTODIAN`. `AUDITOR` permanece somente leitura.
- `AUDIT_CUSTODIAN` não pode ser acumulado com `KEY_CUSTODIAN` nem com `ADMIN`; a restrição é validada no backend, na atribuição de papel e no caso de uso.
- O Offline Signer usado para checkpoints roda com perfil de chave de auditoria, que só assina documentos com prefixo `VERITY-AUDIT-CHECKPOINT-v1` (ADR-0013, nota do Lote 7).

## Nota — 2026-12-04 (checkpoint assinado implementado localmente)
- O backend exporta o pedido do checkpoint da cabeça da cadeia (`scripts/audit-checkpoint.py export`), sem a chave.
- O Offline Signer assina com o perfil `AUDIT_CHECKPOINT` (chave própria, `VERITY-AUDIT-CHECKPOINT-v1`, encadeada ao checkpoint anterior).
- O backend verifica a assinatura e o hash contra a cadeia gravada (`scripts/audit-checkpoint.py verify`).
- O checkpoint assinado fica fora do banco, porque `shared_audit_checkpoints` é somente inserção.
- **Pendente:**
  - armazenamento independente e somente acrescentável dos checkpoints assinados em produção;
  - o agendamento no host isolado.
- A ancoragem pública do hash do checkpoint está autorizada pela emenda de 2026-12-04 do ADR-0005, mas não foi implementada.
