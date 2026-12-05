# Prontidão do módulo de exportação ODbL (CVM/BCB)

- Data: 2026-12-05.
- Branch: `feat/dynamic-verification`, HEAD `2839b42`, com todas as alterações pendentes da árvore de trabalho, sem commit.
- Escopo: pacote público da base derivada (`/api/v1/regulatory/derived-database` e `.../package.zip`), manifesto, identidade do gerador, cache, limite de taxa, atribuição e documentação ligada a eles.
- Método:
  - leitura do código;
  - testes direcionados em SQLite e em PostgreSQL 17 descartável (Docker local, imagem já presente);
  - sondas locais em `/tmp`, com fixtures sintéticas e sem chamadas externas;
  - nenhuma consulta à produção.
- **Isto não é parecer jurídico** e não declara conformidade com a ODbL.
- Documentos anteriores preservados: `odbl-cvm-bcb-matrix.md` e `odbl-final-assessment.md` (seções 1 a 13).

## 1. Resumo executivo

- **A implementação técnica está completa para uma PR revisável:**
  - pacote determinístico;
  - identidade do gerador por conteúdo;
  - cache invalidado por publicação;
  - leitura `REPEATABLE READ` no PostgreSQL;
  - balde de limite próprio;
  - atribuição à fonte original e à base derivada;
  - nenhum vazamento de caminho, dado pessoal ou segredo nas respostas.
- **Um bloqueio de CI foi encontrado e corrigido nesta auditoria:** o commit `2839b42` tinha um erro de `mypy` em `tests/unit/lina_chat/test_analysis_context.py` (anotação de tipo ausente). O CI roda `uv run --frozen mypy` em cada pull request e falharia. A correção é só a anotação do tipo da variável no teste.
- **A publicação continua bloqueada** por pendências que não são técnicas: validação jurídica (4.3, 4.4(b), 4.5(b), 4.7, `absent_since`, LGPD), termos dos portais e avisos das fontes não confirmados, e a resposta da organização sobre B-2.
- **Também bloqueiam a publicação:**
  - merge e deploy da branch, que ainda não aconteceram;
  - a origem do commit em produção, não configurada no `render.yaml`;
  - a suíte completa, que não foi executada nesta auditoria.
- **Recomendação:** PR tecnicamente revisável; publicação bloqueada (seção 8).

## 2. Matriz de conformidade técnica

Classificação: **Implementado e testado**, **Implementado, mas não validado**, **Pendente de decisão jurídica**, **Não implementado**, **Não confirmado por falta de evidência**.

### 2.1 Identidade e integridade do pacote
| Item | Situação | Evidência |
|---|---|---|
| `generator.code_sha256` sobre os 10 arquivos de `GENERATOR_SOURCES` | Implementado e testado | `test_generator_identity_covers_the_running_tree`, `test_two_different_trees_without_commit_get_different_versions`, `test_fingerprint_ignores_line_endings_and_marks_missing_files` |
| Cobertura dos arquivos que influenciam a geração | Implementado, mas não validado | Ficam fora da impressão digital, embora influenciem o resultado: `shared/kernel/clock.py` (`to_rfc3339` formata `published_at` e `absent_since`), `trust/infrastructure/regulatory/cli.py` (roteia o parser), `egress.py` (download), as versões de Python, zlib e SQLAlchemy (fixadas pelo `uv.lock` e pela imagem, mas não registradas) |
| Commit e origem | Implementado e testado | `VERITY_GIT_COMMIT` ou `RENDER_GIT_COMMIT`, aceitos só se forem hash Git; senão `unknown` (`test_generator_info_never_invents_a_commit`) |
| Estado da árvore | Implementado e testado | `tree_state` sempre `not_verified` em execução. `scripts/odbl-generator-identity.py` responde `CLEAN` ou `MODIFIED` (testes com repositório Git temporário). Nesta árvore, contra `2839b42`, respondeu `MODIFIED` com 4 arquivos, o que está correto |
| `version.id`, manifesto, ZIP, `ETag` e `package_sha256` coerentes | Implementado e testado | Sonda: `package_sha256` do manifesto igual ao `ETag` do ZIP, em SQLite e PostgreSQL. O manifesto da rota JSON tem dois campos a mais que o `manifest.json` do ZIP (`package_url` e `package_sha256`) |
| Determinismo entre instâncias e processos | Implementado e testado | Dois processos Python diferentes, sobre o mesmo SQLite, deram o mesmo SHA-256 (`f475bf52…`). Teste com nova instância da aplicação. Mesmos registros em SQLite e PostgreSQL |
| Determinismo entre ambientes diferentes | Implementado, mas não validado | (a) O ZIP usa DEFLATE; outra versão do zlib pode gerar outros bytes, mudando `package_sha256` e `ETag`, mas não `version.id` nem `records.sha256`. A sonda usou zlib 1.3 nos dois bancos. (b) A ordem dos registros vem do `ORDER BY` do banco; no PostgreSQL ela segue a ordenação do banco (`en_US.utf8` no container de teste), que pode diferir da ordenação binária para algumas chaves |
| Integridade de registros, hashes, proveniência e contagens | Implementado e testado | `test_package_is_complete_consistent_and_attributed` (`content_hash` recalculado por registro), `test_absent_since_history_is_exported_consistently`, `test_etl_changes_reach_the_package_through_the_real_store` (SQLite e PostgreSQL) |

