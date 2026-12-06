# Leitura de redes EVM públicas: provedores, custos e configuração

Decisões: ADR-0005, emenda D3 (redes aprovadas), e ADR-0020, Accepted em 2026-12-04 (adaptadores). Código: `apps/backend/src/verity/transaction_intelligence/infrastructure/evm_rpc.py`.

**Somente leitura.** A VERITY consulta transações já publicadas, receipts, código do destino e número do bloco. Ela não assina, não transmite e não simula nada nessas redes, e o usuário nunca informa endpoint. O simulador Anvil 31337 (ADR-0024) é um serviço separado e não usa estes adaptadores.

## O que existe
| Rota | Função |
|---|---|
| `GET /api/v1/transactions/networks` | redes aceitas e o estado de leitura de cada uma (`AVAILABLE`, `NOT_CONFIGURED`, `TEMPORARILY_UNAVAILABLE`, `DISABLED`, `LOCAL_ONLY`), mais `enabled` e `configured` (ADR-0026), sem endpoint |
| `POST /api/v1/transactions/lookups` `{chain_id, tx_hash}` | lê a transação, o receipt, o código do destino e o bloco atual. Devolve status, confirmações, gás, taxas, cabeçalho do bloco (ADR-0026), eventos `Transfer`, `Approval` e `ApprovalForAll` decodificados e a mesma análise estática (RuleSet 1.0.0) da chamada |
| `POST /api/v1/transactions/analyses` | análise estática dos dados colados, agora com `chain_id` 31337, 1, 137, 56, 42161 ou 8453. Não lê a rede |

Na interface, a tela Transações ganhou o seletor de rede na análise e a seção "Consultar uma transação publicada".

Respostas da consulta:
- `FOUND`: transação encontrada.
- `NOT_FOUND`: a rede respondeu que o hash não existe.
- `UNAVAILABLE` com motivo:
  - `RPC_NOT_CONFIGURED`: a rede não tem provedor configurado;
  - `RPC_UNAVAILABLE`: o provedor não respondeu;
  - `RPC_TEMPORARILY_DISABLED`: o circuit breaker está aberto;
  - `RPC_CHAIN_ID_MISMATCH`: o provedor respondeu com outra rede;
  - `RPC_INVALID_RESPONSE`: a resposta veio fora do formato ou transação, receipt e bloco não se correspondem;
  - `RPC_NETWORK_DISABLED`: a rede não está em `EVM_RPC_ENABLED_CHAINS` (ADR-0026).
- `REJECTED`: rede fora da D3 ou hash malformado.

Nenhum desses casos produz resultado inferido.

## Controles (ADR-0020)
| Controle | Valor |
|---|---|
| Destino | só `EVM_RPC_<REDE>_PRIMARY` e `_SECONDARY`; HTTPS na porta 443; host obrigatoriamente em `EVM_RPC_ALLOWED_HOSTS`; sem credencial de usuário na URL; sem proxy do ambiente |
| SSRF e DNS rebinding | todos os endereços resolvidos precisam ser públicos; a conexão vai ao endereço validado, com SNI e certificado do nome original |
| Rede | `eth_chainId` conferido antes de ler e a cada 5 min; divergência recusa o endpoint |
| Métodos | `eth_chainId`, `eth_blockNumber`, `eth_getTransactionByHash`, `eth_getTransactionReceipt`, `eth_getCode`, `eth_getStorageAt` (ADR-0021) e `eth_getBlockByNumber` só com `false` (ADR-0026); nenhum de escrita |
| Tempo | 2,5 s por pedido, 7,5 s por consulta |
| Tentativas | no máximo uma nova tentativa, no secundário se existir |
| Circuit breaker | por endpoint; abre com 3 falhas e libera uma tentativa depois de 30 s |
| Resposta | até 2 MiB, sem redirecionamento; hash devolvido igual ao pedido; campos validados |
| Rate limit | `POST /lookups` divide o balde "transaction" (30 por minuto por cliente, em memória, instância única). Na saída, cada endpoint tem um token bucket de 30 chamadas de rajada e 10 por segundo (ADR-0026); esgotado, segue para o secundário sem contar falha no breaker |
| Consistência | número e hash do bloco iguais na transação, no receipt e no cabeçalho; a transação precisa estar no bloco; gás usado dentro do limite (ADR-0026) |
| Redes habilitadas | só as de `EVM_RPC_ENABLED_CHAINS` (padrão `1,137,8453`); as demais não criam cliente nem fazem chamada (ADR-0026) |
| Segredo | a URL pode conter a chave do provedor: não vai ao log, ao erro, à resposta nem ao frontend. O log registra só a rede, o papel (`PRIMARY` ou `SECONDARY`), a tentativa, o resultado e a duração |
| Confiança | a VERITY confia no provedor configurado. Ela confere a rede e o formato, não o consenso, e toda resposta declara `RPC_PROVIDER_IS_TRUSTED` |

