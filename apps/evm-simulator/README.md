# VERITY: simulador EVM isolado

FastAPI na porta pública (`PORT`, padrão 7860) e Anvil só em `127.0.0.1:8545`, chain ID 31337, com o token sintético `DemoToken`, a fixture divergente de teste `DivergentToken` (D-TX-5, só para R-TX-018 e R-TX-019) e as contas públicas de teste do Anvil. Nove cenários; resposta no contrato `simulation-evidence-v1`, usada também pelo backend principal (ADR-0024, emenda de 2026-12-06). Cada execução roda sob snapshot e o estado é restaurado no fim. Decisão: ADR-0024 (Proposed). Operação, segurança e evidências: `docs/operations/evm-simulator.md`.

```bash
# testes com Anvil real, sem rede
docker build --target test -t verity-evm-simulator:test .
docker run --rm --network none verity-evm-simulator:test

# imagem de execução
docker build --target runtime -t verity-evm-simulator .
# sem --target (como o Render faz): o último estágio, `release`, é igual a `runtime`
docker run --rm -p 127.0.0.1:7860:7860 -e SIMULATOR_ALLOWED_ORIGINS=http://localhost:5173 verity-evm-simulator
```

Rotas: `GET /health`, `GET /api/v1/scenarios`, `POST /api/v1/simulations`. Não existe proxy RPC.
