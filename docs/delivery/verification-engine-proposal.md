# Motor de Verificação Inteligente: proposta e estado de entrega

Data: 2026-12-02. Branch: `feat/verification-engine`. Esta versão incorpora as decisões D1 a D7 do responsável pelo produto e registra o que já foi entregue e medido. Nada aqui foi publicado nem implantado.

Papéis aplicados por etapas (o repositório tem orientações de agentes, não agentes executáveis; nenhum agente especializado foi invocado): Backend Architect, Security Engineer, Performance Engineer, Frontend Architect, UX/UI, QA e Code Reviewer.

## 1. Decisões aprovadas

| Decisão | Resumo | Onde está registrada |
|---|---|---|
| D1 | Três estados do ADR-0009; campos novos `completeness` e `threat_signals` | ADR-0009 (nota de 2026-12-02) |
| D2 | Consultas externas só em pacotes isolados; núcleo determinístico e sem rede | ADR-0020 (Proposed), ADR-0008 (nota) |
| D3 | Leitura em Ethereum (1), Polygon (137), BNB Smart Chain (56), Arbitrum One (42161) e Base (8453); Anvil 31337 nos testes | ADR-0005 (emenda) |
| D4 | Sourcify v2 só como ABI complementar, sem substituir o catálogo fechado | ADR-0021 (Proposed), ADR-0016 (nota) |
| D5/D6 | Base institucional CVM e BCB no PostgreSQL, ingestão diária às 23:00 (America/Sao_Paulo), cruzamento CNPJ e RDAP | ADR-0022 (Proposed) |
| D7 | Nunca enviar mensagem integral a terceiros; indicadores mínimos por fonte | ADR-0020 (tabela de dados) |
| Desempenho | p95 abaixo de 6000 ms, p99 abaixo de 8000 ms, falha abaixo de 1 %, deadline interno de 7500 ms, timeout do cliente de 10 s | D-PERF-1 no registro de decisões |

Questões abertas novas: Q-ETL-1 (licenças das fontes), Q-ETL-2 (agendador), Q-ETL-3 (contexto dono dos dados), Q-EVM-1 (provedores de RPC), Q-SRC-1 (termos do Sourcify). A decisão sobre o seletor com oito tipos segue a seção 4.

## 2. Diagnóstico resumido do estado atual

- Motor determinístico: normaliza, compara por igualdade exata contra o registro assinado (Ed25519, JCS, âncoras, validade de até 24 h, anti-rollback) e responde um dos três estados com `reason_codes`. Sem rede, DNS nem LLM; teste de arquitetura impõe isso.
- Trust, mensagens (extração de URL, e-mail, telefone, código e carteira), incidentes e análise estática de transações existem; carteira ainda não tem fluxo (`INPUT_TYPE_NOT_SUPPORTED`).
- O PostgreSQL guarda marca d'água, auditoria, outbox, contadores e incidentes; não guarda os canais confiáveis.
- Limitações já medidas pelo corpus (seção 5): e-mail com caixa diferente na parte local, host digitado sem esquema no tipo URL, domínio nu e endereço ofuscado em mensagem, e nenhuma análise linguística.

## 3. Modelo de evidências compatível com D1 (proposta)

Mudanças aditivas na resposta; os campos atuais (`state`, `reason_codes`, `registry_version`, `checked_at`, `next_safe_action`) não mudam, e o contrato antigo continua válido.

```
{
  "analysis_id": "…",                       // identificador da análise (sem o valor consultado)
  "input_type": "DOMAIN",
  "state": "NOT_RECOGNIZED",                // um dos três estados (ADR-0009)
  "reason_codes": ["NO_MATCH"],
  "completeness": "PARTIAL",                // COMPLETE | PARTIAL
  "evidence": [
    { "source": "REGISTRY", "kind": "EXACT_LOOKUP", "outcome": "NO_MATCH",
      "observed_at": "…", "duration_ms": 3, "cache": { "hit": true, "age_seconds": 42 },
      "limitations": [] }
  ],
  "threat_signals": [                       // só com evidência concreta de fonte nomeada
    { "type": "LISTED_BY_THREAT_SOURCE", "source": "…", "observed_at": "…", "evidence_ref": "…" }
  ],
  "sources_unavailable": [ { "source": "RDAP", "reason": "TIMEOUT", "attempted_at": "…" } ],
  "registry_version": { "trust_epoch": 1, "sequence": 2 },
  "registry_expires_at": "…",
  "timings": { "total_ms": 812, "by_source_ms": { "REGISTRY": 3, "RDAP": 2500 } },
  "next_safe_action": "…"
}
```