## Variáveis de ambiente (backend; nunca no frontend)
| Variável | Exemplo de formato | Observação |
|---|---|---|
| `EVM_RPC_ALLOWED_HOSTS` | `host-a.example,host-b.example` | todos os hosts usados abaixo; sem ela, qualquer endpoint é recusado na inicialização |
| `EVM_RPC_ENABLED_CHAINS` | `1,137,8453` | opcional (ADR-0026). Ausente ou vazia, vale `1,137,8453`. Para ativar BNB ou Arbitrum, liste-as: `1,137,8453,56,42161`. Formato inválido ou chain ID fora da D3 impede o backend de subir. Não é segredo |
| `EVM_RPC_ETHEREUM_PRIMARY`, `EVM_RPC_ETHEREUM_SECONDARY` | `https://<host>/<caminho-com-chave>` | segredo se tiver chave |
| `EVM_RPC_POLYGON_PRIMARY`, `EVM_RPC_POLYGON_SECONDARY` | idem | |
| `EVM_RPC_BSC_PRIMARY`, `EVM_RPC_BSC_SECONDARY` | idem | |
| `EVM_RPC_ARBITRUM_PRIMARY`, `EVM_RPC_ARBITRUM_SECONDARY` | idem | |
| `EVM_RPC_BASE_PRIMARY`, `EVM_RPC_BASE_SECONDARY` | idem | |

- Um secundário sem primário é erro de configuração.
- Uma URL fora da allowlist impede o backend de subir, e a mensagem cita a variável, nunca o valor.
- No Render, cadastre as URLs como variáveis secretas do serviço principal, não em `render.yaml`.
- O frontend não precisa de nenhuma variável nova: ele chama `/api/v1/transactions/*` na mesma origem (Render) ou pela reescrita da Vercel.

## Compatibilidade com o Render (ADR-0026)
Nenhuma variável nova é obrigatória. Comportamento com o que já pode estar cadastrado no serviço:
| Já cadastrado | Depois do ADR-0026 |
|---|---|
| `EVM_RPC_ALLOWED_HOSTS` e `EVM_RPC_<ETHEREUM\|POLYGON\|BASE>_PRIMARY`/`_SECONDARY` | igual: as três redes continuam habilitadas e leem como antes, agora com gás, taxas e bloco |
| `EVM_RPC_BSC_*` ou `EVM_RPC_ARBITRUM_*` | as URLs continuam validadas na inicialização (host fora da allowlist ainda impede o backend de subir), mas a rede aparece como `DISABLED` e não recebe consulta. Para manter a leitura, defina `EVM_RPC_ENABLED_CHAINS=1,137,8453,56,42161` |
| nenhuma `EVM_RPC_*` | igual: todas as redes aparecem como `NOT_CONFIGURED` (BNB e Arbitrum como `DISABLED`) |

Para conferir depois de publicar, sem expor endpoint: `GET /api/v1/transactions/networks` mostra `read`, `enabled` e `configured` de cada rede.

## Ativar BNB Smart Chain (56) e Arbitrum One (42161)

