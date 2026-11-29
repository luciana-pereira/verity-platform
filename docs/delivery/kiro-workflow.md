# Kiro — workflow econômico

## Regra de ouro

Um prompt = uma tarefa pequena, verificável e com escopo fechado. Não pedir “implemente a plataforma inteira”.

## Ciclo por tarefa

1. **Inspect:** peça para ler steering, ADR aplicável e arquivos envolvidos; não editar.
2. **Plan:** peça plano de até 8 passos e arquivos que serão alterados.
3. **Implement:** executar somente o escopo aprovado.
4. **Verify:** rodar testes/lint/typecheck específicos e corrigir falhas.
5. **Report:** listar arquivos, comandos, resultados, limitações e decisões pendentes.

## Regras de economia

- Não reenviar o blueprint inteiro; referenciar `docs/architecture/blueprint.md` e ADR específico.
- Não pedir reescrita de arquivos que já estão corretos.
- Preferir patches pequenos a regeneração de módulos.
- Não pedir ao agente para inventar dados, testes ou resultados.
- Não adicionar dependências sem justificar problema e alternativa.
- Manter `00-core.md` curto; regras específicas usam `fileMatch`, `auto` ou `manual`.
- Após cada tarefa, revisar `git diff --stat`, `git diff` e executar os testes afetados.

## Prompts de partida

### Prompt 0 — Auditoria do ambiente

> Leia `.kiro/steering/00-core.md`, `docs/architecture/blueprint.md` e ADRs. Inspecione o ambiente e o repositório sem alterar arquivos. Informe versões disponíveis de Python, Node, Docker e Git; identifique incompatibilidades e proponha o menor setup compatível. Não instale nada ainda.

### Prompt 1 — Fundação backend

> Leia os steering de backend e ADR-0001/0002/0004. Crie somente o esqueleto mínimo executável do backend FastAPI, configuração tipada, health endpoint, logging sanitizado, SQLAlchemy/SQLite e testes. Não implemente regras de negócio ainda. Rode pytest e Ruff e reporte resultados reais.

### Prompt 2 — Registro assinado

> Leia a spec `specs/trust-verification/requirements.md` e ADR-0003. Implemente primeiro canonicalização e verificação Ed25519 com vetores de teste; depois casos de uso e API. Inclua expiração, `not_before`, sequência anti-rollback e revogação. Não exponha chave privada. Não implemente frontend nesta tarefa.

### Prompt 3 — UI de verificação

> Leia steering de frontend e spec de Trust. Implemente somente a jornada de verificação com estados `RECOGNIZED`, `NOT_RECOGNIZED` e `UNABLE_TO_CONFIRM`, motivo, versão e próxima ação. Lina aparece como explicadora contextual. Não invente respostas quando API falhar. Inclua testes de componentes.

### Prompt 4 — Incident Response

> Leia a spec de Incident Response. Implemente modelo de incidente, timeline, autorização server-side e playbook 30 minutos. Revogação deve chamar o caso de uso de Trust; não escrever no banco de outro contexto. Inclua testes de autorização e auditoria.

### Prompt 5 — EVM local

> Leia ADR-0005 e spec de Transaction Intelligence. Antes de codificar, verifique se Anvil está disponível e confirme chain ID 31337. Implemente adaptador local allowlisted, decodificação dos selectors explicitamente suportados e testes de approval/transfer. Rejeite RPC externo. Não use rede pública, carteiras reais ou fundos reais.

### Prompt 6 — Laboratório

> Leia `.kiro/steering/50-lab.md`, ADR-0006 e a spec do laboratório. Primeiro confirme se há repositório oficial e autorização documentada. Se ainda estiver PENDING, não crie alvo vulnerável nem execute exploits; apenas reporte bloqueio e prossiga com outras tarefas.

### Prompt 7 — Release review

> Faça revisão somente leitura contra `docs/delivery/release-checklist.md`, os ADRs e testes disponíveis. Não marque itens como concluídos sem evidência. Liste bloqueadores críticos, comandos reproduzíveis e divergências entre README e código.
