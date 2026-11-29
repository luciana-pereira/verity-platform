# ADR-0005: Anvil como adaptador EVM exclusivamente local

- Status: Accepted
- Data: 2026-11-28

## Contexto

O desafio pode se beneficiar da explicação de permissões e do antes/depois de uma transação fictícia. Não há necessidade de ativos ou rede pública.

## Decisão

Implementar assinatura Ed25519 como mecanismo principal de confiança e Anvil como ambiente EVM complementar. O adaptador só aceita chain ID 31337 e endpoint local allowlisted. Usar contratos e carteiras sintéticos. Bloquear RPC externo por configuração e validação de runtime.

## Consequências

- Demonstração reproduzível sem fundos reais.
- Resultados de simulação são válidos apenas para o estado e ambiente simulados.
- Não dizer que a transação foi simulada se o nó estiver indisponível.
- Ancoragem opcional de hash em EVM local não substitui assinatura, governança ou gestão de chaves.
## Nota — 2026-11-28 (decisão Q-BC-1, Lote 7; referência registrada no Lote 9)
Acrescenta detalhes sem alterar a decisão acima.
- Nenhuma blockchain pública é usada no MVP. O Anvil continua exclusivamente local, com chain ID 31337.
- Ancoragem pública de hashes fica **fora do MVP**. Uma ancoragem futura exige ADR próprio, avaliação de privacidade, LGPD, custo e consumo de energia, publicação somente de hashes de checkpoint, nenhuma publicação de dados pessoais, mensagens ou códigos, e a VERITY deve continuar funcionando sem ela.
- Registro em `docs/architecture/decision-register.md` (Q-BC-1).