Regras: cada evidência tem fonte, resultado, horário, duração, origem e idade do cache e limitações; fonte falha entra em `sources_unavailable`; `threat_signals` nunca altera o estado; nenhuma evidência externa produz `RECOGNIZED`; nenhum campo traz o valor consultado, o texto da mensagem ou dados pessoais.

## 4. Seletor atual para oito tipos (plano, sem ativar consultas externas)

O seletor do modo Instituição hoje oferece cinco tipos, e a mensagem tem seu modo próprio. O plano é oferecer os oito tipos no mesmo componente, **mostrando como disponível só o tipo que tem fluxo real**:

| Tipo pedido | Fluxo existente hoje | Tratamento no seletor |
|---|---|---|
| Link / URL | `URL_ORIGIN` contra o registro | Disponível |
| Domínio | `DOMAIN` contra o registro | Disponível |
| E-mail | `EMAIL` contra o registro | Disponível |
| Telefone | `PHONE_TEST` (números de teste do registro) | Disponível, com o texto "telefones de teste" |
| Código de referência | `INSTITUTION_REFERENCE_CODE` | Disponível |
| Mensagem | `POST /api/v1/verifications/message`, hoje em modo separado | Disponível; integra-se ao seletor mantendo a área de texto ampla |
| Carteira | Sem fluxo (`INPUT_TYPE_NOT_SUPPORTED`) | Listada como "ainda sem análise", desabilitada, sem resultado simulado |
| Transação | Análise estática na tela Transações | Atalho para a tela Transações; não vira campo do mesmo formulário |

Carteira e transação on-chain só passam a "disponível" quando houver adaptador real (ADR-0005, emenda). Nenhum tipo exibe resultado fictício. A API unificada (`POST /api/v1/verification/analyze`) entra como fachada que despacha para os serviços existentes; o contrato atual continua.

## 5. Corpus rotulado e medição (entregue)

Local: `apps/backend/tests/evaluation` (corpus em JSON, métricas puras, execução contra o app real com SQLite e registro assinado sintético, relatório por linha de comando e testes). Dados 100 % sintéticos (`.example`, telefones e códigos de teste); nenhum dado real ou de vítima.

Definição: classe positiva = canal legítimo, que deveria ser `RECOGNIZED`. Falso positivo = confirmação indevida (qualquer não legítimo, revogado ou indeterminável reconhecido). Falso negativo = canal legítimo não reconhecido. Casos ambíguos (por exemplo, `www.glina.example`, que o registro não lista) ficam fora das contas e são reportados à parte. Divergências conhecidas são rotuladas (`known_gap`) e o teste falha se elas mudarem sem atualização do corpus.

Resultado da execução de 2026-12-02 (50 identificadores e 11 mensagens):

| Grupo | VP | FP | FN | VN | Ambíguos | Precisão | Recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| Todos os identificadores | 14 | 0 | 2 | 31 | 3 | 1,000 | 0,875 |
| Domínio | 4 | 0 | 0 | 10 | 2 | 1,000 | 1,000 |
| E-mail | 2 | 0 | 1 | 6 | 1 | 1,000 | 0,667 |
| URL | 4 | 0 | 1 | 8 | 0 | 1,000 | 0,800 |
| Telefone | 2 | 0 | 0 | 2 | 0 | 1,000 | 1,000 |
| Código de referência | 2 | 0 | 0 | 3 | 0 | 1,000 | 1,000 |
| Carteira (sem fluxo) | 0 | 0 | 0 | 2 | 0 | n/d | n/d |
| Mensagens: extração de identificadores | 11 | 0 | 2 | 0 | 0 | 1,000 | 0,846 |
| Mensagens: sinalização (phishing = positivo) | 6 | 0 | 2 | 3 | 0 | 1,000 | 0,750 |