### 2.2 Cache e concorrência
| Item | Situação | Evidência |
|---|---|---|
| Invalidação por inclusão, alteração, remoção e republicação | Implementado e testado | Chave com `run_id`; testes de unidade (5 casos) e integração com o ETL real, em SQLite e PostgreSQL |
| Expiração de 300 s | Implementado e testado | `test_changes_outside_the_etl_are_picked_up_after_the_cache_age` |
| Leitura consistente no PostgreSQL | Implementado e testado | Sonda: as duas consultas do `snapshot()` rodaram em `REPEATABLE READ` |
| Leitura consistente no SQLite | Implementado, mas não validado | Sonda: as duas consultas rodaram **fora de transação** (`in_transaction False`, comportamento do driver `sqlite3`). A afirmação da avaliação anterior de que "no SQLite a transação de leitura já vê um único instante" está errada (correção na seção 14 de `odbl-final-assessment.md`). Mitigação existente: `check_consistency` confere as contagens por conjunto e tenta de novo até 3 vezes; uma alteração que não muda as contagens não é detectada nessa leitura. O SQLite é só ambiente local; a demonstração usa PostgreSQL |
| Concorrência e publicação parcial | Implementado e testado | Montagem serializada (8 pedidos simultâneos, 1 leitura); leitura inconsistente refeita e, depois de 3 tentativas, recusada com 503 |
| Várias instâncias | Implementado, mas não validado | Cache e limite de taxa são por processo. Com N instâncias, cada uma monta o seu pacote e o limite efetivo por cliente pode chegar a N × 20/min. A demonstração tem uma instância. Não há Redis nem serviço pago, por decisão |

