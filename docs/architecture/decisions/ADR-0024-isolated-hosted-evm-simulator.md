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
8. **O backend principal não muda de papel.** Ele continua só com a análise estática (`SIMULATION_UNAVAILABLE` quando a simulação é pedida a ele), não chama o simulador e não guarda nada dele.

## O que esta proposta altera, se aceita
- FR-TX-14 passaria a dizer: "a API principal não conecta ao Anvil; a demo pública pode usar o simulador isolado do ADR-0024".
- A regra de workspace `40-evm` ("A demo pública não conecta ao Anvil"), que fica nas regras locais da ferramenta de desenvolvimento, fora do repositório, precisa ser atualizada pela responsável. O agente de desenvolvimento não edita essas regras.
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
