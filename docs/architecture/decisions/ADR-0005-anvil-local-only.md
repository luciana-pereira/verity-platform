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

## Emenda — 2026-12-02 (decisão D3, aprovada pelo responsável pelo produto; implementação pendente)
Esta emenda amplia a decisão acima e ajusta a nota de Q-BC-1 ("nenhuma blockchain pública no MVP"). O restante da nota continua: a ancoragem pública de hashes segue fora do escopo e a VERITY funciona sem blockchain.

**Redes permitidas para leitura**, além do Anvil local (chain ID 31337, que continua sendo o ambiente dos testes determinísticos):

| Rede | Chain ID |
|---|---:|
| Ethereum Mainnet | 1 |
| Polygon PoS | 137 |
| BNB Smart Chain | 56 |
| Arbitrum One | 42161 |
| Base Mainnet | 8453 |

Requisitos:
1. **Um adaptador independente por rede**, atrás de portas de `application`; falha de uma rede não afeta as outras.
2. **Chain ID real validado via RPC** (`eth_chainId`) antes de qualquer leitura. Divergência com o configurado rejeita o endpoint (`UNABLE_TO_CONFIRM`, motivo próprio).
3. **RPC primário e secundário** por rede, em variáveis de ambiente do backend, em allowlist. Endpoints públicos gratuitos não são tratados como infraestrutura ilimitada: timeout, rate limit de saída, retry controlado (no máximo uma nova tentativa, só para erro transitório e dentro do deadline) e circuit breaker por endpoint.
4. **Somente leitura.** Nenhuma chave no frontend, nenhuma assinatura e nenhuma transmissão de transação pelo backend. Métodos permitidos em allowlist (consulta de bloco, código, armazenamento, chamada de leitura e simulação sem efeito).
5. **Três etapas separadas:** leitura on-chain, decodificação e simulação. A simulação só roda com infraestrutura disponível e nunca é dita como realizada quando o nó falha.
6. **O resultado identifica** a rede, o bloco consultado, a origem do RPC (primário ou secundário) e as limitações. O estado da cadeia pode mudar antes da execução real.
7. **Ausência em allowlist ou em lista de ameaças não classifica uma carteira como fraudulenta**, nem como segura.
8. Os testes em CI usam o Anvil e RPC simulado; nenhuma carga de teste vai a endpoints públicos reais.
9. As regras de risco continuam determinísticas (ADR-0008). A decodificação por ABI externa segue o ADR-0021 e o catálogo fechado do ADR-0016.

O código de rede fica nos pacotes de adaptadores do ADR-0020. Enquanto eles não existirem, a aplicação continua restrita ao Anvil local.
