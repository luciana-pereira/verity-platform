# ADR-0014: Aprovação dupla para publicação, mudança de confiança e rotação de chave
- Status: Accepted (decisão Q-TR-3 e Q-IR-1)
- Data: 2026-11-28
## Contexto
Publicar o registro, alterar a confiança (chaves e âncoras) e rotacionar chaves mudam o que milhares de verificações vão responder. Um único operador com sessão roubada, sob coerção ou cometendo erro poderia publicar conteúdo falso. Ao mesmo tempo, uma revogação emergencial durante incidente não pode esperar uma segunda pessoa.
## Decisão
### Operações com aprovação dupla obrigatória
1. Publicação do registro (inclui renovação, ver questão Q-TR-4 em `specs/trust-verification/design.md`).
2. Alteração de confiança: registrar, ativar, aposentar chave pública; alterar o conjunto de âncoras.
3. Rotação de chave.
### Regras
- Duas pessoas distintas: quem prepara e submete, e quem aprova. A mesma pessoa não ocupa os dois papéis, mesmo tendo os dois roles.
- A aprovação é vinculada ao hash do conteúdo exato (bytes canônicos ou declaração). Qualquer alteração depois da aprovação a invalida.
- A aprovação expira se a assinatura não for submetida dentro do prazo configurado.
- O sistema registra na auditoria (ADR-0012): identidade de quem preparou e de quem aprovou, horários, `sequence` ou `key_id`, e hash do conteúdo aprovado.
- O `KEY_CUSTODIAN` que assina no Offline Signer (ADR-0013) pode ser uma das duas pessoas ou uma terceira.
### Revogação emergencial
- Revogação de entrada ou de chave durante incidente pode ter **aprovação única**, desde que:
  - exista `incident_id` ativo;
  - o ator tenha o papel exigido (`PUBLISHER` para entrada, `KEY_CUSTODIAN` para chave);
  - a ação seja registrada na auditoria marcada como emergencial;
  - uma **revisão posterior obrigatória** por outra pessoa seja criada automaticamente, com prazo configurado.
- O incidente não pode ser encerrado com revisão emergencial pendente (I-IR-07).
- A via emergencial só revoga. Ela não adiciona entradas, não ativa chaves e não estende validade.
## Alternativas descartadas
- Aprovação dupla apenas desejável: não protege contra sessão roubada de um único operador.
- Aprovação dupla também na emergência: atrasa a contenção quando há uma única pessoa disponível.
## Consequências
- A demo precisa de pelo menos duas contas administrativas de pessoas diferentes.
- A renovação diária do registro exige duas pessoas, salvo decisão diferente em Q-TR-4.
- Testes devem provar que a mesma pessoa não aprova o que preparou e que conteúdo alterado após aprovação é rejeitado.

## Nota — 2026-12-04 (referência cruzada com a emenda do ADR-0013; decisão Q-TR-4)
Não altera as regras acima para alteração de confiança, rotação e revogação.
- **Renovação sem mudança de conteúdo** (perfil `REGISTRY_RENEWAL` do ADR-0013) **não exige nova aprovação dupla.** O conteúdo renovado é o mesmo já aprovado e publicado; o signer recusa qualquer diferença em entradas, prefixos, registro, época ou chave. Com isso, Q-TR-4 fica decidida.
- **Publicação com conteúdo novo, alteração de confiança e rotação de chave** continuam com **aprovação dupla obrigatória**. Elas não podem ser feitas pela credencial automática: os perfis `REGISTRY_PUBLICATION` e `ROOT_CUSTODY` recusam o modo automático no código.
- A revogação emergencial continua como descrita.