Acurácia de estado (fora dos ambíguos): 0,957. Falsas confirmações: nenhuma. Falsos negativos: `KG-URL-NO-SCHEME` (host legítimo sem esquema no tipo URL) e `KG-EMAIL-LOCALPART-CASE` (caixa da parte local). Sinalização de mensagem perde os casos `KG-NO-LINGUISTIC-ANALYSIS` (só engenharia social, sem identificador) e `KG-OBFUSCATION`. `KG-BARE-DOMAIN-IN-MESSAGE` aparece na extração.

Limitações: o corpus é pequeno, foi escrito pela própria equipe (rótulos não independentes) e cobre só o registro sintético; precisão 1,000 neste corpus não generaliza. Transações não estão no corpus (a análise estática tem suíte própria). Falsos positivos e negativos em mensagens reais continuam sem medição (Q-MEAS-1).

## 6. Métricas de latência e erros do motor (entregue)

- `verification_latency`: contagem por tipo de entrada e faixa de latência (`LE_50MS` a `LE_10S` e `GT_10S`), gravada em `shared_metric_counters`, sem identificador nem valor consultado; o tipo desconhecido do cliente vira `UNKNOWN`.
- `verification_internal_error`: falhas internas por tipo de entrada; a resposta continua `UNABLE_TO_CONFIRM`.
- Percentis lidos das faixas são **estimativas pelo limite superior da faixa**. Para percentis exatos, o relatório do corpus mede o tempo de cada chamada.
- Cache hit, miss e expirado, tempo por fonte e contagem de resultados parciais entram com as fontes externas (fases seguintes).

Latência em processo, 20 repetições por caso (ms), cliente de teste e SQLite em disco temporário: não inclui rede, TLS nem o ambiente publicado e **não comprova a meta de 10 s em produção**.

| Tipo | Amostras | p50 | p95 | p99 | Máximo |
|---|---:|---:|---:|---:|---:|
| Domínio | 320 | 26,10 | 45,56 | 71,46 | 106,87 |
| URL | 260 | 23,16 | 29,38 | 35,11 | 62,96 |
| E-mail | 200 | 21,75 | 25,45 | 28,12 | 29,73 |
| Telefone | 80 | 22,12 | 25,50 | 34,80 | 34,80 |
| Código de referência | 100 | 22,13 | 24,14 | 24,83 | 25,09 |
| Mensagem | 220 | 22,77 | 40,19 | 44,29 | 48,00 |
| Carteira (sem fluxo) | 40 | 22,27 | 25,38 | 32,45 | 32,45 |

## 7. Plano das etapas autorizadas e ainda não implementadas

### 7.1 Ingestão CVM e BCB (ADR-0022)
Fontes conferidas, formato e periodicidade, pipeline de 12 passos, modelo de dados com CNPJ completo, agendamento às 23:00 em `America/Sao_Paulo` e a regra de preservar a última versão válida estão no ADR-0022. **Atualização de 2026-12-03:** os bloqueios Q-ETL-1 a Q-ETL-3 foram decididos e a ingestão dos três conjuntos aprovados está implementada e testada localmente (ADR-0022, `docs/domain/regulatory-sources.md`, `docs/operations/regulatory-etl.md`). O conjunto do BCB traz só a raiz do CNPJ e descreve processos em aberto (Q-ETL-4). Conjuntos com pessoa física seguem fora.

Modelo de evidência cadastral (entregue em nível de domínio): CNPJ completo coincidente é correspondência positiva; CNPJ divergente é inconsistência, sem bloqueio; só a raiz coincidente é evidência parcial e inconclusiva; CNPJ ausente no RDAP é informação indisponível, não divergência; ausência na CVM e no BCB é "não encontrada nas bases consultadas", sem sentido de fraude. Nenhum estado novo: usa-se `completeness` e `threat_signals`.

### 7.2 Redes EVM (ADR-0005, emenda)
Um adaptador por rede, chain ID real validado por RPC, RPC primário e secundário, timeout, rate limit, retry controlado e circuit breaker, leitura separada de decodificação e simulação, sem assinar nem transmitir. Bloqueio: escolha dos provedores (Q-EVM-1).