### 2.3 Segurança e API
| Item | Situação | Evidência |
|---|---|---|
| Limite de taxa independente das verificações | Implementado e testado | Balde `odbl_export` de 20/min (`RATE_LIMIT_ODBL_EXPORT_PER_MINUTE`); testes de esgotamento cruzado |
| Métodos | Implementado e testado | Sonda: `HEAD` e `POST` respondem 405. Não há como contornar o limite por `HEAD` |
| Parâmetros | Implementado e testado | As rotas não recebem parâmetros; consulta extra é ignorada (sonda) |
| Erros | Implementado e testado | 503 `DERIVED_DATABASE_UNAVAILABLE`, sem detalhe interno (`test_database_failure_is_unavailable_without_details`) |
| Vazamento de caminhos, segredos e dados pessoais | Implementado e testado | Sonda: nenhum caminho absoluto (`/home`, `/app`, `/tmp`) no manifesto; só caminhos relativos do repositório em `method.code`. Teste com sentinelas de dados pessoais. Varredura de segredos sem achados |
| Cabeçalhos | Implementado e testado | `Cache-Control: no-store`, `Content-Disposition`, `X-Content-Type-Options: nosniff`, `Content-Security-Policy`, `Referrer-Policy` (sonda) |
| `ETag` e `If-None-Match` | Implementado, mas não validado | O `ETag` é o SHA-256 do ZIP, mas `If-None-Match` não gera 304 (sonda: 200) e `no-store` impede cache intermediário. Não é defeito: o cliente confere a integridade pelo `ETag` ou `package_sha256` |
| Sem autenticação | Implementado e testado | 200 sem credencial (testes e sonda) |
| Links acessíveis na tela | Implementado e testado | Texto descritivo ("Manifesto da base derivada", "Baixar pacote ODbL (ZIP)"), só caminhos da própria API, `download` no ZIP; teste de frontend. Os links aparecem só quando há correspondência, ou seja, com `REGULATORY_CORROBORATION_ENABLED=true` |
| Caminhos relativos no Vercel | Implementado, mas não validado | O rewrite `/api/:path*` de `apps/frontend/vercel.json` aponta para o Render; não foi testado em produção |

### 2.4 Licenciamento e proveniência
| Item | Situação | Evidência |
|---|---|---|
| 4.2(a) e (b): licença e URI com a base e na documentação | Implementado e testado | `manifest.license`, `NOTICE.txt`, `THIRD_PARTY_NOTICES.md` |
| 4.2(c): avisos de copyright das fontes | Não confirmado por falta de evidência | Os arquivos de origem e os termos dos portais não foram conferidos |
| 4.3: atribuição à fonte original e à base derivada | Implementado e testado | `provenance` e `derived_database` em `lookups`, no roteador e na tela |
| 4.3: qual base o aviso deve nomear | Pendente de decisão jurídica | Hoje nomeia as duas |
| 4.4: base derivada sob ODbL | Implementado e testado | D-ODBL-1; `license.scope` |
| 4.4(b): consultas em volume como extração substancial | Pendente de decisão jurídica | `lookups` tem teto de 50 correspondências por raiz e o limite por cliente |
| 4.5(a): separação da base coletiva | Implementado e testado | `trust_reg_*` com escritor único; exportação só de `trust_reg_entities` |
| 4.5(b): Produced Work | Pendente de decisão jurídica | Classificação documentada |
| 4.6: base inteira, legível por máquina, gratuita | Implementado e testado na branch | ZIP com JSON Lines, manifesto e método. **Não publicado em produção** |
| 4.6: método reproduzível | Implementado, mas não validado | `generator` e `method.code`; a impressão digital não cobre tudo (2.1); o commit em produção depende de configuração (seção 6) |
| 4.7: limite de taxa | Pendente de decisão jurídica | 20/min por cliente, balde próprio |
| Histórico `absent_since` | Implementado e testado; retenção pendente de decisão jurídica | Incluído com proveniência e `content_hash` consistentes |
| Dicionários de dados | Implementado e testado como referência | URLs oficiais no manifesto; cópia não incluída (termos não confirmados) |
| Termos dos portais | Não confirmado por falta de evidência | Páginas carregadas por script; só o metadado CKAN foi lido |
| LGPD: pessoas naturais | Implementado e testado quanto ao ETL; pendente de decisão jurídica quanto a empresário individual | O ETL não lê responsáveis, contatos nem CPF; nomes de pessoa jurídica podem conter nome de pessoa física (MEI) |

## 3. Matriz de pendências jurídicas

