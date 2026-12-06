# ADR-0024: Simulador EVM isolado, hospedado fora do backend principal

- Status: **Proposed** (implementação pronta na branch `feat/evm-simulator`; publicação depende da aceitação)
- Data: 2026-12-04
- Relaciona: ADR-0005 (Anvil local, chain ID 31337), ADR-0016 (catálogo fechado), FR-TX-14, regra de workspace `40-evm`

## Contexto
O D-10 pede o "antes e depois" de uma transação fictícia. A decodificação estática já existe no backend principal, mas a demo pública não executa nada. Hoje:
- FR-TX-14 diz que a demo pública não conecta ao Anvil e que, nela, a simulação retorna `SIMULATION_UNAVAILABLE`;
- a regra `40-evm` repete isso;
- o ADR-0005 exige Anvil só no loopback, chain ID 31337, contas e contratos sintéticos e nenhum RPC externo.

O backend principal roda no Render free, com 512 MB, e não deve ganhar um processo de nó EVM. Também não deve passar a abrir conexões de saída (ADR-0020).

## Decisão proposta
1. **Serviço separado** (`apps/evm-simulator/`), com imagem Docker própria. Contém uma API FastAPI na porta pública (`PORT`, padrão 7860) e um Anvil que escuta **só em `127.0.0.1:8545`** dentro do container. O endereço do Anvil é constante no código, sem variável de ambiente; não há como apontar para outro RPC.
2. **Rede e dados.**
   - Chain ID 31337, conferido na inicialização e no health check.
   - As contas são as do mnemônico público padrão do Anvil, desbloqueadas no próprio Anvil, e o simulador não lê nem guarda chave privada.
   - O token `DemoToken` é um ERC-20 próprio, compilado no build com solc 0.8.28 fixado por digest e implantado por transação real.
   - Saldos e autorização iniciais também são criados por transações reais, com receipt conferido. Não se usa `anvil_setStorageAt` nem outro método administrativo.
3. **API pública mínima:** `GET /health`, `GET /api/v1/scenarios` e `POST /api/v1/simulations`. Não há proxy RPC.
   - O pedido só executa `approve`, `transfer` e `transferFrom` no token de demonstração, ou valor nativo entre as contas de demonstração.
   - Remetente fora das contas, destino fora do catálogo e qualquer outra função são recusados (422).
4. **Isolamento entre usuários.** Cada execução segue a mesma sequência:
   - fila limitada e lock exclusivo;
   - `evm_snapshot`;
   - leitura do estado anterior;
   - `eth_sendTransaction` com limite de gás;
   - receipt e leitura do estado posterior;
   - `evm_revert` e conferência de que o estado voltou ao anterior.

   Se o revert falhar, o Anvil é recriado do zero e a resposta é 503. Os métodos RPC chamados internamente passam por allowlist; `anvil_*`, `hardhat_*`, `debug_*`, `personal_*` e `eth_sign*` são bloqueados antes de qualquer rede.
5. **Resiliência.** Se o processo morrer ou o RPC parar de responder, o simulador recria o Anvil e o estado inicial. Isso acontece por um watchdog e também no próximo pedido. Falha vira `SIMULATION_UNAVAILABLE`, nunca resultado inferido.
6. **Borda HTTP.**
   - CORS só para as origens de `SIMULATOR_ALLOWED_ORIGINS` (https; vazio quer dizer nenhuma).
   - Corpo máximo de 8 KiB.
   - Rate limit por cliente, em memória (instância única).
   - Timeout de 10 s por execução.
   - Erros sem eco da entrada, sem `/docs` e sem log de corpo.
7. **Frontend.** Usa uma URL própria (`VITE_EVM_SIMULATOR_API_URL`), separada da API principal e definida no build. Sem ela, a tela informa que o simulador não está configurado e nada é executado. A CSP do frontend servido pelo Render só libera essa origem em `connect-src` quando `EVM_SIMULATOR_ORIGIN` é definida.
8. **(Substituído pela emenda de 2026-12-06, D-TX-5; ver o fim deste documento.)** **O backend principal não muda de papel.** Ele continua só com a análise estática (`SIMULATION_UNAVAILABLE` quando a simulação é pedida a ele), não chama o simulador e não guarda nada dele.

## O que esta proposta altera, se aceita
- FR-TX-14 passaria a dizer: "a API principal não conecta ao Anvil; a demo pública pode usar o simulador isolado do ADR-0024".
- (Feito em 2026-12-06, a pedido da responsável.) A regra de workspace `40-evm` ("A demo pública não conecta ao Anvil"), que fica nas regras locais da ferramenta de desenvolvimento, fora do repositório, precisa ser atualizada pela responsável. O agente de desenvolvimento não edita essas regras.
- A rede permitida **não muda**: continua só o chain ID 31337. Nada de Sepolia, rede pública ou RPC externo.

