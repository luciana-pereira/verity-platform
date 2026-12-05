# Matriz de licenciamento: dados abertos CVM e BCB

Situação em 2026-12-05. Fonte das licenças: metadado `license_id` da API CKAN `package_show` de cada portal, consultado em 2026-12-05. Este documento registra fatos técnicos, a decisão do projeto e as pendências. Não é parecer jurídico.

## Decisão D-ODBL-1 (aprovada pelo responsável pelo projeto em 2026-12-05)

A VERITY adota a ODbL 1.0 para a base derivada dos conjuntos CVM/BCB usados na identificação institucional, mantida separada da base principal da plataforma. A licença do código da VERITY não muda.

Nesta entrega a fonte continua **desligada** no roteador (`REGULATORY_CORROBORATION_ENABLED=false`) e o ETL não rodou em modo `publish` em produção.

## Matriz

| Conjunto (id interno) | Órgão | URL oficial | Licença declarada | Forma de utilização atual | Obrigação aplicável (ODbL 1.0) | Pendência |
|---|---|---|---|---|---|---|
| Participantes Intermediários: Informação Cadastral (`cvm-intermed`) | Comissão de Valores Mobiliários (CVM) | https://dados.cvm.gov.br/dataset/intermed-cad | `odc-odbl`, "Licença Aberta para Bases de Dados (ODbL) do Open Data Commons" (metadado atualizado em 2026-12-05) | ETL lê só `cad_intermed.csv` dentro de `cad_intermed.zip` e grava em `trust_reg_entities`. Consulta por `/regulatory/lookups`; no roteador, só com `REGULATORY_CORROBORATION_ENABLED=true` | 4.3, 4.4, 4.5(a) e 4.6 (ver "Obrigações") | Validação jurídica dos pontos listados ao fim |
| Cias Abertas: Informação Cadastral (`cvm-cia-aberta`) | CVM | https://dados.cvm.gov.br/dataset/cia_aberta-cad | `odc-odbl` (metadado atualizado em 2026-12-05) | ETL lê `cad_cia_aberta.csv`; mesmo armazenamento e mesmos consumidores | Igual à linha anterior | Igual |
| Processos de autorização (`bcb-processos-autorizacao`) | Banco Central do Brasil (Deorf) | https://dadosabertos.bcb.gov.br/dataset/processos-de-autorizacao | `odc-odbl` (metadado atualizado em 2025-01-21) | ETL lê o serviço OData `olinda.bcb.gov.br`; só a raiz do CNPJ é guardada | Igual à primeira linha | Igual |
| Fundos de investimento | CVM | não ingerido | não confirmada | não usado | nenhuma enquanto não usado | confirmar licença antes de qualquer uso |
| Agentes autônomos | CVM | não ingerido | não confirmada | não usado; são pessoas físicas (LGPD) | nenhuma enquanto não usado | fora do escopo por LGPD |
| BCBase `EntidadesSupervisionadas` | BCB | não ingerido | não confirmada | não usado | nenhuma enquanto não usado | confirmar licença antes de qualquer uso |
| Participantes STR e Pix | BCB | não ingerido | não confirmada | não usado | nenhuma enquanto não usado | confirmar licença antes de qualquer uso |

## Como o ETL transforma os dados

Código: `apps/backend/src/verity/trust/infrastructure/regulatory/` (`cvm.py`, `bcb.py`, `store.py`, `cli.py`), caso de uso `IngestRegulatoryDataset` em `trust/application/regulatory.py`, tabelas da migration `0006_regulatory_registry`.

1. **Coleta.** Download HTTPS pelo cliente de saída com lista fixa de hosts. CVM: arquivo inteiro (ZIP com teto de 100 MiB descompactado, ou CSV). BCB: consultas OData do mês de referência. O SHA-256 do arquivo e a data de atualização da fonte ficam registrados por execução.
2. **Seleção de colunas.**
   - CVM Intermediários: `CNPJ`, `DENOM_SOCIAL`, `DENOM_COMERC`, `DT_REG`, `DT_CANCEL`, `SIT`. O arquivo de responsáveis (`cad_intermed_resp.csv`, dados pessoais) nunca é lido. Contatos, endereços e auditor são ignorados.
   - CVM Cias Abertas: `CNPJ_CIA`, `DENOM_SOCIAL`, `DENOM_COMERC`, `DT_REG`, `DT_CANCEL`, `SIT`, `SIT_EMISSOR`.
   - BCB: raiz `CNPJInteressado` (8 dígitos), nome, datas e `Situacao`. Linhas com CPF e linhas sem CNPJ são descartadas no download e só contadas.