**Situação da publicação em 2026-12-06** (`GET /api/v1/transactions/networks`): as duas redes aparecem com `enabled: true` e `configured: false`, ou seja, `NOT_CONFIGURED`. `EVM_RPC_ENABLED_CHAINS` já as inclui; falta só o RPC. A consulta responde `RPC_NOT_CONFIGURED`.

**Compatibilidade do adaptador:** não exige mudança de código. Uma conferência manual, somente leitura, rodou o adaptador local contra os endpoints públicos desta página:
- BNB Smart Chain: 3 de 3 transações reais lidas, inclusive a transação de sistema do início do bloco (legada, `gasPrice` 0);
- Arbitrum One: 3 de 3, inclusive a transação interna do tipo `0x6a`;
- o endpoint do Arbitrum configurado como BNB foi recusado com `RPC_CHAIN_ID_MISMATCH`.

Os mesmos formatos estão nos testes com RPC simulado (`test_blockchain_reader.py`).

**Passos, no serviço principal do Render e numa única alteração:**
1. Acrescentar os hosts novos a `EVM_RPC_ALLOWED_HOSTS`, mantendo os atuais. **Uma URL com host fora da allowlist impede o backend de subir.**
2. Definir `EVM_RPC_BSC_PRIMARY` e `EVM_RPC_ARBITRUM_PRIMARY` como secrets. Recomendação: provedor com chave como primário e o endpoint público como `_SECONDARY`.
3. Manter `EVM_RPC_ENABLED_CHAINS` com `56` e `42161`.
4. Depois do deploy, conferir em `GET /api/v1/transactions/networks` que as duas redes estão `AVAILABLE` e consultar um hash conhecido de cada uma.

**Interface:** o seletor da consulta mostra as cinco redes com o motivo de cada uma. Redes `DISABLED` ou `NOT_CONFIGURED` aparecem, mas não podem ser escolhidas. Uma rede `TEMPORARILY_UNAVAILABLE` (circuit breaker aberto) continua escolhível, porque volta sozinha.

## Provedores: o que foi verificado (consulta de 2026-12-04)
Nenhum provedor foi escolhido, contratado nem configurado. Estes são os dados públicos encontrados:

| Rede | Endpoint público documentado pela própria rede | Limites declarados |
|---|---|---|
| Ethereum (1) | não há endpoint oficial da Fundação; é preciso um provedor | conforme o provedor |
| Polygon PoS (137) | a documentação da Polygon lista `https://polygon.drpc.org` como endpoint e outros públicos de terceiros; o antigo `polygon-rpc.com` foi anunciado como descontinuado ([docs](https://docs.polygon.technology/pos/reference/rpc-endpoints), [fórum](https://forum.polygon.technology/t/deprecation-of-polygons-public-rpc-endpoints-mainnet-amoy/22014)) | "podem ter limites de taxa ou restrições" |
| BNB Smart Chain (56) | `https://bsc-dataseed.bnbchain.org` ([docs](https://docs.bnbchain.org/bnb-smart-chain/developers/json_rpc/json-rpc-endpoint/)) | 10 mil pedidos por 5 minutos |
| Arbitrum One (42161) | `https://arb1.arbitrum.io/rpc` ([docs](https://docs.arbitrum.io/for-devs/dev-tools-and-resources/chain-info)) | com limite de taxa; sem WebSocket e sem IPv6 |
| Base (8453) | `https://mainnet.base.org` ([docs](https://docs.base.org/get-started/connect-to-base)) | gratuito, com limite de taxa, "best effort", não adequado a produção |

Para uso além de demonstração, as próprias redes recomendam provedores dedicados.

Exemplo de provedor com chave (dados da página do provedor; conferir antes de contratar):
- **Alchemy:** plano gratuito com 30 milhões de compute units por mês e 25 pedidos por segundo, abrangendo as redes principais ([página](https://www.alchemy.com/layer2/arbitrum)). Acima disso, cobrança por uso ([preços](https://www.alchemy.com/pricing-1)).
- Outros provedores existem (Infura, QuickNode, Chainstack, dRPC e afins), mas seus preços não foram conferidos nesta entrega.

**Custo potencial:**
- **Endpoints públicos:** sem custo, mas com limites e sem garantia.
- **Plano gratuito com chave:** sem custo até a cota.
- **Pago:** por uso.

Cada consulta faz até 5 chamadas RPC (6 quando o chain ID é conferido de novo). Com o rate limit de 30 por minuto por cliente, o pior caso por cliente é de 180 chamadas por minuto.

## Recomendação para a demonstração
- Configurar só as redes que serão demonstradas.
- Usar como primário um provedor com chave (plano gratuito) e, como secundário, o endpoint público da rede, quando existir.
- Incluir os dois hosts em `EVM_RPC_ALLOWED_HOSTS`.
- Ethereum exige um provedor, porque não há endpoint oficial.

## Testes
- **RPC simulado** (`tests/unit/transaction_intelligence/fake_rpc.py`): allowlist, chain ID, nova tentativa única, circuit breaker, independência entre redes, validação de resposta, segredos fora de log e erro, e endereços não públicos recusados.
- **Blockchain Reader** (`tests/unit/transaction_intelligence/test_blockchain_reader.py`): redes 1, 137 e 8453, transação pendente, revertida e não encontrada, cabeçalho indisponível, inconsistências entre transação, receipt e bloco, limite de saída com retorno ao secundário, redes desabilitadas sem chamada e validação de `EVM_RPC_ENABLED_CHAINS`.
- **Anvil real com `--chain-id 1`** (`tests/integration/test_chain_lookup_api.py`, com `VERITY_TEST_EVM_RPC_URL`): uma transação minerada no Anvil é lida pelo adaptador e analisada; o mesmo nó configurado como Polygon é recusado por chain ID. O job `backend` do `ci.yml` inicia esse Anvil.
- Nenhum teste fala com rede pública.

## Ancoragem pública (ADR-0005, emenda de 2026-12-04)
- A emenda autoriza publicar o hash de um checkpoint assinado, com a política de redes, teto de gasto, frequência, limites e energia.
- **Não está implementada nem configurada.**
- Os adaptadores desta página continuam somente leitura e não serão usados para escrever.

## Limitações
- O receipt e o código do destino vêm do provedor configurado, sem prova de consenso (sem light client).
- `destination_has_code` reflete o bloco mais recente, não o bloco da transação.
- Sem `ContractProfile` para contratos reais: a semântica de `approve` e `transferFrom` aparece como não confirmada (ADR-0016), e a classificação tende a ATENÇÃO.
- Valores de eventos aparecem em unidade mínima: as casas decimais do token não são lidas do contrato (regra 40-evm).
- Rate limit e circuit breaker ficam em memória, na instância única.
- Nenhuma consulta de saldo ou allowance atual nesta versão: a leitura é da transação e do receipt.

## Transações antigas e dados parciais

O status da consulta (`on_chain.status`) informa só o que a rede devolveu:

| Status | Quando | Limitação na resposta |
|---|---|---|
| `SUCCESS` / `REVERTED` | receipt com `status` 1 ou 0 | — |
| `PENDING` | transação sem bloco e sem receipt | `PENDING_TRANSACTION` |
| `RECEIPT_UNAVAILABLE` | transação incluída num bloco, mas o provedor não forneceu o receipt | `RECEIPT_UNAVAILABLE` |
| `STATUS_NOT_REPORTED` | receipt sem `status` e com `root` válido: formato anterior à atualização Byzantium (Ethereum, 2017) | `EXECUTION_STATUS_NOT_REPORTED` |

- **Receipts antigos:** o formato com `root` é legítimo. Ele não conta como falha do provedor nem abre o circuit breaker, e os eventos do receipt continuam sendo decodificados. Receipt sem `status` e sem `root` válido continua sendo resposta inválida (`RPC_INVALID_RESPONSE`).
- **Eventos:** `events_available` é `false` quando não há receipt. Nesse caso a lista vazia quer dizer "desconhecidos", não "nenhum evento", e gás usado e taxa de execução ficam nulos.
- **Não encontrada:** `NOT_FOUND` quer dizer que o provedor configurado não devolveu a transação. Muitos provedores não guardam o histórico antigo; por isso a resposta traz `PROVIDER_HISTORY_MAY_BE_INCOMPLETE`. A consulta ao secundário antes de concluir `NOT_FOUND` está planejada como P2.
- **Conferência de 2026-12-06** (manual, somente leitura), com a transação `0x5c50…2060` do bloco 46147 (2015):
  - um provedor público devolveu transação e receipt nulos, porque não guarda o histórico;
  - outro devolveu o receipt com `root` e sem `status`.

  Antes desta correção, o segundo caso resultava em `RPC_INVALID_RESPONSE`.
- **Interface:** sem receipt, sem status ou sem cabeçalho do bloco, a tela mostra o aviso "Dados parciais", e a classificação de risco cobre só a chamada.

## ABI complementar do Sourcify v2 (ADR-0021)

**Situação:** implementado e testado localmente com respostas gravadas e Anvil. **Desligado por padrão.** Não foi validado contra o serviço real nem ativado no Render.

- **Onde aparece:** só na consulta de transação publicada (`POST /api/v1/transactions/lookups`), no campo `external_decoding`. A análise estática (`/analyses`) não consulta o Sourcify.
- **O que faz:** nomeia a função e os parâmetros da chamada com a ABI verificada, como decodificação auxiliar. A classificação de risco, o nível, os motivos e a decodificação do catálogo não mudam.
- **Pedido:** `GET https://sourcify.dev/server/v2/contract/{chainId}/{address}?fields=abi,runtimeBytecode.onchainBytecode`, com `User-Agent` `VERITY-transaction-intelligence/1.0 (+https://github.com/luciana-pereira/verity-platform)`.
- **Dados enviados:** só a rede e o endereço do contrato, que são públicos.
- **Validação:** rede e endereço iguais aos consultados, `runtimeMatch` presente e hash do bytecode igual ao lido na rede. Caso contrário, a ABI é descartada.
- **Proxy:**
  - lê os slots EIP-1967 pelo RPC configurado da rede;
  - usa a ABI da implementação quando o slot aponta para um contrato com código;
  - beacon não é resolvido.
- **Resultados possíveis** (`status`): `DECODED_WITH_EXTERNAL_ABI`, `PARTIAL`, `INCONCLUSIVE`, `NOT_VERIFIED`, `SOURCE_UNAVAILABLE`, `DISABLED` e `NOT_APPLICABLE`. Os motivos ficam em `reasons`.

| Variável | Padrão | Significado |
|---|---|---|
| `SOURCIFY_ENABLED` | `false` | Liga a consulta ao Sourcify. Sem ela, nenhum pedido sai para a fonte. |
| `SOURCIFY_CACHE_TTL_SECONDS` | `21600` (6 h) | TTL do cache em memória das ABIs validadas, de 60 a 604800. "Não verificado" fica no máximo 10 min. |

**Para ativar**, localmente ou no serviço backend do Render:
1. Defina `SOURCIFY_ENABLED=true`. A leitura da rede (`EVM_RPC_<REDE>_PRIMARY`) precisa estar configurada, porque o código e os slots vêm por RPC.
2. Valide consultando uma transação conhecida de um contrato verificado. `external_decoding.status` deve vir `DECODED_WITH_EXTERNAL_ABI`, com `match` igual ao mostrado no site do Sourcify.
3. No log, confira as linhas `sourcify_fetch chain_id=... outcome=...`. Elas não trazem endereço nem conteúdo da resposta.

**Limites:**
- Parâmetros dinâmicos ou compostos não são interpretados.
- Só proxies EIP-1967 de implementação são resolvidos.
- Cache, breaker e limites valem por processo.
- A disponibilidade e os limites do Sourcify são do serviço público e podem mudar.