| # | Cláusula ou tema | Pergunta | Estado |
|---|---|---|---|
| J-1 | 4.4(b) e 4.5(b) | Consultas por CNPJ em volume são Produced Work ou extração de parte substancial? | Aguardando validação jurídica |
| J-2 | 4.4 e 4.6 | `/regulatory/lookups` ativo com a base vazia já é uso público? | Aguardando |
| J-3 | 4.3 | O aviso deve nomear a base original, a derivada ou as duas? | Aguardando |
| J-4 | 4.6 | O histórico `absent_since` precisa ficar no pacote? | Aguardando; política atual: incluir |
| J-5 | 4.7(a) | Um limite de taxa por cliente é compatível? | Aguardando |
| J-6 | LGPD | Registros de empresário individual com nome de pessoa física podem ser republicados? | Aguardando |
| J-7 | Termos dos portais | CVM e BCB acrescentam condições além da ODbL? | Não confirmado |
| J-8 | Edital (B-2, pergunta 3) | A ODbL conta como "reciprocidade obrigatória"? | Sem resposta da organização; ausência de resposta não é autorização |

## 4. Resultados dos testes

| Conjunto | Resultado | Observação |
|---|---|---|
| Backend, SQLite: exportação, identidade, proveniência, fontes, testes regulatórios, roteador, endurecimento HTTP, regras de limite, config, projeção da Lina, arquitetura | **337 passed, 52 skipped** | Os 52 pulados são variantes PostgreSQL desses mesmos arquivos, executadas na linha seguinte. **Não contam como aprovados em SQLite** |
| Backend, PostgreSQL 17 descartável (`scripts/test-postgres.sh`): pacote, `lookups`, ETL, CLI, roteador | **146 passed, 1 skipped** | O pulado (`test_regulatory_etl.py:496`) é intencional: o plano de consulta só é verificado no SQLite. Nenhum container restante |
| `ruff` (backend inteiro, trust-core e três scripts) | Sem erros | |
| `mypy` (configuração do projeto, 281 arquivos) | Sem erros **depois da correção** | Antes: 1 erro no commit `2839b42` |
| Frontend: `typecheck` | Sem erros | |
| Frontend: `vitest` (todos os arquivos) | **196 passed** (18 arquivos) | |
| Frontend: `build` | Ok | |
| Varredura de segredos | Nenhum achado | |
| Sondas locais | Coerência `ETag`/`package_sha256`, determinismo entre processos, `HEAD`/`POST` 405, ausência de vazamentos, isolamento das leituras | SQLite e PostgreSQL |

**Não executado:**
- a suíte completa do backend nem a suíte completa em PostgreSQL;
- `scripts/smoke-image.sh`, ou seja, o build da imagem Docker com a conferência de `generator.code_sha256` dentro dela (`code_files` = 10 em `/app`);
- testes contra Render ou Vercel;
- CI no GitHub: o último CI da branch é do commit `c39d872` (sucesso); não houve execução para `2839b42` nem para as mudanças locais.

## 5. Riscos técnicos e operacionais

| Gravidade | Risco | Mitigação ou proposta |
|---|---|---|
| Alta (corrigido) | `mypy` falhava no commit `2839b42`, o que quebraria o CI da PR | Anotação de tipo no teste; `mypy` limpo |
| Média | Suíte completa e build da imagem não executados com todas as mudanças pendentes | Rodar o CI da PR e `scripts/smoke-image.sh` antes do merge |
| Média | Commit `unknown` em produção: `render.yaml` não define `VERITY_GIT_COMMIT`, e a presença de `RENDER_GIT_COMMIT` no serviço não foi confirmada | Definir `VERITY_GIT_COMMIT` no deploy ou confirmar `RENDER_GIT_COMMIT`; o manifesto continua identificando a árvore por `code_sha256` |
| Baixa | Impressão digital não cobre `clock.py`, `cli.py`, `egress.py` nem as versões de dependências | Proposta: incluir esses três arquivos em `GENERATOR_SOURCES` e registrar no `generator` a versão do Python e um hash do `uv.lock` |
| Baixa | Bytes do ZIP dependem da versão do zlib, e a ordem dos registros da ordenação do PostgreSQL | Proposta: ordenar os registros em Python por (`dataset`, `source_record_key`) e, se for preciso hash igual entre ambientes diferentes, gravar o ZIP sem compressão (`ZIP_STORED`) |
| Baixa | Leitura do `snapshot()` no SQLite fora de transação | Só ambiente local; mitigado pela checagem de contagens. Proposta: transação explícita no SQLite |
| Baixa | Cache e limite por processo com várias instâncias | Documentado; a demonstração tem uma instância |
| Operacional | `regulatory-etl.yml` publica por padrão quando agendado; hoje está `disabled_manually` | Manter desativado até as decisões jurídicas; qualquer `publish` exige o pacote já publicado |