3. **Normalização e validação.** CNPJ validado (dígitos verificadores; raiz no BCB). Nome vazio, CNPJ inválido e data inválida rejeitam a linha, que só entra na contagem de rejeições por motivo. Espaços limpos. Tipo fixo por conjunto (`PARTICIPANTE_INTERMEDIARIO`, `COMPANHIA_ABERTA`, `PROCESSO_AUTORIZACAO_EM_ABERTO`) e `content_hash` por registro.
4. **Carga e publicação.** Carga em `trust_reg_staging`. Passadas as checagens de sanidade contra a versão anterior, publicação em `trust_reg_entities`: novos inseridos, alterados atualizados, os que somem da fonte recebem `absent_since` (não são apagados). `trust_reg_runs` guarda cada execução; `trust_reg_datasets` aponta a versão publicada.
5. **Uso.** `lookup` busca por CNPJ completo (CVM) ou por raiz (BCB, correspondência parcial), só entre registros sem `absent_since`. Consumidores:
   - `POST /api/v1/regulatory/lookups`: consulta de um CNPJ, pública e sempre ativa;
   - o roteador e a rota principal, só com `REGULATORY_CORROBORATION_ENABLED=true`: o CNPJ do titular informado pelo RDAP, ou a chave Pix do tipo CNPJ, é procurado na base;
   - o pacote da base derivada (seção seguinte).
6. **Estado atual.** O ETL nunca rodou em modo `publish` contra o banco da demonstração. Segundo `docs/compliance/license-audit.md` (B-3), nada foi publicado no PostgreSQL de produção. Os testes usam fixtures sintéticas.

## Como obter a base derivada e as alterações (cláusula 4.6)

| Recurso | Conteúdo |
|---|---|
| `GET /api/v1/regulatory/derived-database` | Manifesto JSON: licença e escopo, proveniência e atribuição por conjunto, versão de cada conjunto (hash do arquivo de origem, atualização da fonte, data de referência, publicação, contagem), transformações, método de geração (código que reproduz a base), exclusões, contagem e SHA-256 do arquivo de registros |
| `GET /api/v1/regulatory/derived-database/package.zip` | Base derivada inteira, legível por máquina: `manifest.json`, `records.jsonl` (JSON Lines UTF-8, um registro por linha, inclusive os marcados com `absent_since`) e `NOTICE.txt` (licença e atribuição) |

- **Rotas públicas** de leitura, no mesmo limite por cliente das consultas (`verification`), com `Cache-Control: no-store`. Falha do banco devolve 503 sem detalhe interno.
- **Campos do pacote:** só as colunas publicadas da tabela `trust_reg_entities`. Ficam de fora:
  - as tabelas de carga e de execução;
  - as tabelas próprias da VERITY;
  - qualquer dado pessoal, que o ETL já descarta antes de gravar.
- **Integridade.** O manifesto traz a contagem e o SHA-256 de `records.jsonl`, e cada registro traz o próprio `content_hash`. O ZIP é determinístico: mesma base e mesmo horário geram os mesmos bytes.
- **Arquivo de alterações.** Não há arquivo de alterações separado. A 4.6 aceita, como alternativa, a base derivada inteira ou o método de geração, e o pacote entrega os dois: a base completa e o método (`method.code` e `transformations` no manifesto, com o código no repositório).
- **Consulta individual:** `POST /api/v1/regulatory/lookups` passa a trazer `provenance` (atribuição 4.3) em cada correspondência, e o aviso aponta para o manifesto.

Código: `apps/backend/src/verity/trust/application/odbl_export.py`, rotas em `trust/presentation/api.py`, leitura em `SqlRegulatoryStore.snapshot`. Testes: `apps/backend/tests/integration/test_regulatory_derived_database.py`.

## Base derivada, base coletiva e Produced Work

Nem todo resultado da API é base derivada. A separação adotada:

| Elemento | Classificação | Cláusulas | Tratamento |
|---|---|---|---|
| `trust_reg_entities` (e a carga temporária `trust_reg_staging`) | **Base derivada** (Derivative Database): extração, seleção de colunas, normalização e marcação de ausência a partir das bases licenciadas | 4.4 (mesma licença no uso público), 4.6 (oferecer a base ou o método) | Licenciada sob ODbL 1.0 (D-ODBL-1) e oferecida pelo pacote acima |
| Banco da VERITY com `trust_reg_*` ao lado das tabelas próprias (registro, auditoria, incidentes) | **Base coletiva** (Collective Database) | 4.5(a): o banco coletivo não precisa ser ODbL se o conteúdo ODbL fica separado; 4.4(d): não misturar conteúdo incompatível na base derivada | Tabelas separadas, sem chave estrangeira cruzada, sem cópia de dados VERITY para `trust_reg_*`. As tabelas próprias não entram no pacote nem na licença |
| Resposta sobre um CNPJ (`/regulatory/lookups`, `official_matches` do roteador) | **Produced Work**: resultado de consulta | 4.3 (aviso); 4.5(b) (gerar Produced Work não cria base derivada) | Atribuição e proveniência em cada correspondência. A resposta não é tratada como base derivada |
| Veredito do registro, findings, sinais e demais campos das rotas de verificação | Fora da ODbL: não vêm da base CVM/BCB | — | Sem obrigação ODbL |
| Código da VERITY (ETL, API, frontend) | Software, fora do objeto da ODbL | — | Licença do repositório inalterada |

## Obrigações e situação

Situação conferida na auditoria de 2026-12-05 (`docs/compliance/odbl-final-assessment.md`, com evidências e sonda). Tudo abaixo vale para a branch `feat/dynamic-verification`; **nada está publicado em produção**.

| Cláusula | Obrigação | Situação |
|---|---|---|
| 4.2(a) e (b) | Transmitir sob ODbL, com a licença ou o URI junto da base e na documentação | ATENDIDO na branch |
| 4.2(c) | Preservar avisos de copyright e direito sobre a base das fontes | NÃO CONFIRMADO: avisos dos arquivos de origem não verificados |
| 4.3 | Aviso em Produced Work público | ATENDIDO na branch: `lookups`, roteador e tela nomeiam a fonte original e a base derivada da VERITY, com links. Qual base o aviso deve nomear: DEPENDE DE VALIDAÇÃO JURÍDICA |
| 4.4 | Base derivada sob ODbL quando usada publicamente (4.4(c)) | ATENDIDO pela decisão D-ODBL-1 e pelo manifesto |
| 4.4(d) e 4.5(a) | Separar a base derivada; não licenciar a base coletiva | ATENDIDO |
| 4.5(b) | Produced Work não cria base derivada | DEPENDE DE VALIDAÇÃO JURÍDICA quanto a consultas em volume |
| 4.6 | Oferecer a base inteira ou o método, gratuitamente, a quem recebe o uso público | ATENDIDO na branch: base inteira, pacote determinístico, gerador e revisão do código no manifesto (`unknown` quando o ambiente não informa), dicionários referenciados, oferta em todas as respostas. NÃO ATENDIDO em produção (não publicado) |
| 4.7 | Sem medidas técnicas que restrinjam os direitos | Sem autenticação, cobrança ou cifragem. Balde próprio de 20/min por cliente, separado das verificações, com cache por versão. A compatibilidade de qualquer limite: DEPENDE DE VALIDAÇÃO JURÍDICA |

## Pendências

Técnicas (detalhe na avaliação final, seções 7 e 12):
- feitas na branch: revisão do código no manifesto; link para a base derivada; balde próprio e cache; testes de `absent_since` e de estabilidade; referência aos dicionários;
- feitas na revisão final: identidade determinística do código gerador (`code_sha256`), script de conferência árvore x commit, invalidação do cache por publicação com validade máxima de 300 s, leitura consistente e testes em PostgreSQL (105 passed, 1 skipped);
- abertas: publicação da branch e conferência em produção; confirmação dos termos dos portais e dos avisos das fontes.

De validação jurídica (perguntas completas na avaliação final, seção 8):
1. Consultas em volume: Produced Work (4.5(b)) ou extração de parte substancial (4.4(b))?
2. A rota ativa com a base vazia já configura uso público?
3. O aviso de 4.3 deve nomear a base original, a derivada ou as duas?
4. O histórico `absent_since` deve ficar no pacote?
5. O limite de taxa por cliente é compatível com 4.7(a)?
6. Risco de LGPD em registros de empresário individual.
7. Condições adicionais nos termos dos portais.
8. Edital (B-2, pergunta 3): licença de dados com share-alike conta como "reciprocidade obrigatória"?

Até essas validações, a fonte continua desligada no roteador, o workflow `regulatory-etl.yml` continua desativado (`disabled_manually`, 0 execuções na API do GitHub em 2026-12-05) e o ETL não roda em modo `publish` em produção.