## Hospedagem: condições verificadas em 2026-12-04
- **Hugging Face Spaces (Docker).** O hardware CPU Basic (2 vCPU, 16 GB) não tem custo por hora, mas a documentação diz que *criar* um Space Docker exige plano pago. Ela também diz que o Space dorme depois de 48 h sem uso. Fonte: [Spaces GPUs, nota sobre CPU Basic](https://huggingface.co/docs/hub/spaces-gpus) e [Spaces Overview](https://huggingface.co/docs/hub/spaces-overview). **Bloqueado sem autorização de custo.**
- **Render, segundo serviço web free (alternativa sem custo).** Ele hiberna depois de 15 minutos sem tráfego e acorda em cerca de 1 minuto. As 750 horas free por mês são **compartilhadas entre todos os serviços free do workspace**: se acabarem, o Render suspende todos, inclusive a VERITY principal. Fonte: [Render Free](https://render.com/docs/free). A imagem lê `PORT` e funciona igual nos dois provedores.
- Nenhum provedor foi criado ou configurado por esta entrega.

## Alternativas consideradas
- **Anvil dentro do backend principal:** mistura um processo de nó com a API de verificação e consome a memória do Render free. Rejeitada.
- **Expor o RPC do Anvil:** qualquer pessoa usaria métodos administrativos. Rejeitada.
- **Rede pública de teste (Sepolia):** fora do ADR-0005. Rejeitada nesta proposta.
- **Manter sem simulação pública:** é o estado atual e continua valendo até a aceitação.

## Consequências
- Mais um serviço para publicar e monitorar. O simulador pode estar dormindo e levar até cerca de 1 minuto para acordar; a interface informa isso.
- Os resultados valem só para o estado da fixture local. A interface diz que a execução não é numa blockchain pública e que o estado foi restaurado.
- Testes: `apps/evm-simulator/tests` (API + Anvil real) e o job `evm-simulator` do `ci.yml`.

## Emenda — 2026-12-06 (D-TX-5: o backend principal chama o simulador)
Decisão da responsável (arquitetura A). **Substitui o item 8** da decisão acima: o backend principal passa a chamar o simulador isolado, de servidor para servidor, quando a análise pede simulação. O simulador continua o único lugar com Anvil; o backend continua sem nó EVM, sem proxy RPC e sem conexão com redes públicas para simular.

**O que não muda:** chain ID 31337 apenas; contas e contratos sintéticos; snapshot e revert conferidos por execução; catálogo fechado de cenários (pedido fora dele recebe 422); nenhum RPC exposto; nenhuma chave privada.

**Contrato HTTP (backend → simulador), versão `simulation-evidence-v1`:**
- Configuração do backend: `EVM_SIMULATOR_API_URL` (origem `https`, porta 443, sem caminho, consulta ou credencial; `http` só no loopback e só com `APP_ENV` `local-dev` ou `test`) e `EVM_SIMULATOR_TIMEOUT_SECONDS` (padrão 15, de 2 a 30). Sem URL, a simulação responde `SIMULATOR_NOT_CONFIGURED` e a análise estática continua.
- Allowlist: o único destino é o host dessa URL. Em `https`, o transporte é o mesmo do ADR-0020 (IP público validado e fixado, TLS verificado, sem redirecionamento, sem proxy, limite de resposta). Circuit breaker local: 3 falhas seguidas abrem por 30 s (`SIMULATOR_TEMPORARILY_DISABLED`). Limite local de saída: 10 simulações por minuto por processo (`SIMULATOR_RATE_LIMITED`). O timeout vale para cada operação de rede da chamada.
- Pedido: `POST /api/v1/simulations` com `{chain_id: 31337, from, to, value, data}` da transação já validada pelo backend. Nenhum cookie, credencial ou dado do usuário além da transação sintética.
- Resposta 200 aceita só se: `evidence_version` = `simulation-evidence-v1`; `environment` com `chain_id` 31337, `public_blockchain` false e `state_restored` true; `transaction` igual ao pedido (`from`, `to`, `value`, `data`) e `executed_on` = `ANVIL_LOCAL`; `receipt` com `status` `SUCCESS` ou `REVERTED`, inteiros decimais em `gas_used`, `effective_gas_price`, `fee_wei` (= `gas_used` × `effective_gas_price`) e `block_number`; `target.address` igual a `to` e `target.code_hash` (Keccak-256 do código lido antes da execução, ou `null` sem código); `token` (contrato cujo estado foi lido) com endereço, símbolo, decimais e `code_hash`; `before` e `after` com o mesmo conjunto de contas. O backend recalcula as diferenças a partir de `before` e `after`; o campo `changes` é só informativo.
- Falhas: tempo esgotado → `SIMULATOR_TIMEOUT`; 503 `SIMULATOR_BUSY` → `SIMULATOR_BUSY`; 429 → `SIMULATOR_RATE_LIMITED`; outro 5xx ou falha de conexão → `SIMULATOR_UNAVAILABLE`; 422 → `SIMULATION_NOT_SUPPORTED` (transação fora do catálogo de cenários); rede diferente de 31337 → `SIMULATION_NOT_SUPPORTED` sem chamada; formato ou coerência inválidos → `SIMULATOR_INVALID_RESPONSE`. Em todos os casos: R-TX-020 acionada, modo `STATIC`, nada inferido.

**Evidência e confiança:** só a resposta obtida pelo próprio backend vale como evidência de simulação. O `POST /api/v1/transactions/analyses` recusa qualquer campo de resultado enviado pelo cliente (esquema fechado, 422). O resultado é sempre rotulado como simulação local (`real_execution: false`, `on_chain_observation: false`), nunca como execução real nem como dado de rede pública.

**Fixture divergente (Q-TX-4, D-TX-5 item 4):** `DivergentToken`, contrato sintético próprio, implantado pela conta 0 do Anvil depois do `DemoToken`. Ele tem comportamento deliberadamente fora do padrão (aprovação que também move saldo; transferência com evento que declara outra quantidade) só para validar R-TX-018 e R-TX-019. Aparece nos cenários com rótulo explícito de contrato divergente de teste.

**Limitações operacionais:** o simulador hospedado no Render free hiberna e leva cerca de 1 minuto para acordar; nesse período a análise simulada volta como `SIMULATOR_TIMEOUT` e a estática continua. Todas as chamadas do backend saem do mesmo IP e dividem o limite de simulações por minuto do simulador. As 750 horas free do workspace são compartilhadas com o backend principal.
