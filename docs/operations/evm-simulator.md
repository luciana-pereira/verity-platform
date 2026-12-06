# Simulador EVM isolado: arquitetura, operação e evidências

Decisão: ADR-0024 (**Proposed**), com a emenda de 2026-12-06 aprovada pela responsável (D-TX-5: o backend chama o simulador). A regra `40-evm` foi atualizada em 2026-12-06. Sem `VITE_EVM_SIMULATOR_API_URL` no frontend e sem `EVM_SIMULATOR_API_URL` no backend, a demo pública continua sem simulação. Código: `apps/evm-simulator/`.

## Arquitetura
```
Navegador (Vercel ou Render)
  ├── /api/...  ──────────────► API principal VERITY (Render): verificação, registro, análise
  │                               └── EVM_SIMULATOR_API_URL ─► POST /api/v1/simulations (servidor a servidor,
  │                                                            contrato simulation-evidence-v1)
  └── VITE_EVM_SIMULATOR_API_URL ► Simulador (container próprio)
                                    ├── FastAPI :PORT (7860)  ← única porta pública
                                    └── Anvil 127.0.0.1:8545  ← só loopback, nunca publicado
```
- O frontend chama o simulador para mostrar o antes e depois do cenário e pede à API principal a análise com `simulate: true`. Desde 2026-12-06 (D-TX-5, emenda do ADR-0024) o backend chama o simulador de servidor para servidor (`EVM_SIMULATOR_API_URL`) e usa só a evidência que ele mesmo obteve nas regras do `RuleSet` 1.2.0. O resultado que o navegador recebeu do simulador nunca é enviado como evidência. A classificação BAIXO/ATENÇÃO/PERIGO vem das regras do backend.
- O backend também libera a origem do simulador na CSP (`EVM_SIMULATOR_ORIGIN`), para a tela do simulador.
- Configuração do backend para a simulação: `EVM_SIMULATOR_API_URL=https://<simulador>` e, opcionalmente, `EVM_SIMULATOR_TIMEOUT_SECONDS` (padrão 15). Limites: circuit breaker local (3 falhas, 30 s) e até 10 simulações por minuto saindo do backend, porque todas saem do mesmo IP e dividem o limite `SIMULATOR_SIMULATIONS_PER_MINUTE` do simulador. Com o simulador hibernando (cerca de 1 minuto para acordar no Render free), a análise volta como `SIMULATOR_TIMEOUT` e a estática continua.
- A imagem implanta também a fixture divergente de teste `DivergentToken` (`SIMULATOR_DIVERGENT_CONTRACT_BIN`), usada só para validar R-TX-018 e R-TX-019.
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
6a. Implanta a fixture divergente `DivergentToken` (`contracts/DivergentToken.sol`, D-TX-5) pela mesma conta, em `0x9fE46736679d2D9a65F0992F2272dE9f3c7fa6e0`, e transfere 1.000 VXT para Ana. Sem `SIMULATOR_DIVERGENT_CONTRACT_BIN`, a fixture não é implantada e os cenários dela não aparecem.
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
| `APPROVE_ABOVE_BALANCE` | `approve(operador, 5.000 VDT)` com saldo de 1.000 VDT | autorização 200 → 5.000; R-TX-002 aciona no backend |
| `DIVERGENT_APPROVE` | `approve(operador, 100 VXT)` na fixture divergente | autorização 100 e, fora do padrão, 100 VXT saem de Ana sem `Transfer`; R-TX-018 e R-TX-019 acionam |
| `DIVERGENT_TRANSFER_EVENT` | `transfer(Bruno, 50 VXT)` na fixture divergente | Bruno recebe 50, mas o evento declara 100; R-TX-019 aciona |

