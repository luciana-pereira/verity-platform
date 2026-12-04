# Simulador EVM isolado: arquitetura, operação e evidências

Decisão: ADR-0024 (**Proposed**). Enquanto ela não for aceita e a regra `40-evm` atualizada, a demo pública continua sem simulação: basta não definir `VITE_EVM_SIMULATOR_API_URL`. Código: `apps/evm-simulator/`.

## Arquitetura
```
Navegador (Vercel ou Render)
  ├── /api/...  ──────────────► API principal VERITY (Render): verificação, registro, análise estática
  └── VITE_EVM_SIMULATOR_API_URL ► Simulador (container próprio)
                                    ├── FastAPI :PORT (7860)  ← única porta pública
                                    └── Anvil 127.0.0.1:8545  ← só loopback, nunca publicado
```
- O frontend chama a API principal para a análise estática (RuleSet v1.0.0) e o simulador para executar o mesmo cenário. A classificação BAIXO/ATENÇÃO/PERIGO vem das regras do backend (`features/transaction-intelligence/risk.ts`).
- O backend principal não chama o simulador. Ele só libera a origem dele na CSP (`EVM_SIMULATOR_ORIGIN`).
- Não há banco: o estado do simulador é efêmero e recriado a cada inicialização.

## Inicialização (`anvil.py`)
1. Inicia `anvil --host 127.0.0.1 --port 8545 --chain-id 31337 --accounts 4 --balance 100 --silent`, sem fork.
2. Espera o RPC responder (até 20 s).
3. Confere o chain ID 31337.
4. Implanta o `DemoToken` (`apps/evm-simulator/contracts/DemoToken.sol`, compilado no build) por transação real. Confere o receipt `0x1` e o endereço determinístico `0x5FbDB2315678afecb367f032d93F642f64180aa3`.
5. Cria o estado inicial por transações reais:
   - o emissor transfere 1.000 VDT para Ana;
   - Ana autoriza 200 VDT ao operador.
6. Lê do contrato o saldo e a autorização e confere os valores esperados.
7. Só então o servidor HTTP começa a aceitar conexões. O uvicorn conclui o `lifespan` antes de abrir a porta.

**Recuperação:** se o processo `anvil` morrer ou o RPC não responder, um watchdog (a cada 5 s) e o próximo pedido recriam tudo a partir do passo 1. Se não for possível, as respostas são 503 `SIMULATION_UNAVAILABLE` e `/health` responde 503.

## Contas e cenários
As contas são as do mnemônico público padrão do Anvil, sem valor e válidas só neste nó descartável. O simulador não guarda chave: o Anvil assina com as contas desbloqueadas.

| Papel | Endereço |
|---|---|
| Emissor do token | `0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266` |
| Ana (investidora de demonstração) | `0x70997970C51812dc3A010C7d01b50e0d17dc79C8` |
| Bruno (destinatário) | `0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC` |
| Endereço não reconhecido (operador) | `0x90F79bf6EB2c4f870365E785982E1f101E93b906` |

| Cenário | O que executa | Efeito esperado |
|---|---|---|
| `APPROVE_LIMITED` | `approve(operador, 100 VDT)` | autorização 200 → 100 |
| `APPROVE_UNLIMITED` | `approve(operador, 2^256−1)` | autorização ilimitada; nenhum token se move |
| `TOKEN_TRANSFER` | `transfer(Bruno, 50 VDT)` | Ana 1.000 → 950; Bruno 0 → 50 |
| `TRANSFER_FROM` | operador `transferFrom(Ana, operador, 20 VDT)` | autorização 200 → 180; operador recebe 20 |
| `TRANSFER_FROM_REJECTED` | operador `transferFrom(Ana, operador, 500 VDT)` | o contrato reverte (`REVERTED`); só o gás de teste muda |
| `NATIVE_TRANSFER` | Ana envia 0,1 ETH de teste a Bruno | saldo nativo de Bruno +0,1 |

Cada execução retorna:
- hash e receipt (status, bloco local, gás e eventos `Transfer`/`Approval` decodificados);
- estado completo antes e depois;
- lista de mudanças;
- `state_restored: true`.

