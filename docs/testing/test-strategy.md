# Test Strategy

## Pirâmide

1. **Unitários:** value objects, normalização, regras de estado, risco e templates da Lina.
2. **Integração:** repositórios, assinatura Ed25519, API e adaptador Anvil local.
3. **Contrato:** schemas HTTP e DTOs entre contextos.
4. **Frontend:** componentes, estados de erro, acessibilidade e temas.
5. **E2E:** jornadas principais com dados sintéticos.
6. **Segurança:** testes contra a cópia do laboratório explicitamente autorizada.

## Casos mínimos de Trust

- assinatura válida;
- payload alterado;
- assinatura inválida;
- registro expirado;
- `not_before` futuro;
- sequência inferior à última sequência confiável;
- canal revogado;
- domínio semelhante, mas diferente;
- IDN/punycode;
- serviço indisponível;
- chave desconhecida/rotacionada.

## Métricas

Medir verdadeiros positivos, falsos positivos, verdadeiros negativos e falsos negativos separadamente. Explicar conjunto sintético, tamanho, limites e casos não cobertos. Não apresentar acurácia isolada como prova de segurança.

### Corpus rotulado e avaliação do motor (implementado em 2026-12-02)

- Local: `apps/backend/tests/evaluation`. O corpus (`corpus.json`) é sintético (domínios `.example`, telefones e códigos de teste), com rótulo humano por caso (`LEGITIMATE`, `NOT_LEGITIMATE`, `REVOKED`, `UNDETERMINABLE`, `AMBIGUOUS`), estado esperado e, quando o motor diverge do rótulo, a lacuna conhecida (`known_gap`) com o comportamento atual.
- Classe positiva: canal legítimo que deveria ser `RECOGNIZED`. Falso positivo é a confirmação indevida; falso negativo é o canal legítimo não reconhecido. Casos ambíguos ficam fora das contas. Mensagens têm duas medições: extração de identificadores e sinalização de phishing (algum identificador extraído não foi `RECOGNIZED`).
- Execução: `pytest tests/evaluation` (invariante de zero falsa confirmação, falsos negativos iguais às lacunas documentadas, extração e estados das mensagens) e relatório com precisão, recall, taxas e latência em processo: `PYTHONPATH=src:../../packages/trust-core/src uv run --frozen python -m tests.evaluation.report --repeats 20`, em `apps/backend`.
- Limites: corpus pequeno e escrito pela própria equipe; transações fora do corpus; a latência é em processo e não vale como medição do ambiente publicado. Resultados em `docs/delivery/verification-engine-proposal.md`.

### Latência e erros do motor

O motor grava `verification_latency` (tipo de entrada e faixa) e `verification_internal_error` em `shared_metric_counters`, sem identificador. Testes: `tests/unit/test_metrics_latency.py` e `tests/integration/test_verification_latency.py`.