## 6. Produção e configuração (verificação só documental)

- **`render.yaml`:** define `DATABASE_URL`, `APP_ENV`, `LOG_LEVEL`, `CLIENT_IP_HEADER` e `TRUSTED_PROXY_HOPS`. Não define nem liga `REGULATORY_CORROBORATION_ENABLED`, `IDENTIFICATION_EVIDENCE_ENABLED`, `VERITY_GIT_COMMIT` ou `RATE_LIMIT_ODBL_EXPORT_PER_MINUTE`; os padrões são `false`, `false`, vazio e `20`.
- **Commit no manifesto:** `VERITY_GIT_COMMIT` (não definido) ou `RENDER_GIT_COMMIT` (presença não confirmada). O Dockerfile não recebe o commit como `ARG`. Sem nenhum dos dois, o manifesto registra `unknown` e `unavailable`, e `code_sha256` ainda identifica a árvore.
- **`REGULATORY_CORROBORATION_ENABLED`:** `false` por padrão. Desligado, o pacote continua público (lê `trust_reg_*`), mas as correspondências no roteador não aparecem.
- **ETL:** `regulatory-etl.yml` está `disabled_manually`, com 0 execuções (API pública do GitHub, conferida na auditoria anterior). O modo `publish` grava no `DATABASE_URL` do segredo. Não houve execução nesta auditoria.
- **O que a publicação do pacote exige:**
  - merge da branch e deploy;
  - a migration `0006` aplicada (já exigida hoje);
  - a imagem com `src` e `migrations` (o `.dockerignore` já inclui os dois);
  - nenhuma variável nova obrigatória.

## 7. Bloqueios para publicação

1. **Jurídicos:** J-1 a J-6, J-8 e a confirmação de J-7.
2. **Fontes:** confirmação dos termos dos portais e dos avisos dos arquivos de origem (4.2(c)).
3. **Entrega técnica:**
   - CI da PR verde, com a suíte completa;
   - `scripts/smoke-image.sh` ok;
   - merge e deploy;
   - conferência em produção das rotas, dos cabeçalhos e de `generator.code_files` = 10.
4. **Operação:** definir a origem do commit em produção, ou aceitar `unknown` de forma explícita.

Nenhum destes é um defeito do código do módulo. O único defeito encontrado (o `mypy`) foi corrigido.

## 8. Critérios objetivos de prontidão

| Critério | Situação |
|---|---|
| Testes direcionados verdes em SQLite e PostgreSQL | Cumprido |
| `ruff`, `mypy`, `typecheck`, `vitest`, `build` e varredura de segredos sem erro | Cumprido (depois da correção do `mypy`) |
| CI da PR verde (suíte completa) | Pendente |
| Imagem construída com `code_files` = 10 e `code_sha256` ≠ `unknown` | Pendente |
| Pacote acessível sem autenticação em produção, com `ETag` = `package_sha256` | Pendente |
| Commit do manifesto em produção definido ou `unknown` aceito explicitamente | Pendente |
| J-1 a J-8 respondidos por escrito | Pendente |
| 4.2(c) e termos dos portais confirmados | Pendente |

## 9. Recomendação final

**PR tecnicamente revisável; publicação bloqueada.**

O módulo está completo e testado para revisão de código, depois da correção do `mypy`. As melhorias de baixa gravidade da seção 5 podem entrar nesta PR ou numa seguinte; nenhuma impede a revisão. A publicação depende das decisões jurídicas, da confirmação das fontes, do CI completo e da conferência em produção.