## Segurança e isolamento
| Controle | Como | Teste |
|---|---|---|
| Anvil só no loopback | `--host 127.0.0.1`; o endereço é constante, sem variável; o cliente RPC recusa qualquer destino fora do loopback (`require_loopback_rpc_url`), inclusive HTTPS remoto. O HTTP sem TLS fica restrito a esse tráfego interno, que não sai da interface `lo` | `test_anvil_listens_only_on_loopback` (lê `/proc/net/tcp`: só `127.0.0.1:8545`) |
| Sem proxy RPC | só três rotas; o método RPC nunca vem do pedido | `test_there_is_no_rpc_proxy` |
| Métodos administrativos bloqueados | allowlist em `rpc.py`; `anvil_*`, `hardhat_*`, `debug_*`, `personal_*` e `eth_sign*` recusados antes da rede | `test_admin_and_signing_methods_are_blocked_before_any_network` |
| Catálogo fechado | remetente, destino e função conferidos antes de executar | `test_requests_outside_the_demo_catalog_are_rejected`, `test_invalid_payloads` |
| Isolamento entre usuários | lock, fila (`SIMULATOR_MAX_WAITING`), snapshot, revert e conferência do estado | `test_state_is_restored_after_each_simulation`, `test_concurrent_simulations_do_not_leak_state` |
| Rede indisponível | 503 `SIMULATION_UNAVAILABLE`, nunca resultado | `test_unreachable_rpc_returns_simulation_unavailable`, `test_missing_anvil_binary_means_unavailable_never_a_result` |
| Reinicialização | contratos e estado recriados | `test_dead_node_is_restarted_and_fixtures_are_recreated`, `test_watchdog_recreates_the_node_without_a_request` |
| CORS restrito | só as origens configuradas; sem curinga | `test_cors_only_for_the_configured_origin`, `test_allowed_origins_validation` |
| Rate limit | por cliente, em memória (instância única) | `test_rate_limit_on_simulations` |
| Corpo e erros | 8 KiB (413); 422 sem eco da entrada; 500 genérico; sem `/docs` | `test_oversized_body_gets_413`, `test_security_headers_and_no_docs` |
| Logs | sem corpo, sem log de acesso, cliente HTTP só em `WARNING` | revisão de `__main__.py` |

## Variáveis de ambiente
Simulador (configuração no provedor; nenhuma é secreta):

| Variável | Padrão | Uso |
|---|---|---|
| `PORT` | `7860` | porta pública da API (o Render define a sua) |
| `SIMULATOR_BIND_HOST` | `127.0.0.1` (fora do container); a imagem define o endereço não especificado | endereço de escuta da API, só IP literal. Loopback sempre aceito; o endereço não especificado só com `SIMULATOR_IN_CONTAINER=true`, que só a imagem define, porque o container precisa receber o tráfego da porta publicada. Qualquer outro endereço é recusado na subida |
| `SIMULATOR_IN_CONTAINER` | vazio; `true` na imagem | libera o endereço não especificado em `SIMULATOR_BIND_HOST`. Não use fora do container |
| `SIMULATOR_ALLOWED_ORIGINS` | vazio (nenhuma origem) | origens https separadas por vírgula. Autorize só a origem da página que o navegador carrega **e** cujo build contém `VITE_EVM_SIMULATOR_API_URL`. Usando só a Vercel: `https://verity-platform-two.vercel.app`. A origem do Render (`https://verity-vxp8.onrender.com`) só entra se o frontend servido pelo Render também for construído com a variável |
| `SIMULATOR_SIMULATIONS_PER_MINUTE` | `10` | execuções por cliente por minuto |
| `SIMULATOR_READS_PER_MINUTE` | `60` | leituras por cliente por minuto |
| `SIMULATOR_MAX_WAITING` | `4` | pedidos na fila além do que está executando; acima disso, 503 `SIMULATOR_BUSY` |
| `SIMULATOR_TIMEOUT_SECONDS` | `10` | limite por execução |
| `SIMULATOR_TRUSTED_PROXY_HOPS` | `0` | quantos proxies da borda considerar no `X-Forwarded-For` (Render: conferir antes de usar) |

