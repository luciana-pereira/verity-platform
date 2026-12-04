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

## Nota — 2026-12-04 (implementação da emenda D3)
A emenda D3 continua sendo a decisão vigente e agora está implementada:
- **Análise estática** aceita os chain IDs 31337, 1, 137, 56, 42161 e 8453.
- **Consulta somente leitura** de transações publicadas nas cinco redes públicas pelos adaptadores do ADR-0020 (Accepted), com `POST /api/v1/transactions/lookups` e `GET /api/v1/transactions/networks`.
- **Nada muda nas restrições:**
  - nenhuma assinatura, nenhuma transmissão e nenhuma simulação em rede pública;
  - o Anvil 31337 continua isolado (simulador do ADR-0024) e nunca é consultado pelos adaptadores públicos.
- **Testes de CI:** usam o Anvil local (chain ID 1) e RPC simulado, conforme o requisito 8.
- **Provedores:** sem provedor configurado, a rede aparece como "não configurada" e a consulta responde `RPC_NOT_CONFIGURED`. Provedores, custos e variáveis estão em `docs/operations/evm-rpc.md`.
## Emenda — 2026-12-04 (Adaptadores de Produção e Ancoragem Pública de Hashes de Checkpoint)

Esta emenda complementa a decisão original e a emenda de 2026-12-02 (D3), habilitando o uso de adaptadores EVM em produção além do Anvil local (`31337`) e definindo as condições para **ancoragem pública de hashes de checkpoint**. A assinatura Ed25519 continua sendo o mecanismo principal de confiança, e a VERITY deve continuar funcionando mesmo se qualquer rede ou ancoragem estiver indisponível.

### 1. Escopo em Produção e Redes Permitidas
- **Ambiente local e testes determinísticos:** Anvil (`chain ID 31337`) continua obrigatório para testes locais e de CI, com contratos/carteiras sintéticos e RPC simulado no CI.
- **Leitura e análise em produção:** Mantêm-se as redes da emenda D3 — Ethereum Mainnet (`1`), Polygon PoS (`137`), BNB Smart Chain (`56`), Arbitrum One (`42161`) e Base Mainnet (`8453`) — via adaptadores independentes atrás de portas de `application`, em conformidade com o `ADR-0020`.
- **Ancoragem pública de hashes (Checkpoint):** Permitida apenas para **hashes de checkpoint** gerados de forma determinística a partir de lotes/estados auditáveis.

### 2. Privacidade, LGPD, Custo e Consumo Energético
- **Minimização de dados e LGPD:** É **estritamente proibido** publicar on-chain dados pessoais, identificadores de usuário, e-mails, telefones, CNPJs, textos de mensagens, códigos-fonte, segredos ou cargas brutas. Apenas o hash criptográfico do checkpoint (e metadados não sensíveis necessários para verificação de integridade, como timestamp/sequência/raiz) pode ir para a cadeia.
- **Avaliação prévia de custo e energia:** Nenhuma ancoragem pública deve ser ativada em produção sem registro prévio de:
  1. **Avaliação de privacidade e LGPD** (confirmando irreversibilidade/ausência de dado pessoal);
  2. **Estimativa e teto de custo** (tarifas/gás, frequência de checkpoints, contingência de picos e orçamento aprovado);
  3. **Consideração de consumo energético / sustentabilidade** da rede alvo escolhida para a ancoragem.

### 3. Isolamento de Chaves e Requisitos Operacionais (Preservando a D3)
- **Separação de responsabilidades e chaves:** O fluxo de leitura/análise de transações e permissões permanece **estritamente somente leitura** (sem chave no frontend e sem assinatura/transmissão de transações de usuário pelo backend). Caso exista componente ou rotina automatizada de ancoragem de checkpoint, sua chave/credencial deve seguir isolamento estrito (nunca em código, repositório, logs ou frontend), com trilha de auditoria sem segredos.
- **Requisitos da emenda D3 preservados (1 a 9):**
  1. Um adaptador independente por rede atrás de portas de `application`; falha de uma rede não derruba as demais.
  2. Validação de `eth_chainId` via RPC antes de qualquer operação; divergência rejeita o endpoint (`UNABLE_TO_CONFIRM`).
  3. RPC primário e secundário por rede em variáveis de ambiente do backend, em allowlist, com *timeout*, *rate limit* de saída, no máximo 1 *retry* para erro transitório dentro do deadline e *circuit breaker* por endpoint.
  4. Leitura/análise restrita a métodos permitidos em allowlist; simulação nunca é reportada como realizada quando o nó falha ou não está disponível.
  5. Três etapas separadas: leitura on-chain, decodificação e simulação.
  6. Resultado identifica rede, bloco consultado, origem do RPC (primário/secundário) e limitações (incluindo que o estado pode mudar antes da execução).
  7. Ausência em allowlist ou lista de ameaças não classifica carteira como fraudulenta nem como segura.
  8. CI usa apenas Anvil e RPC simulado, sem carga contra endpoints públicos reais.
  9. Regras de risco determinísticas (`ADR-0008`), ABI externa (`ADR-0021`) e catálogo fechado (`ADR-0016`).