### 7.3 Testes de desempenho com k6 (proposta)
- **Local:** `performance/k6/` na raiz do repositório (não há diretório de desempenho hoje; o k6 não é pytest), com um script por tipo de entrada: domínio, URL, e-mail, telefone, código, mensagem, carteira, transação e CNPJ. Os payloads nunca se misturam.
- **Limites (falham o CI):** p95 abaixo de 6000 ms; p99 abaixo de 8000 ms; taxa de falha HTTP abaixo de 1 %; deadline interno da API de 7500 ms; timeout do cliente de 10 s.
- **Ambiente do CI:** aplicação real, PostgreSQL de serviço, fontes externas substituídas por servidores simulados com respostas gravadas e latências controladas, Anvil local para RPC. Nenhuma carga vai a serviço externo real.
- **Métricas customizadas por fonte e etapa:** o backend informará `timings` na resposta (e `Server-Timing`) por DNS, RDAP, base local, RPC, decodificação e consolidação; o k6 registra tendências por etapa, separando a latência do servidor da latência percebida pelo cliente (`http_req_duration`).
- **Ferramenta:** o k6 é informado como AGPL-3.0; seria usado só no CI, sem incorporar ao produto. Conferir contra a regra de copyleft antes de adotar (mesma questão do Q-LIC-1).
- Nenhum resultado de k6 existe ainda; a meta só será declarada cumprida com execução e evidência.

### 7.4 Degradação segura (contrato)
| Falha | Estado | Completude | O que a resposta informa |
|---|---|---|---|
| RDAP, DNS, lista de ameaças ou RPC indisponível ou lento | O calculado pelo registro | `PARTIAL` | Fonte e horário da tentativa; resultado das fontes locais preservado |
| Registro expirado, assinatura inválida ou rollback | `UNABLE_TO_CONFIRM` | `PARTIAL` | Motivo já existente; nunca confirmação positiva |
| Base CVM e BCB desatualizada | Inalterado | `COMPLETE`, com aviso | Idade dos dados e "atualização atrasada"; registros não são apagados |
| Base CVM e BCB indisponível | Inalterado | `PARTIAL` | Fonte indisponível; sem acusação |
| Evidência com cache expirado | Nunca sustenta confirmação positiva | `PARTIAL` | Distingue cache expirado de fonte indisponível |

## 8. Estratégia de entrega por etapas

| Etapa | Entrega | Situação |
|---|---|---|
| 1 | Proposta e ADRs (D1 a D7) | Entregue como documentação; ADR-0020, 0021 e 0022 em Proposed |
| 2 a 5 | Modelo institucional, ETL CVM, ingestão BCB, validação no PostgreSQL | Implementadas e testadas localmente em 2026-12-03 (SQLite e PostgreSQL 17 local, fontes reais em SQLite temporário). Workflow não executado no GitHub; nada publicado em PostgreSQL de produção |
| 6 | CNPJ e RDAP como evidências | Parcial: consulta por CNPJ na API e regra `assess_cadastral` com testes. Sem adaptador RDAP; depende do ADR-0020 |
| 7 e 8 | Adaptadores EVM e cinco redes | Não iniciadas; dependem de Q-EVM-1 |
| 9 | Testes k6 | Plano na seção 7.3 |
| 10 | Degradação e observabilidade | Métricas de latência e erro do motor atual entregues; por fonte, nas fases com fontes |
| Corpus e medição | Corpus rotulado, precisão, recall, falsos positivos e negativos | Entregue (seção 5) |
| Roteiro de 30 minutos | Componente do detalhe do incidente | Entregue; revisado visualmente em 1366 px e 320 px |
| 11 | Documentação | Esta atualização |

## 9. Riscos

- Latência de fontes externas e partida a frio no Render podem comprometer as metas; só a medição com k6 e no ambiente publicado mostra.
- Termos e limites de RDAP, URLhaus, Sourcify, RPC públicos, CVM e BCB ainda não foram verificados.
- A ingestão exige segredo de banco no agendador e usuário de privilégio mínimo.
- O corpus não tem rótulos independentes; ele detecta regressão e lacunas conhecidas, não mede desempenho em campo.