Cada execução retorna o contrato `simulation-evidence-v1`:
- `evidence_version`;
- hash local e receipt (status, bloco local, `gas_used`, `effective_gas_price`, `fee_wei` e eventos `Transfer`/`Approval` decodificados);
- `target` (destino e hash do código lido antes da execução, `null` para conta);
- `token` (contrato cujo estado foi lido, com símbolo, decimais, `code_hash` e papel);
- estado completo antes e depois e a lista de mudanças;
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
| Rate limit | por cliente, em memória (instância única); baldes separados para execuções, leituras e `/health`; mapa limitado a 10 mil chaves | `test_rate_limit_on_simulations`, `test_rate_limiter_map_is_bounded_and_does_not_reset_existing_clients` |
| Identificação do cliente | `X-Forwarded-For` só com proxies confiáveis; `CF-Connecting-IP` só quando o salto confiável é do Cloudflare (ver "Proxy e identificação do cliente") | `test_http_limits.py` (cabeçalho forjado, borda confiável e não confiável, vários saltos, IP inválido, dois clientes) |
| Pedidos simultâneos | até `SIMULATOR_MAX_IN_FLIGHT` em andamento (503 `SIMULATOR_BUSY` em JSON); `limit_concurrency` do uvicorn no dobro | `test_in_flight_limit_answers_busy_in_json` |
| Fila com prazo | `SIMULATOR_MAX_WAITING` (padrão 1) e espera máxima igual a `SIMULATOR_TIMEOUT_SECONDS`; quem desiste não executou nada | `test_queue_wait_is_bounded_and_full_queue_is_busy`, `test_lock_is_released_for_the_next_request_after_a_queue_timeout` |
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
| `SIMULATOR_MAX_WAITING` | `1` (0 a 8) | pedidos na fila além do que está executando; acima disso, ou depois de esperar `SIMULATOR_TIMEOUT_SECONDS` na fila, 503 `SIMULATOR_BUSY`. Era 4: com execução de até 10 s, 4 na fila passavam dos 20 s em que o frontend desiste |
| `SIMULATOR_TIMEOUT_SECONDS` | `10` | limite por execução e espera máxima na fila |
| `SIMULATOR_MAX_IN_FLIGHT` | `8` (2 a 64) | pedidos HTTP em andamento no processo; acima, 503 `SIMULATOR_BUSY`. O uvicorn recebe o dobro como `limit_concurrency` |
| `SIMULATOR_TRUSTED_PROXY_HOPS` | `0` | proxies confiáveis à direita do `X-Forwarded-For`; o item N a partir da direita é quem se conectou à borda. `0`: endereço da conexão. Ver "Proxy e identificação do cliente" |
| `SIMULATOR_CLOUDFLARE_IPS` | vazio | redes CIDR do Cloudflare. Vazio: `CF-Connecting-IP` nunca é usado. Exige `SIMULATOR_TRUSTED_PROXY_HOPS` maior que 0; recusa rede privada, curinga e prefixo mais curto que /8 (IPv4) ou /16 (IPv6) |

| `SIMULATOR_DIVERGENT_CONTRACT_BIN` | `/app/contracts/DivergentToken.bin` (definida na imagem) | bytecode da fixture divergente (D-TX-5). Vazia: a fixture não é implantada |

Backend principal (serviço `verity` no Render; nenhuma é secreta):

| Variável | Padrão | Uso |
|---|---|---|
| `EVM_SIMULATOR_API_URL` | vazia | origem do simulador (`https://<simulador>`, porta 443, sem caminho). Vazia ou inválida: `SIMULATOR_NOT_CONFIGURED`, análise estática completa. O valor não vai ao log |
| `EVM_SIMULATOR_TIMEOUT_SECONDS` | `15` (2 a 30) | timeout de cada operação de rede da chamada ao simulador. O frontend espera até 25 s pela análise simulada |
| `EVM_SIMULATOR_ORIGIN` | vazia | só para a CSP do frontend servido pelo Render (ver abaixo); não liga a simulação no backend |

Limites do lado do backend: circuit breaker (3 falhas seguidas abrem por 30 s, `SIMULATOR_TEMPORARILY_DISABLED`) e até 10 simulações por minuto saindo do processo (`SIMULATOR_RATE_LIMITED`). Com `SIMULATOR_TRUSTED_PROXY_HOPS=0`, o simulador também conta as chamadas do backend e as do navegador no mesmo balde de `SIMULATOR_SIMULATIONS_PER_MINUTE`.