Frontend: `VITE_EVM_SIMULATOR_API_URL=https://<simulador>`, de build e não secreta.
- O único consumidor é `simulatorBaseUrl()` em `apps/frontend/src/features/transaction-intelligence/simulator.ts`. O Vite substitui `import.meta.env.VITE_EVM_SIMULATOR_API_URL` pelo valor no `npm run build`.
- **Vercel:** variável de ambiente do projeto, lida no build. Não há CSP nas respostas da Vercel (`vercel.json` só tem a reescrita de `/api`), então nada mais é necessário.
- **Render (imagem principal):** o Render converte as variáveis de ambiente do serviço em build args do Docker ([documentação](https://render.com/docs/docker)), e o estágio `frontend` do `Dockerfile` declara `ARG VITE_EVM_SIMULATOR_API_URL`. **Só defina se o frontend servido pelo Render também deve executar simulações.** Nesse caso, defina também, no mesmo serviço, `EVM_SIMULATOR_ORIGIN=https://<simulador>` (só a origem), que libera o `connect-src` da CSP.
- Usando só a Vercel, nenhuma das duas variáveis é necessária no Render.

## Implantação (não executada nesta entrega)
Pré-requisito: aceitar o ADR-0024 e atualizar a regra `40-evm`.

1. **Escolher o provedor.**
   - Hugging Face exige plano pago para criar Space Docker.
   - O Render free não tem custo, mas divide as 750 horas mensais com a VERITY principal (ADR-0024, "Hospedagem").
2. **Render:**
   - criar um Web Service Docker com Root Directory `apps/evm-simulator`, Dockerfile `Dockerfile` e Docker target `runtime`;
   - health check em `/health`;
   - definir `SIMULATOR_ALLOWED_ORIGINS`.
3. **Hugging Face (se houver plano):**
   - publicar o conteúdo de `apps/evm-simulator/` na raiz do Space, com um `README.md` de Space contendo `sdk: docker` e `app_port: 7860`;
   - definir `SIMULATOR_ALLOWED_ORIGINS` como variável do Space.
4. Definir `VITE_EVM_SIMULATOR_API_URL` na Vercel e publicar de novo o frontend. No serviço principal do Render, defina `VITE_EVM_SIMULATOR_API_URL` e `EVM_SIMULATOR_ORIGIN` **só** se o frontend servido pelo Render também for usar o simulador. Nesse caso, inclua a origem do Render em `SIMULATOR_ALLOWED_ORIGINS`.
5. Validar (responsável):
   - `GET <simulador>/health` deve responder `{"status":"OK","anvil":"OK","chain_id":31337}`;
   - na tela Transações, executar `APPROVE_UNLIMITED` e conferir hash, autorização "200 VDT → ilimitado" e "Estado restaurado: Sim";
   - `POST <simulador>:8545` não deve existir (a porta não é publicada).

## Evidências (execução local, WSL Ubuntu 24.04, Docker, 2026-12-04)
- **Testes:** `docker build --target test` seguido de `docker run --network none` deu **69 aprovados**. São 23 de integração com Anvil real, 5 de resiliência com processo real e 41 unitários. Ruff e mypy strict sem apontamentos.
- **Imagem de execução** (`--target runtime`, 68 MB, usuário sem privilégio):
  - health OK em cerca de 1,1 s depois do início;
  - `APPROVE_UNLIMITED` respondeu 200 em 0,08 a 0,10 s;
  - `curl` ao IP do container na porta 8545 foi **recusado**, e o IP do container na porta 7860 respondeu 200;
  - a tabela de portas do container tem só `127.0.0.1:8545` e `0.0.0.0:7860`.
- Nada foi publicado. Nenhum teste rodou contra produção.

## Limitações
- Rede local de demonstração: não é Ethereum, Sepolia nem outra rede pública. O hash só existe nesse nó, que é descartado.
- O token e as contas são sintéticos. O símbolo e as casas decimais exibidos vêm do simulador, que conhece o próprio token.
- Não há `setApprovalForAll` nem ERC-721 no simulador: a análise estática cobre, mas a execução não.
- Execuções em série (um nó por instância); com muita concorrência, a resposta é "ocupado".
- Rate limit e fila em memória: valem para uma instância.
- A taxa de gás em ETH de teste pode variar entre execuções.