### Registro assinado: monitor e indicador (implementado em 2026-12-03)
- Backend: `tests/unit/test_check_registry.py`. Documentos assinados com chave efêmera e rede simulada. Cobre validade, margem de 6 h e margem configurável, expirado com assinatura válida, ainda não vigente, validade acima de 24 h, payload adulterado, chave fora das âncoras, schema inválido, encadeamento e rollback, conflito de sequência, `previous_document_hash` errado, candidato sem renovação, publicado igual e diferente, 503, aplicação inacessível, só URL https e CLI sem material de chave. Resultado local em 2026-12-03: 31 aprovados.
- Frontend: `src/test/registry_status.test.tsx` (classificação por motivo, indicador discreto quando vigente, código só em "Detalhes técnicos", aviso sobre fraude).
- Workflow: `registry-monitor.yml` conferido com `actionlint` 1.7.7; ainda não executado no GitHub.
### Laboratório e regressões do D-10 (implementado em 2026-12-03)
- `security-lab.yml` (Juice Shop isolado, regressões da VERITY e relatório) reproduzido localmente: 194 casos aprovados. Matriz: `docs/security/d10-lab-test-matrix.md`. Ainda não executado no GitHub.
### Análise heurística de phishing (implementado em 2026-12-03)
- Backend: `tests/unit/trust/test_phishing.py` (mensagem legítima, urgência com link, pedido de credencial e frase de aviso com negação, marcas e grafias alteradas, caractere Unicode confundível, links ofuscados e texto comum que não pode virar link, múltiplos links, domínio registrado, domínio ausente, registro indisponível ou expirado, mensagem sem URL, entrada acima do limite, limite de links, entradas adversariais, não alteração dos resultados existentes, falha do analisador, vocabulário vetado) e `tests/integration/test_phishing_api.py` (contrato aditivo, degradação sem registro, texto não registrado em log nem em banco).
- Frontend: `apps/frontend/src/test/phishing_analysis.test.tsx` (painel, endereços como texto, estados dos itens intactos) e dois casos em `api.test.ts` (análise válida mantida; malformada descartada sem perder a verificação).
- Resultado de 2026-12-03 nos arquivos tocados: backend 69 aprovados e 7 ignorados (variantes PostgreSQL) nos dois arquivos novos, 582 aprovados e 46 ignorados incluindo `tests/unit/trust`, os testes de API de mensagem, latência e arquitetura; frontend 31 aprovados em 5 arquivos e `typecheck` sem erro. A suíte completa não foi executada nesta etapa.
- Não coberto: taxa de falsos positivos e negativos (exige o corpus de V-08), mensagens reais, outros idiomas e medição de latência em ambiente publicado.
### ETL regulatório CVM e BCB (implementado em 2026-12-03)
- Fixtures sintéticas no formato real (ISO-8859-1, `;`, ZIP com `cad_intermed_resp.csv` presente para provar que não é lido; respostas OData do BCB). Nenhum teste acessa os servidores oficiais. Apoio em `tests/regulatory_support.py`.
- Unitários: `test_cnpj.py` (numérico e alfanumérico, dígitos verificadores), `test_cadastral_evidence.py` (CNPJ completo igual e divergente, mesma raiz com filiais diferentes, RDAP ausente, empresa legítima ausente das bases), `test_regulatory_sources.py` (cabeçalho alterado, encoding inesperado, CNPJ inválido, ZIP corrompido, linhas de pessoa física do BCB, ausência de dados pessoais) e `test_egress.py` (allowlist, HTTPS, limites).
- Integração: `test_regulatory_etl.py` (download ok, fonte indisponível, reprocessamento idempotente, falha na transação preserva a última carga, duas execuções concorrentes pelo lease, limites de rejeição e encolhimento), `test_regulatory_api.py` e `test_regulatory_cli.py` (códigos de saída, resumo sem CNPJ).
- Arquitetura: `test_regulatory_workflow.py` (segredo só em Secrets, permissões mínimas, `concurrency`, timeout, `workflow_dispatch`) e regras de rede em `test_dependency_rules.py` (só o cliente de saída importa rede).
- Resultado de 2026-12-03: SQLite 1404 aprovados e 163 ignorados; PostgreSQL 17 local 1283 aprovados e 1 ignorado; Ruff e mypy sem erros.
- Não coberto: execução do workflow no GitHub (sem `actionlint` nesta rodada), conexão ao Neon e comportamento das fontes fora do que foi observado em 2026-12-02 e 2026-12-03.
### Testes de desempenho com k6 (planejado, não implementado)

Metas: p95 abaixo de 6000 ms, p99 abaixo de 8000 ms, falha HTTP abaixo de 1 %, deadline interno de 7500 ms e timeout do cliente de 10 s, com um cenário por tipo de entrada, fontes simuladas e Anvil, sem carga em serviço externo e com limites que falham o CI. Detalhes na proposta do motor de verificação.

## EVM

Testar chain ID permitido, endpoint rejeitado, calldata inválida, função desconhecida, approval limitado, approval ilimitado, spender reconhecido/não reconhecido e falha do nó. Confirmar que a simulação reverte o snapshot e não persiste estado.

## Evidências

Guardar comandos, versões, timestamp, resultado e commit. Não incluir segredos, tokens ou dados reais. Screenshots não substituem logs de teste.