Frontend: `VITE_EVM_SIMULATOR_API_URL=https://<simulador>`, de build e não secreta.
- O único consumidor é `simulatorBaseUrl()` em `apps/frontend/src/features/transaction-intelligence/simulator.ts`. O Vite substitui `import.meta.env.VITE_EVM_SIMULATOR_API_URL` pelo valor no `npm run build`.
- **Vercel:** variável de ambiente do projeto, lida no build. Não há CSP nas respostas da Vercel (`vercel.json` só tem a reescrita de `/api`), então nada mais é necessário.
- **Render (imagem principal):** o Render converte as variáveis de ambiente do serviço em build args do Docker ([documentação](https://render.com/docs/docker)), e o estágio `frontend` do `Dockerfile` declara `ARG VITE_EVM_SIMULATOR_API_URL`. **Só defina se o frontend servido pelo Render também deve executar simulações.** Nesse caso, defina também, no mesmo serviço, `EVM_SIMULATOR_ORIGIN=https://<simulador>` (só a origem), que libera o `connect-src` da CSP.
- Usando só a Vercel, nenhuma das duas variáveis é necessária no Render.

## Proxy e identificação do cliente
O rate limit precisa de uma chave por cliente que o próprio cliente não consiga trocar.

**Cadeia esperada no Render (não conferida no serviço do simulador).** Pela decisão D-HTTP-2 (API principal), o `X-Forwarded-For` chega como "cliente, Cloudflare, proxy interno", e o Cloudflare sobrescreve `CF-Connecting-IP`. A D-HTTP-2 registra que essa correção ainda não foi conferida na URL real, e o simulador seria outro serviço. Por isso o formato **não está comprovado** para o simulador.

**Como a chave é escolhida** (`http.client_key`):
| Configuração | Chave |
|---|---|
| `SIMULATOR_TRUSTED_PROXY_HOPS=0` (padrão) | endereço da conexão. `X-Forwarded-For` e `CF-Connecting-IP` são ignorados. No Render, todos os clientes passam pelo mesmo proxy interno e dividem o mesmo balde: seguro, porém restritivo |
| `HOPS=N`, sem `SIMULATOR_CLOUDFLARE_IPS` | item N a partir da direita do `X-Forwarded-For` (quem se conectou à borda). Só os N últimos itens são lidos; o que o cliente prefixa não muda a chave |
| `HOPS=N` com `SIMULATOR_CLOUDFLARE_IPS` | se esse item for de uma rede do Cloudflare, vale `CF-Connecting-IP`; se não for (alguém chegou à borda sem passar pelo Cloudflare), o cabeçalho é ignorado e vale o próprio item |

- **Cabeçalho ausente, repetido, maior que 1 KiB, com menos itens que N ou com endereço inválido** no trecho confiável: balde único "não identificado", nunca uma chave escolhida pelo cliente.
- **`CF-Connecting-IP` inválido ou repetido** vindo do Cloudflare: balde do próprio nó do Cloudflare.
- **IPv6:** agrupado por /64.
- **Mapa do rate limit:** no máximo 10 mil chaves. Cheio, descarta as que não têm pedido na janela (no máximo uma varredura por segundo); se continuar cheio, chaves novas dividem um balde comum. Nenhum contador existente é zerado.

**Por que não usar `HOPS=3` direto, como a API principal.** Com `HOPS=3`, a chave seria o item que o Cloudflare escreveu. Se alguém chegar à borda do Render sem passar pelo Cloudflare, o terceiro item a partir da direita passa a ser um valor que ele mesmo mandou. Com `HOPS=2` e as redes do Cloudflare, esse caso cai na chave do endereço real que se conectou à borda.

**Configuração segura disponível hoje:** `SIMULATOR_TRUSTED_PROXY_HOPS=0` e `SIMULATOR_CLOUDFLARE_IPS` vazia. É restritiva (um balde para todos), mas nada nela é forjável.

**Para habilitar a identificação por cliente** depois de publicar, sem expor endereços:
1. Publicar com `HOPS=0` e fazer alguns pedidos pelo navegador.
2. Ler no log as linhas `proxy_chain_shape`, uma por formato distinto, até 16. Elas trazem só o número de itens do `X-Forwarded-For`, o tipo dos 4 últimos (`cloudflare`, `public`, `private`, `invalid`) e quantos `CF-Connecting-IP` vieram. Nenhum endereço aparece.
3. Se o formato for `last_kinds=public,cloudflare,private` e `cf_headers=1`, definir `SIMULATOR_TRUSTED_PROXY_HOPS=2` e `SIMULATOR_CLOUDFLARE_IPS` com as faixas publicadas em https://www.cloudflare.com/ips-v4 e https://www.cloudflare.com/ips-v6.
   - Faixas consultadas em 2026-12-06: `173.245.48.0/20,103.21.244.0/22,103.22.200.0/22,103.31.4.0/22,141.101.64.0/18,108.162.192.0/18,190.93.240.0/20,188.114.96.0/20,197.234.240.0/22,198.41.128.0/17,162.158.0.0/15,104.16.0.0/13,104.24.0.0/14,172.64.0.0/13,131.0.72.0/22,2400:cb00::/32,2606:4700::/32,2803:f800::/32,2405:b500::/32,2405:8100::/32,2a06:98c0::/29,2c0f:f248::/32`.
   - As faixas mudam; conferir na fonte antes de usar.
4. Formato diferente: manter `HOPS=0` e revisar antes de mudar.

## Concorrência e fila
- Uma execução por vez, com lock, snapshot, revert e conferência do estado. Isso não mudou.
- **Fila:** `SIMULATOR_MAX_WAITING=1`. O pior caso de espera fica em 10 s na fila mais 10 s de execução, perto dos 20 s do frontend. Quem espera mais que `SIMULATOR_TIMEOUT_SECONDS` na fila recebe 503 `SIMULATOR_BUSY` sem ter executado nada.
- **Pedidos em andamento:** até `SIMULATOR_MAX_IN_FLIGHT` (8). Acima disso, 503 `SIMULATOR_BUSY` no mesmo formato JSON. O `limit_concurrency` do uvicorn (16) é a última barreira de conexões e responde 503 em texto.
- **Timeout ou cancelamento:** o revert continua protegido (`asyncio.shield`) e conferido. Se falhar, o Anvil é recriado do zero antes de responder.

## Cold start no frontend
`connectSimulator` em `apps/frontend/src/features/transaction-intelligence/simulator.ts`:
1. **Sem URL:** `NOT_CONFIGURED`, sem nenhuma consulta.
2. **Consulta `GET /health`.**
   - Resposta OK: carrega o catálogo (`GET /api/v1/scenarios`).
   - Resposta `STARTING`, indisponível, sem resposta, ocupado ou página HTML do provedor: o painel mostra o estado **inicializando** e tenta de novo depois de 2, 4, 8 e 15 s (e 15 s daí em diante), até cerca de **90 s** no total. Cada consulta tem até 15 s.
   - Limite de taxa (429): para na hora.
3. **Fim do prazo** ainda inicializando, sem resposta ou com página HTML: `TIMEOUT`. Indisponível o tempo todo: `UNAVAILABLE`. Nos dois casos aparece o botão **"Tentar novamente"**, que refaz só o passo 2.
4. **Execução (`POST`) que falha ou passa do prazo** nunca é repetida automaticamente. O botão "Tentar novamente" reconsulta só `/health` e o catálogo; a pessoa escolhe o cenário de novo. Como cada execução roda sob snapshot, uma execução que tenha chegado a rodar já foi revertida.

**Textos:**
- inicializando: "o serviço acordando, não um resultado";
- Lina: "Isso não tem relação com a transação".

## Medições em container limitado (2026-12-06, WSL Ubuntu 24.04, Docker 29.7.2, cgroup v2)
`docker run --cpus 0.1 --memory 512m --memory-swap 512m`, imagem `runtime` (67,8 MB), script local fora do repositório.

| Medida | Resultado |
|---|---|
| Partida a frio até `/health` OK (3 vezes) | 15,4 s; 12,9 s; 12,7 s |
| Memória logo após a partida | 44,2 MiB |
| Pico de memória (`memory.peak` do cgroup, sessão inteira) | 58,8 MiB |
| CPU (`docker stats`, 26 amostras) | mediana 9,8%, máximo 10,8% (o teto de 0,1 CPU) |
| 30 execuções seguidas (6 cenários alternados) | 30 × 200; latência mínima 0,81 s, mediana 1,15 s, p95 2,69 s, máxima 3,00 s |
| Restauração do estado | `state_restored: true` em 30 de 30; estado anterior igual ao inicial em 30 de 30 (tokens, autorizações e saldo nativo) |
| 5 pedidos simultâneos | 2 × 200 (1,10 s e 2,00 s); 3 × 503 `SIMULATOR_BUSY` em cerca de 0,1 s, sem espera |
| Estado depois dos simultâneos | igual ao inicial |
| Anvil morto durante a execução | `/health` 503 logo depois; de volta a OK em 2,2 s (watchdog); estado igual ao inicial |
| Falha de inicialização (binário do Anvil ausente) | `simulator_start_failed reason=FileNotFoundError`, "Application startup failed", processo termina com código 3. Não há nova tentativa dentro do processo: quem reinicia é a plataforma |

**Leitura dos números:**
- Com 0,1 CPU, a partida levou de 12,7 a 15,4 s, contra 1,1 s com CPU livre. A espera do Anvil na partida é de 20 s (`start_timeout_s`): sobram cerca de 5 s.
- Essas medições não reproduzem o Render. A cota de CPU num host de 6 CPUs e o spin-up do Render (cerca de 1 minuto, segundo https://render.com/docs/free) somam tempos que não foram medidos aqui.
- **Não está comprovado que o plano gratuito comporta o serviço**, só que o container limitado a 0,1 CPU e 512 MB funcionou neste host.

## Publicação da etapa 6 (D-TX-5) — procedimento (não executado)
Nada abaixo foi executado. Cada passo depende de ação manual da responsável no Render, na Vercel ou no terminal local. A produção só pode ser declarada pronta depois do passo 7 concluído no ambiente publicado.

**1. Pré-condições (manual)**
- [ ] Commit, push, PR e merge desta branch autorizados e feitos; o Render publica a partir do `master`.
- [ ] Cota do Render conferida no Billing: o simulador free divide as 750 h mensais com o serviço `verity`.
- [ ] Decidido `SIMULATOR_SIMULATIONS_PER_MINUTE`: com `SIMULATOR_TRUSTED_PROXY_HOPS=0`, navegador e backend dividem um balde (padrão 10 por minuto; o teste dos nove cenários com o painel aberto consome quase tudo).

**2. Build local da nova imagem (conferência antes de publicar)**
```bash
cd apps/evm-simulator
docker build --target test -t verity-evm-simulator:test .
docker run --rm --network none verity-evm-simulator:test        # esperado: 138 passed
docker build -t verity-evm-simulator:release .                   # imagem de execução (estágio release)
```
**3. Publicação do simulador no Render (manual)**
- Serviço web separado do `verity`: Language Docker, Root Directory `apps/evm-simulator`, Dockerfile Path `./Dockerfile`, Docker Context `.`, Docker Command vazio, health check `/health`.
- Variáveis: `SIMULATOR_ALLOWED_ORIGINS` (origem da página que usa o painel, por exemplo `https://verity-platform-two.vercel.app`), `SIMULATOR_TRUSTED_PROXY_HOPS=0`, `SIMULATOR_CLOUDFLARE_IPS` vazia e, se decidido, `SIMULATOR_SIMULATIONS_PER_MINUTE`. `SIMULATOR_DIVERGENT_CONTRACT_BIN` já vem da imagem.
- Manual Deploy do commit publicado e espera do health check verde.

**4. Conferência do simulador publicado (HTTPS)**
```bash
SIM=https://<simulador>.onrender.com
curl -sS "$SIM/health"                                          # {"status":"OK","anvil":"OK","chain_id":31337}
curl -sS "$SIM/api/v1/scenarios" | jq '[.scenarios[].scenario_id] | length'   # 9
curl -sS "$SIM/api/v1/scenarios" | jq '.fixtures'               # DEMO_TOKEN e DIVERGENT_TEST_CONTRACT
curl -sSv "$SIM/health" 2>&1 | grep -E 'SSL certificate verify ok|subject:'   # certificado válido
```
**5. Configuração do backend principal (manual)**
- No serviço `verity`: `EVM_SIMULATOR_API_URL=https://<simulador>.onrender.com` (só a origem, sem barra final de caminho) e, se necessário, `EVM_SIMULATOR_TIMEOUT_SECONDS` (padrão 15).
- Manter `EVM_SIMULATOR_ORIGIN` e `VITE_EVM_SIMULATOR_API_URL` como estão (só para o painel do navegador).
- Salvar e reiniciar o serviço `verity`.

**6. Validação de ponta a ponta no ambiente publicado**
```bash
API=https://verity-vxp8.onrender.com
curl -sS "$API/api/v1/transactions/catalog" | jq '.ruleset_version, .profiles'   # "1.2.0", 2
# Os nove cenários, pela API principal (o backend chama o simulador). Pausa para o limite por minuto.
curl -sS "$SIM/api/v1/scenarios" | jq -c '.scenarios[] | {id: .scenario_id, tx: .transaction}' |
while read -r item; do
  id=$(jq -r .id <<<"$item")
  jq '.tx + {simulate: true}' <<<"$item" |
    curl -sS -X POST "$API/api/v1/transactions/analyses" -H 'Content-Type: application/json' -d @- |
    jq -c --arg id "$id" '{id: $id, mode, simulation, reason: .simulation_reason,
      real: .simulation_evidence.real_execution, profile: .contract.profile_status,
      rules: [.findings[] | select(.rule_id | IN("R-TX-002","R-TX-017","R-TX-018","R-TX-019"))
              | "\(.rule_id)=\(.outcome)"]}'
  sleep 8
done
```
Resultado esperado por cenário (o mesmo do teste `test_every_simulator_scenario_through_the_real_simulator`):

| Cenário | Esperado |
|---|---|
| todos | `mode` `SIMULATED`, `simulation` `COMPLETED`, `real: false` |
| `APPROVE_LIMITED`, `TOKEN_TRANSFER`, `TRANSFER_FROM` | R-TX-017, R-TX-018 e R-TX-019 `NOT_TRIGGERED`; perfil `PROFILE_MATCHED` |
| `APPROVE_UNLIMITED` | R-TX-001 `TRIGGERED`; R-TX-002 `NOT_TRIGGERED` |
| `APPROVE_ABOVE_BALANCE` | R-TX-002 `TRIGGERED` |
| `TRANSFER_FROM_REJECTED` | R-TX-017 `TRIGGERED`; R-TX-018 e R-TX-019 `NOT_EVALUATED` |
| `NATIVE_TRANSFER` | R-TX-018 `NOT_TRIGGERED`; delta nativo do remetente = −(valor + `fee_wei`) |
| `DIVERGENT_APPROVE` | R-TX-018 e R-TX-019 `TRIGGERED` |
| `DIVERGENT_TRANSFER_EVENT` | R-TX-019 `TRIGGERED`; R-TX-018 `NOT_TRIGGERED` |

**7. Indisponibilidade, timeout e análise estática**
- Simulador hibernado (mais de 15 min sem uso) ou suspenso no Render: repetir um cenário pela API. Esperado: HTTP 200, `mode` `STATIC`, `simulation` `SIMULATION_UNAVAILABLE`, `simulation_reason` `SIMULATOR_TIMEOUT` ou `SIMULATOR_UNAVAILABLE`, R-TX-020 `TRIGGERED` e as regras estáticas iguais às de uma análise sem simulação (por exemplo, R-TX-001 em `APPROVE_UNLIMITED`).
- Três falhas seguidas: a quarta volta `SIMULATOR_TEMPORARILY_DISABLED` sem chamar o simulador; depois de 30 s, volta a tentar.
- Análise estática sem simulação (`simulate: false`) e as cinco redes públicas (`chain_id` 1, 137, 56, 42161, 8453, inclusive com `simulate: true`): HTTP 200, `mode` `STATIC`; com `simulate: true`, `simulation_reason` `SIMULATION_NOT_SUPPORTED`.
- Evidência enviada pelo cliente: `POST` com um campo extra (por exemplo, `"simulation_evidence": {}`) responde 422.
- Na tela: o painel mostra "Resultado simulado (não é execução real)" e, com o simulador fora, "Simulação: não concluída" com o motivo.

**8. Reversão (manual)**: apagar `EVM_SIMULATOR_API_URL` do serviço `verity` e reiniciar. A análise volta a `SIMULATOR_NOT_CONFIGURED` com o `RuleSet` 1.1.0, sem perder a análise estática.

## Evidências (execução local, WSL Ubuntu 24.04, Docker, 2026-12-04)
- **Testes:** `docker build --target test` seguido de `docker run --network none` deu **69 aprovados**. São 23 de integração com Anvil real, 5 de resiliência com processo real e 41 unitários. Ruff e mypy strict sem apontamentos.
- **Imagem de execução** (`--target runtime`, 68 MB, usuário sem privilégio):
  - health OK em cerca de 1,1 s depois do início;
  - `APPROVE_UNLIMITED` respondeu 200 em 0,08 a 0,10 s;
  - `curl` ao IP do container na porta 8545 foi **recusado**, e o IP do container na porta 7860 respondeu 200;
  - a tabela de portas do container tem só `127.0.0.1:8545` e `0.0.0.0:7860`.
- Nada foi publicado. Nenhum teste rodou contra produção.
- **2026-12-06:** `docker build --target test` seguido de `docker run --network none` deu **130 aprovados**: inclui `tests/test_http_limits.py` (identificação do cliente, rate limit, pedidos simultâneos e fila). Ruff e mypy strict sem apontamentos. As medições com recursos limitados estão em "Medições em container limitado".

- **2026-12-06, etapa 6 (D-TX-5):** `docker build --target test` seguido de `docker run --network none` deu **138 aprovados** (inclui `tests/test_integration_evidence.py`: gás e taxa, hashes de código, fixture divergente e restauração). A imagem de execução respondeu com 9 cenários e as fixtures `DEMO_TOKEN` e `DIVERGENT_TEST_CONTRACT`. Com ela no loopback, `apps/backend/tests/integration/test_simulation_api.py` (com `VERITY_TEST_SIMULATOR_URL`) deu **18 aprovados**, incluindo os nove cenários pela API principal. Nada foi publicado; nenhum teste rodou contra o Render.

## Limitações
- Rede local de demonstração: não é Ethereum, Sepolia nem outra rede pública. O hash só existe nesse nó, que é descartado.
- O token e as contas são sintéticos. O símbolo e as casas decimais exibidos vêm do simulador, que conhece o próprio token.
- Não há `setApprovalForAll` nem ERC-721 no simulador: a análise estática cobre, mas a execução não.
- A fixture `DivergentToken` é deliberadamente fora do padrão e existe só para testar R-TX-018 e R-TX-019; não representa token real.
- Chamadas do backend saem de um único IP; com o simulador hibernando, a análise simulada volta `SIMULATOR_TIMEOUT` até ele acordar.
- Execuções em série (um nó por instância); com muita concorrência, a resposta é "ocupado".
- Rate limit e fila em memória: valem para uma instância.
- A identificação por cliente atrás do Cloudflare depende de conferir a cadeia real de proxies. Até lá, todos os clientes dividem um balde.
- Falha na partida encerra o processo (código 3); a nova tentativa depende da plataforma.
- Com 0,1 CPU, a partida ficou a cerca de 5 s do limite de 20 s do Anvil.
- A taxa de gás em ETH de teste pode variar entre execuções.