## Emenda — 2026-12-04 (redes de leitura formalizadas e ancoragem pública de hashes)
Decisão da responsável pelo produto. Preserva integralmente a decisão original, a nota Q-BC-1 e a emenda D3; nada da D3 é removido ou enfraquecido.

### EVM
1. **Anvil 31337** continua isolado, para desenvolvimento, CI e o simulador do ADR-0024. Ele nunca é consultado pelos adaptadores de redes públicas.
2. **Leitura somente leitura** em Ethereum (1), Polygon PoS (137), BNB Smart Chain (56), Arbitrum One (42161) e Base (8453). Qualquer outro chain ID é recusado.
3. **Requisitos mantidos (D3 e ADR-0020):**
   - adaptadores independentes por rede;
   - `eth_chainId` validado antes da leitura;
   - RPC primário e secundário em allowlist;
   - timeout, uma única nova tentativa e circuit breaker por endpoint;
   - rate limit por cliente na API.
4. **Etapas separadas.** Leitura on-chain e decodificação continuam separadas: o adaptador só lê; a decodificação e as regras são do domínio.
5. **Simulação.** Os adaptadores de leitura nunca declaram simulação. Simulação, se houver, é capacidade separada (hoje, só o simulador Anvil do ADR-0024).

### Ancoragem pública de hashes de checkpoint
6. **Permitida arquiteturalmente.** É permitido publicar em rede pública o hash criptográfico de um checkpoint de auditoria assinado (ADR-0012), por exemplo o `document_hash` do checkpoint.
7. **Proibido publicar:** dados pessoais, mensagens, payloads, entradas do registro, código-fonte, segredos, chaves e identificadores de pessoas.
8. **Metadados mínimos.** Só o hash e o identificador da versão do formato. Antes de ativar, avaliar se a cadência, o horário ou o endereço emissor permitem identificar ou correlacionar a VERITY, a pessoa operadora ou eventos de incidente; o resultado fica registrado.
9. **Política obrigatória antes de qualquer publicação.** Ela deve definir:
   - as redes permitidas, entre as da D3;
   - o teto de gasto mensal na moeda nativa e em reais;
   - a frequência máxima;
   - o limite de publicações por período;
   - o monitoramento de consumo energético estimado por publicação, com a fonte da estimativa.
10. **A VERITY funciona sem a ancoragem.** A verificação, o registro e a auditoria não dependem dela, e falha ou indisponibilidade da ancoragem não altera nenhum estado de verificação.
11. **Ativação em produção.** Exige configuração explícita, orçamento definido e política de custódia aprovada para a chave da conta emissora. Essa chave não pode ser a do registro nem a de auditoria.
12. **Separação dos adaptadores.** Os adaptadores de leitura não ganham operação de escrita: a ancoragem, se implementada, será um componente separado.

### Estado em 2026-12-04
- **Implementado:** os itens 1 a 5.
- **Ancoragem pública:** autorizada pela política acima, **mas não implementada nem configurada**. Não há código que publique em rede pública.

## Emenda — 2026-12-04 (ADR-0026: redes habilitadas para leitura)
Decisão da responsável pelo produto (opção A). Ajusta só a ativação da leitura da D3; as cinco redes continuam aceitas na análise estática e nenhum requisito da D3 é removido.
1. Só os chain IDs de `EVM_RPC_ENABLED_CHAINS` recebem consultas. Ausente ou vazia, vale `1,137,8453` (Ethereum, Polygon PoS e Base).
2. BNB Smart Chain (56) e Arbitrum One (42161) ficam desabilitadas até serem incluídas explicitamente, mesmo que tenham RPC configurado.
3. A lista é validada na inicialização: formato inválido ou chain ID fora da D3 impede a aplicação de subir.
4. `GET /api/v1/transactions/networks` informa `enabled` e `configured` de cada rede; a consulta numa rede desabilitada responde `UNAVAILABLE` com `RPC_NETWORK_DISABLED`, sem nenhuma chamada de saída.
5. A allowlist de métodos ganha só `eth_getBlockByNumber` com `false` (cabeçalho do bloco). Continua sem método de escrita, assinatura ou simulação.
