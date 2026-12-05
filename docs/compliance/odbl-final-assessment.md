# Avaliação final de conformidade ODbL: base derivada CVM/BCB

- Data: 2026-12-05.
- Branch: `feat/dynamic-verification`, commit `2839b42`, com alterações locais só em documentação.
- Decisão avaliada: D-ODBL-1. A VERITY adota a ODbL 1.0 para a base derivada dos dados CVM/BCB, separada da base principal, sem mudar a licença MIT do código nem a dos demais componentes.
- Natureza: levantamento técnico e documental. **Não é parecer jurídico** e não declara conformidade integral.
- Método: leitura do código e da documentação; execução dos testes existentes; uma sonda local em SQLite temporário fora do repositório, com fixtures sintéticas; consultas só de leitura às fontes oficiais (API CKAN dos portais, texto da ODbL 1.0 em opendatacommons.org, API pública do GitHub). Nenhum dado foi publicado.
- **Atualização de 2026-12-05 (fechamento técnico da exportação):** as pendências técnicas 1 a 6 da seção 7 foram implementadas e testadas na branch, sem commit (seção 12). As tabelas abaixo já mostram a situação nova; o "antes" está na seção 12.

Classificação usada: **ATENDIDO**, **PARCIALMENTE ATENDIDO**, **NÃO ATENDIDO**, **NÃO CONFIRMADO**, **DEPENDE DE VALIDAÇÃO JURÍDICA**.

## 1. Resumo executivo

- **Código, na branch:**
  - base derivada separada (`trust_reg_entities`);
  - pacote público com a base inteira, manifesto, método de geração e aviso de licença;
  - atribuição em `/regulatory/lookups` e nas correspondências do roteador;
  - exclusão de dados pessoais, com teste.
- **Nada disso está em produção.** A branch não foi mesclada nem publicada. A instância publicada respondeu 503 na consulta desta auditoria, então o estado dela não foi confirmado. A base de produção nunca foi carregada pelo workflow: o `regulatory-etl.yml` está `disabled_manually` e tem 0 execuções na API do GitHub.
- **As três lacunas técnicas da primeira auditoria foram fechadas na branch** (seção 12):
  1. o roteador, a tela e `/regulatory/lookups` apontam para a base derivada da VERITY, à parte da fonte original;
  2. o pacote tem balde de limite próprio (20/min por cliente) e cache por versão; as verificações não consomem esse limite (4.7 continua pendente de validação jurídica);
  3. o manifesto registra a versão do projeto e a revisão do código (`unknown` quando o ambiente não informa).
- **Fontes:** a licença ODbL vem só do metadado CKAN dos três conjuntos. Termos gerais dos portais, avisos dentro dos arquivos de origem e regras próprias de atribuição de CVM e BCB estão **NÃO CONFIRMADOS**.
- **Não ativar publicamente** antes de:
  - fechar as lacunas técnicas;
  - publicar a branch;
  - responder às perguntas da seção 8.

## 2. Estado real da implementação

| Elemento | Onde | Comportamento verificado |
|---|---|---|
| Base derivada | `trust_reg_entities` (migration `0006`), escrita só por `SqlRegulatoryStore` | Nenhum outro módulo escreve nas tabelas `trust_reg_*` (busca no código) |
| ETL | `cvm.py`, `bcb.py`, `IngestRegulatoryDataset` | Seleção de colunas, validação, rejeições contadas, publicação incremental com `absent_since`; checagem de encolhimento (falha com mais de 30% de redução, `SUSPICIOUS_SHRINK`) |
| Auditoria do ETL | `SqlRegulatoryStore._audit` | Grava na auditoria compartilhada só o id curto da execução, o conjunto e as contagens; nenhum registro da fonte |
| Pacote | `odbl_export.py`; `GET /api/v1/regulatory/derived-database` e `.../package.zip` | Sonda: 200, `application/zip`, `Cache-Control: no-store`, sem autenticação; 4 registros, SHA-256 do manifesto igual ao de `records.jsonl`; contagens por conjunto iguais às publicadas; sentinelas de dados pessoais ausentes; rotas presentes no OpenAPI |
| Determinismo | `DerivedPackage.zip_bytes` | O pacote depende só da versão lógica da base e do gerador. Sem horário do pedido; horários internos do ZIP fixos (1980-01-01); JSON com chaves ordenadas. Dois downloads consecutivos, inclusive com o relógio avançado e numa nova instância, dão o mesmo SHA-256 (sonda e teste) |
| Limite de taxa | `main.py`, balde `odbl_export`, padrão 20/min por cliente (`RATE_LIMIT_ODBL_EXPORT_PER_MINUTE`) | Balde separado do `verification`. Teste: com as verificações esgotadas, o pacote responde 200; com o balde do pacote esgotado (21º pedido), as consultas respondem 200. O pacote é servido de cache por versão |
| Atribuição em `/regulatory/lookups` | `api.py` | `provenance` com licença ODbL-1.0 em cada correspondência; o aviso cita `/api/v1/regulatory/derived-database` (sonda e teste) |
| Atribuição no roteador e na tela | `identification_out.py`, `IdentificationPanel.tsx` | `provenance` (fonte original) e `derived_database` (base derivada da VERITY, ODbL 1.0, manifesto e pacote). Na tela: "Fonte original" e "Base derivada da VERITY", com links "Manifesto da base derivada" e "Baixar pacote ODbL (ZIP)"; links só para caminhos da própria API. Só aparece com `REGULATORY_CORROBORATION_ENABLED=true` (desligado) |
| Ativação | `REGULATORY_CORROBORATION_ENABLED=false`; `regulatory-etl.yml` `disabled_manually`, 0 execuções | `/regulatory/lookups` e as rotas do pacote ficam sempre ativas, mas leem uma base que, segundo `license-audit.md`, nunca recebeu dados em produção |
| Produção | `https://verity-vxp8.onrender.com` | 503 nas duas consultas desta auditoria: **NÃO CONFIRMADO** |

## 3. Fontes

As licenças vêm de `package_show` da API CKAN, consultado em 2026-12-05 em leitura. Os três conjuntos têm licença declarada individualmente. Isso não estende a ODbL a outros conjuntos da CVM ou do BCB.

| Item | CVM: Participantes Intermediários | CVM: Cias Abertas | BCB: Processos de autorização |
|---|---|---|---|
| Nome oficial | "Participantes Intermediários: Informação Cadastral" (`intermed-cad`) | "Cias Abertas: Informação Cadastral" (`cia_aberta-cad`) | "Processos de autorização" (`processos-de-autorizacao`) |
| Órgão | CVM, SMI (autor), Suporte a Sistemas CVM (mantenedor) | CVM, SEP (autor), Suporte a Sistemas CVM | BCB, Departamento de Organização do Sistema Financeiro (Deorf) |
| URL do conjunto | https://dados.cvm.gov.br/dataset/intermed-cad | https://dados.cvm.gov.br/dataset/cia_aberta-cad | https://dadosabertos.bcb.gov.br/dataset/processos-de-autorizacao |
| Recurso lido pelo ETL | `.../INTERMED/CAD/DADOS/cad_intermed.zip` | `.../CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv` | OData `olinda.bcb.gov.br/.../Processos_Autorizacao/versao/v1/odata/` |
| Licença no metadado | `odc-odbl`, "Licença Aberta para Bases de Dados (ODbL) do Open Data Commons", `isopen: true` | `odc-odbl`, mesmo título | `odc-odbl`, "Open Data Commons Open Database License (ODbL)" |
| Data e versão consultadas | `metadata_modified` 2026-12-05T11:00:39; recurso de dados 2026-12-05T08:00:39; atualização diária; sem campo `version` | `metadata_modified` 2026-12-05T11:00:37; recurso 2026-12-05T08:00:37; diária; sem `version` | `metadata_modified` 2025-01-21T20:21:20; periodicidade mensal; sem `version` |
| Atribuição | ODbL 4.3 (aviso em Produced Work público) e 4.2 (licença e avisos ao transmitir a base). Regra própria do portal: **NÃO CONFIRMADO** | igual | igual |
| Redistribuição | Permitida pela ODbL, sob suas condições | igual | igual |
| Transformação e compartilhamento | Base derivada usada publicamente: ODbL ou licença compatível (4.4) e oferta da base ou do método (4.6) | igual | igual |
| Uso comercial | A ODbL não restringe. Termos adicionais do portal: **NÃO CONFIRMADO** | igual | igual |
| Dados pessoais na fonte | Sim, no arquivo de responsáveis `cad_intermed_resp.csv` (nunca lido) e em contatos e endereços (não lidos) | Sim, em contatos e responsáveis (não lidos) | Sim, nos interessados pessoa física (CPF mascarado); essas linhas são descartadas no download |
| Avisos dentro dos arquivos de origem | **NÃO CONFIRMADO**: os arquivos não foram baixados nesta auditoria | **NÃO CONFIRMADO** | **NÃO CONFIRMADO** |

Para confirmar o que está marcado como NÃO CONFIRMADO:
- página de termos de uso ou política de dados abertos de cada portal (a página inicial dos portais é carregada por script e não pôde ser lida);
- cabeçalho ou dicionário de dados dos arquivos de origem (`meta_cad_intermed.zip`, `meta_cad_cia_aberta.txt`, documentação OData), à procura de avisos de copyright ou de direito sobre a base.

Conjuntos fora do escopo, sem licença confirmada e não ingeridos: Fundos (CVM), Agentes autônomos (CVM, pessoas físicas), BCBase `EntidadesSupervisionadas`, STR/Pix.

## 4. Matriz de conformidade ODbL 1.0

Texto de referência: https://opendatacommons.org/licenses/odbl/1-0/ (lido em 2026-12-05).

### 4.2 Notices (ao transmitir publicamente a base derivada)
| Requisito | Situação | Evidência |
|---|---|---|
| (a) Transmitir só sob a ODbL ou licença compatível | ATENDIDO (na branch) | Manifesto `license.id = ODbL-1.0`; `NOTICE.txt` |
| (b) Licença ou URI junto da base e na documentação | ATENDIDO (na branch) | URI no manifesto e no `NOTICE.txt`, que ficam no mesmo ZIP de `records.jsonl` (4.2(d) aceita o aviso ao lado); `THIRD_PARTY_NOTICES.md` e a matriz |
| (c) Preservar avisos de copyright e direito sobre a base | NÃO CONFIRMADO | Não se sabe se os arquivos de origem trazem avisos; o ETL não copia cabeçalhos |
| Licença acessível ao usuário | PARCIALMENTE ATENDIDO | Acessível por API; não há link na tela; não está em produção |

### 4.3 Produced Work
| Requisito | Situação | Evidência |
|---|---|---|
| Aviso quando o resultado é usado publicamente | ATENDIDO (na branch) | `/regulatory/lookups`, roteador e tela trazem a fonte original (`provenance`) e a base derivada (`derived_database`, com licença e endereço do pacote) |
| Usuário identifica a fonte e acessa a licença | ATENDIDO onde há resultado | Links para o conjunto CKAN e para o texto da ODbL (`IdentificationPanel`, testes de frontend) |
| Aviso também em respostas de API | ATENDIDO (na branch) | `lookups` (campo `derived_database` da resposta) e `official_matches` do roteador e da rota principal (campo `derived_database` de cada correspondência) |
| Qual base o aviso nomeia | DEPENDE DE VALIDAÇÃO JURÍDICA | Agora o aviso nomeia as duas: a base original (com link) e a base derivada da VERITY (com link). Falta confirmar se isso basta para 4.3 |

### 4.4 Share Alike
| Requisito | Situação | Evidência |
|---|---|---|
| Base derivada identificada | ATENDIDO (na branch) | Manifesto: nome, tabela e campos; documentação |
| Licença ODbL explícita | ATENDIDO (na branch) | `license.scope` restringe a ODbL à base derivada |
| Compartilhamento preserva a licença | ATENDIDO (na branch) | O pacote sai sempre com ODbL; não há outra via de distribuição da base |
| Conteúdo incompatível (4.4(d)) | ATENDIDO, com uma ressalva | Só os três conjuntos ODbL; campos acrescentados pela VERITY (`institution_type`, `content_hash`, `absent_since`) entram sob a mesma licença. Ressalva: os avisos das fontes ainda não foram confirmados (4.2(c)) |
| Uso público aciona 4.4 (4.4(c)) | ATENDIDO pela decisão | 4.4(c): a base derivada é usada publicamente se um Produced Work dela é usado publicamente. `/regulatory/lookups` é público; D-ODBL-1 aplica 4.4 |

### 4.5 Limits of Share Alike
| Requisito | Situação | Evidência |
|---|---|---|
| Base principal separada | ATENDIDO | Tabelas `trust_reg_*` próprias, sem chave estrangeira cruzada, um único escritor; a exportação lê só `trust_reg_entities` |
| Base coletiva não licenciada como ODbL | ATENDIDO | `license.scope`, `THIRD_PARTY_NOTICES.md` e a matriz restringem a ODbL à base derivada |
| Produced Work coerente com 4.5(b) | DEPENDE DE VALIDAÇÃO JURÍDICA | Tecnicamente consistente: respostas individuais não geram base nova. A dúvida é de volume (seção 6, ponto 1) |
| Uso interno (4.5(c)) | Não se aplica | O uso é público |

### 4.6 Access to Derivative Databases
| Requisito | Situação | Evidência |
|---|---|---|
| Base inteira ou alterações e método | ATENDIDO (na branch) | Base inteira em `records.jsonl` e método em `method` e `transformations` |
| Formato legível por máquina | ATENDIDO | JSON Lines UTF-8 e manifesto JSON |
| Gratuito pela internet | NÃO ATENDIDO em produção; ATENDIDO na branch | Rotas sem autenticação e sem cobrança, mas não publicadas. Na tela, os links relativos chegam à API pelo rewrite `/api/*` do Vercel |
| Oferta a quem recebe o Produced Work | ATENDIDO (na branch) | `lookups`, roteador e tela apontam para o manifesto e o pacote |
| Dados e metadados suficientes para reproduzir | PARCIALMENTE ATENDIDO | O manifesto tem versões das fontes (hash do arquivo, datas), o gerador (`project_version` e `commit`), os caminhos do código e referências aos dicionários oficiais. Sem `VERITY_GIT_COMMIT` ou `RENDER_GIT_COMMIT`, o commit sai `unknown`; em produção isso está NÃO CONFIRMADO. Os dicionários são só referenciados, não copiados |
| Registros que saíram da fonte | DEPENDE DE VALIDAÇÃO JURÍDICA | Vão no pacote com `absent_since` (política inalterada). Origem: versões anteriores publicadas pelo próprio órgão. Teste novo: o registro ausente está no pacote, com proveniência, `content_hash` consistente, contagens (`records_in_package` 4, `current_records_in_package` 3) e pacote estável entre exportações |
| Pacote atualizado e igual à versão usada | ATENDIDO (na branch) | Gerado a cada pedido, da mesma base que as consultas leem, numa só sessão |

### 4.7 Technological measures
| Requisito | Situação | Evidência |
|---|---|---|
| Limite de taxa | DEPENDE DE VALIDAÇÃO JURÍDICA | Balde próprio `odbl_export` de 20/min por cliente, separado das verificações (testado), com cache por versão. Continua sendo um limite de acesso; a compatibilidade com 4.7(a) não foi validada |
| Autenticação, cobrança ou outras barreiras | ATENDIDO | Nenhuma; sem cifragem nem DRM |
| Pelo menos tão acessível quanto a aplicação | ATENDIDO na branch | Mesmas condições das rotas que usam a base |
| Restrição técnica incompatível | NÃO CONFIRMADO em produção | 503 da instância publicada; limites da plataforma de hospedagem não avaliados |

## 5. Separação e integridade dos dados

| Verificação | Situação | Evidência |
|---|---|---|
| `trust_reg_*` só com a base regulatória | ATENDIDO | Um único escritor; migration `0006`; auditoria só com contagens |
| Dados próprios da VERITY fora do pacote | ATENDIDO | `snapshot()` lê só `trust_reg_datasets` (metadados) e `trust_reg_entities` |
| Dados pessoais excluídos | ATENDIDO | `test_no_personal_data_or_contact_is_stored_anywhere`, `test_the_package_never_contains_personal_data_discarded_by_the_etl`, testes de fonte (`test_the_responsible_persons_file_is_never_read`, `test_bcb_drops_natural_persons_at_the_boundary_and_counts_them`) |
| Sem mistura de licenças | ATENDIDO | O tipo `Dataset` é fechado em três conjuntos ODbL; não há outra fonte no ETL |
| Exportação determinística | ATENDIDO para os registros; o ZIP depende do horário | Ver seção 2 |
| Manifesto, versão, proveniência e hash batem com os registros | ATENDIDO (na branch) | `test_package_is_complete_consistent_and_attributed` (hash, contagem, `content_hash` recalculado por registro, atribuição); sonda |

Os nomes de pessoa jurídica (`legal_name`, `trade_name`) vêm de cadastros públicos de entidades reguladas. Não foi avaliado se algum registro corresponde a empresário individual cujo nome é de pessoa física (pergunta 6).

## 6. Os cinco pontos pendentes da matriz anterior

**Ponto 1: 4.4(c) e 4.5(b) numa API pública.**
- Comportamento: `/regulatory/lookups` devolve até 50 correspondências por CNPJ, com campos completos; o roteador devolve só nome, tipo e conjunto.
- Evidência: código e testes de `api.py`.
- Leitura do texto: 4.4(c) diz que a base derivada é usada publicamente quando um Produced Work dela é usado publicamente, e D-ODBL-1 já aplica 4.4. A dúvida restante é se consultas em volume equivalem a extração de parte substancial (4.4(b)).
- O que dá para fazer tecnicamente: o limite por cliente e o teto de 50 já existem; dá para documentar.
- Depende de decisão jurídica: se as respostas são Produced Work ou extração substancial.

**Ponto 2: momento do uso público.**
- Comportamento: `/regulatory/lookups` está ativo na `master` e na demonstração, mas a base de produção nunca foi carregada (workflow desativado, 0 execuções).
- Evidência: API pública do GitHub e `license-audit.md`. A instância publicada não pôde ser consultada (503).
- Risco: se alguém carregar a base pela CLI, o uso público começa antes de o pacote estar publicado.
- O que dá para fazer tecnicamente: publicar a branch com o pacote antes de qualquer `publish`, e conferir `/regulatory/status` em produção.
- Depende de decisão jurídica: se a rota ativa com a base vazia já conta como uso público.

**Ponto 3: registros com `absent_since`.**
- Comportamento: ficam no pacote, marcados.
- Evidência: código de `snapshot()`; o ETL testa a marcação; não há teste do pacote com registros ausentes.
- O que dá para fazer tecnicamente: o teste do pacote com registros ausentes, e documentar a origem desses registros.
- Depende de decisão jurídica: se o histórico deve ficar no pacote ou pode sair.

**Ponto 4: limite de taxa e 4.7.**
- Comportamento: balde compartilhado de 30/min.
- Evidência: sonda, com 429 a partir do 31º pedido, inclusive no pacote.
- O que dá para fazer tecnicamente: balde próprio para as rotas do pacote, ou cache do ZIP por versão publicada.
- Depende de decisão jurídica: se um limite razoável por cliente conta como medida que restringe direitos.

**Ponto 5: edital, B-2 pergunta 3.**
- Comportamento: não há.
- Evidência: o esclarecimento de 03/12/2026 não tratou de licenças de dados (`license-audit.md`, seção 0). O item 9.4 do edital inclui "bases de dados" entre os componentes de terceiros.
- O que dá para fazer tecnicamente: nada.
- Depende da organização: se licença de dados com share-alike conta como "reciprocidade obrigatória" nos itens 9.5 e 13.5.

## 7. Pendências técnicas

| # | Pendência | Situação |
|---|---|---|
| 1 | Revisão do código no manifesto | ATENDIDO na branch (`generator`); valor em produção NÃO CONFIRMADO |
| 2 | Link para a base derivada no roteador, na tela e em `lookups` | ATENDIDO na branch |
| 3 | Balde próprio e cache por versão para o pacote | ATENDIDO na branch (4.7 continua dependendo de validação jurídica) |
| 4 | Teste do pacote com `absent_since` | ATENDIDO |
| 5 | Pacote igual entre pedidos da mesma versão | ATENDIDO |
| 6 | Dicionários de dados | PARCIALMENTE ATENDIDO: referência oficial no manifesto; cópia não incluída por falta de termos confirmados |
| 7 | Publicar a branch e conferir em produção | NÃO ATENDIDO (fora do escopo desta etapa) |
| 8 | Termos dos portais e avisos nos arquivos de origem | NÃO CONFIRMADO |
| 9 | Testes PostgreSQL das rotas do pacote | ATENDIDO: executados em PostgreSQL 17 descartável (seção 13) |

## 8. Perguntas para validação jurídica

1. Consultas públicas por CNPJ a partir da base derivada são Produced Work (4.3 e 4.5(b)), ou podem configurar extração de parte substancial (4.4(b)) quando feitas em volume?
2. Expor `/regulatory/lookups` com a base vazia já configura uso público para fins de 4.4 e 4.6?
3. O aviso de 4.3 deve nomear e ligar a base original (CVM/BCB), a base derivada da VERITY, ou as duas?
4. A oferta de 4.6 deve incluir os registros que saíram da fonte (`absent_since`), ou basta a versão corrente?
5. Um limite de taxa por cliente, igual ao da aplicação, é compatível com 4.7(a)?
6. Algum registro dos cadastros pode ser de empresário individual com nome de pessoa física e, nesse caso, há restrição de LGPD para republicar o pacote?
7. Os termos gerais dos portais da CVM e do BCB acrescentam alguma condição de atribuição ou de uso ao que diz a ODbL?

Para a organização do HackLab (B-2, pergunta 3): a ODbL, licença de dados com compartilhamento pela mesma licença, aplicada a uma base derivada de dados públicos e separada do código, conta como "reciprocidade obrigatória" nos itens 9.5 e 13.5?

## 9. Proposta de texto sobre a disponibilização pública da base derivada

Para a tela de identificação, a documentação pública e o `NOTICE.txt` (proposta; não aplicada):

> **Base derivada sob ODbL.** As informações cadastrais de instituições exibidas pela VERITY vêm de uma base derivada dos conjuntos abertos da CVM (Participantes Intermediários e Companhias Abertas) e do Banco Central (Processos de autorização), publicados sob a Open Database License (ODbL) 1.0. A VERITY disponibiliza essa base derivada, gratuitamente e em formato legível por máquina, sob a mesma licença, em `/api/v1/regulatory/derived-database`, com a descrição das transformações e do método de geração. A ODbL vale só para essa base; o código da VERITY e as demais informações da plataforma seguem suas próprias licenças. A base não contém dados pessoais.

## 10. Testes

**Executados nesta auditoria** (`tests/integration/test_regulatory_derived_database.py`, `test_regulatory_api.py`, `test_regulatory_etl.py`, `test_regulatory_cli.py`, `tests/unit/trust/test_regulatory_sources.py`, `test_official_provenance.py`, `tests/architecture/test_regulatory_workflow.py`): **95 passed, 45 skipped**. Os 45 são variantes PostgreSQL, puladas sem `VERITY_TEST_POSTGRES_URL`.

**Sonda local**, fora do repositório, em SQLite temporário com fixtures sintéticas. Ela confirmou:
- status, tipo, cache e ausência de autenticação;
- hash e contagens;
- ausência dos sentinelas de dados pessoais;
- determinismo com o mesmo relógio;
- 429 a partir do 31º pedido no balde compartilhado;
- presença das rotas no OpenAPI;
- `provenance` em `lookups`.

O `git status` ficou igual antes e depois.

**Testes necessários:** itens 2, 3, 4 e 5 da seção 7, e os testes PostgreSQL das rotas do pacote (item 9).

## 11. Conclusão

- **A implementação está tecnicamente pronta?** Na branch, sim para o que é técnico: separação, pacote completo e determinístico, gerador registrado, atribuição às duas bases, limite próprio, testes de `absent_since`. Falta publicar e conferir em produção (pendências 7 a 9 da seção 7).
- **Obrigações ainda não comprovadas:**
  - 4.2(c): avisos das fontes;
  - 4.6 em produção: disponibilidade pública e revisão do código no manifesto;
  - 4.7: compatibilidade jurídica de qualquer limite de acesso, inclusive o novo balde próprio.
- **O que impede a ativação pública:**
  - a branch não está publicada;
  - as lacunas técnicas da seção 7;
  - as perguntas jurídicas 1 a 5 e 7;
  - a resposta da organização sobre B-2;
  - a confirmação do estado da produção.
- **Decisões antes da submissão:**
  - manter `REGULATORY_CORROBORATION_ENABLED=false` e o workflow desativado na entrega, ou ativar depois das validações;
  - aceitar ou não o limite compartilhado no pacote;
  - manter ou não o histórico `absent_since` no pacote;
  - qual base o aviso de 4.3 nomeia.

## 12. Fechamento técnico da exportação (2026-12-05)

Mudanças na branch, sem commit. Política de retenção de `absent_since`, licença MIT e ativação das fontes **não mudaram**.

| Item | Antes | Depois |
|---|---|---|
| Versão do código | Manifesto sem versão do gerador | `generator`: `project` `verity-backend`, `project_version` (constante `verity.__version__`, igual ao `pyproject.toml` por teste), `commit` de `VERITY_GIT_COMMIT` ou `RENDER_GIT_COMMIT`, ou `unknown` com `commit_source` `unavailable`. Valor que não é hash Git vira `unknown`. A seção 13 acrescenta `code_sha256`, `code_files` e `tree_state` |
| Versão lógica | `generated_at` = horário do pedido | `version.id` = SHA-256 canônico dos metadados dos conjuntos, do hash dos registros, do gerador e da versão do formato; `version.generated_at` = última publicação de um conjunto (nula sem publicação) |
| Determinismo | ZIP diferente a cada pedido | Horários internos fixos (1980-01-01), sistema de origem fixo, permissões fixas, JSON com chaves ordenadas e indentação fixa, fontes em ordem alfabética, registros em ordem de conjunto e chave. `ETag` e `package_sha256` com o SHA-256 do ZIP |
| Cache | Pacote remontado a cada pedido | `ExportDerivedDatabase` lê só os metadados dos conjuntos a cada pedido e reaproveita o pacote enquanto eles não mudam; toda mudança de registro passa por uma publicação, que muda esses metadados |
| Limite de taxa | Balde `verification` (30/min), compartilhado | Balde `odbl_export` (20/min por cliente, `RATE_LIMIT_ODBL_EXPORT_PER_MINUTE`, de 1 a 10 000), separado. Mesmo limitador por janela deslizante e por processo das outras rotas |
| Atribuição | Fonte original; `lookups` citava o manifesto no texto | `derived_database` (nome, licença, manifesto, pacote, aviso) em `lookups`, no roteador e na rota principal; na tela, "Fonte original" e "Base derivada da VERITY" com links distintos |
| Dicionários | Não referenciados | `sources[].documentation` com título, URL oficial e data do recurso no catálogo CKAN: `meta_cad_intermed.zip` (2022-09-15), `meta_cad_cia_aberta.txt` (2022-09-15), documentação OData do BCB (2025-01-21). Licença própria desses documentos: NÃO CONFIRMADO. Por isso não são copiados no pacote |
| Formato | `verity-odbl-package-1` | `verity-odbl-package-2` |

### Evidência de determinismo
Sonda local (SQLite temporário em `/tmp`, fixtures sintéticas): três downloads da mesma base.

| Pedido | SHA-256 do ZIP |
|---|---|
| 1 | `082a921abb10f59f9d3f4ef8e61027b46212da5eb16c3e9e419b8c6b3a77fd50` |
| 2, com o relógio 2 h à frente | `082a921abb10f59f9d3f4ef8e61027b46212da5eb16c3e9e419b8c6b3a77fd50` |
| 3, numa nova instância da aplicação (sem cache) | `082a921abb10f59f9d3f4ef8e61027b46212da5eb16c3e9e419b8c6b3a77fd50` |

O valor vale só para essa base sintética e para o gerador com `commit` `unknown`; muda com outra base ou outra revisão.

### Política de limite de taxa implementada
- **Rotas:** `GET /api/v1/regulatory/derived-database` e `GET /api/v1/regulatory/derived-database/package.zip`.
- **Balde:** `odbl_export`, 20 pedidos por minuto por cliente. A identificação do cliente segue `TRUSTED_PROXY_HOPS` e `CLIENT_IP_HEADER`, como nas demais rotas.
- **Escopo do contador:** local ao processo (instância única), como os outros baldes.
- **Excesso:** 429 com `Retry-After`.
- **Proteção:** o limite continua existindo, porque o pacote pode ter vários megabytes. O cache por versão reduz o custo de cada download.
- **Pendência:** a compatibilidade de qualquer limite de acesso com a cláusula 4.7(a) continua **DEPENDE DE VALIDAÇÃO JURÍDICA**. Esta etapa não a resolve.

### Testes desta etapa
- Backend:
  - `tests/unit/trust/test_odbl_export.py` (novo: manifesto, versão, determinismo, metadados do ZIP, cache, `generator_info`, versão do projeto);
  - `tests/unit/trust/test_official_provenance.py`;
  - `tests/integration/test_regulatory_derived_database.py` (novos: pacotes consecutivos iguais, nova instância, `absent_since`, baldes separados, `derived_database` em `lookups`);
  - `test_regulatory_api.py`, `test_entity_router_api.py`, `test_rate_limit_rules.py`, `test_http_hardening.py`, `test_config.py`, a projeção da Lina e a arquitetura.
- Frontend: `identification.test.tsx` (fonte original e base derivada com links distintos; endereço fora da API não vira link) e `api.test.ts`; `typecheck` e `build`.
- PostgreSQL: executado depois, na revisão final (seção 13).

## 13. Revisão final: identidade do gerador, cache e PostgreSQL (2026-12-05)

Mudanças na branch, sem commit.

### Identidade do gerador
**Problema encontrado.** Com `commit` `unknown`, o `generator` tinha só projeto, versão e commit. Duas árvores de código diferentes, sem commit informado, geravam o mesmo `version.id`. Com commit informado, nada indicava se a árvore em execução tinha alterações locais.

**Construção atual** (`main.generator_info` e `trust/infrastructure/regulatory/generator_identity.py`):

| Campo | Origem | Sem informação |
|---|---|---|
| `project`, `project_version` | constante `verity.__version__`, igual ao `pyproject.toml` por teste | não se aplica |
| `commit`, `commit_source` | `VERITY_GIT_COMMIT`, depois `RENDER_GIT_COMMIT`; aceito só se for hash Git hexadecimal de 7 a 40 caracteres | `unknown` / `unavailable` |
| `code_sha256` | SHA-256 de (caminho relativo, SHA-256 do conteúdo) de cada arquivo de `GENERATOR_SOURCES`, em ordem alfabética, com CRLF normalizado para LF, lido da árvore que está rodando | `unknown` se faltar algum arquivo |
| `code_files` | quantos arquivos foram lidos (10) | menor que 10 quando falta arquivo |
| `tree_state` | sempre `not_verified`: em execução a aplicação não confere a árvore contra o commit | não se aplica |

Os 10 arquivos de `GENERATOR_SOURCES`:
- a migration `0006`;
- `odbl_export.py`, `regulatory.py` e `regulatory_model.py` (aplicação);
- `cnpj.py` e `regulatory.py` (domínio);
- `orm.py`;
- `bcb.py`, `cvm.py` e `store.py`.

A mesma lista aparece em `method.code` do manifesto. O cálculo não usa horário, máquina, usuário nem caminho absoluto. `version.id` inclui o `generator` inteiro, então árvores diferentes geram versões diferentes mesmo sem commit (teste `test_two_different_trees_without_commit_get_different_versions`).

**Árvore modificada em relação ao commit.** `scripts/odbl-generator-identity.py`, rodado num clone Git, calcula o mesmo valor para a árvore de trabalho e para um commit (`git show`):
- `CLEAN` quando são iguais;
- `MODIFIED` com a lista de arquivos quando diferem;
- com `--manifest`, compara o `code_sha256` de um pacote com a árvore.

Nesta branch, contra `2839b42`, o script respondeu `MODIFIED` (`odbl_export.py`, `regulatory_model.py`, `domain/regulatory.py`, `store.py`). Está correto, porque as mudanças não estão commitadas. Ele só lê.

**Limitação.** `code_sha256` cobre só os 10 arquivos que definem a geração. Uma mudança em outro arquivo do backend não muda o valor. Biblioteca de terceiros (por exemplo, SQLAlchemy) também fica de fora; o `uv.lock` fixa as versões.

### Invalidação do cache
- **Chave:** metadados publicados de cada conjunto, inclusive a execução publicada (`run_id`). O `run_id` só invalida o cache; não entra no manifesto nem em `version.id`. Assim, uma mesma base republicada refaz o cache e continua com os mesmos bytes.
- **Inclusão, alteração e remoção pelo ETL:** passam por uma publicação, que troca `run_id`, `published_at` e, quando é o caso, `file_sha256` e `record_count`. Testes:
  - na unidade, para alteração, inclusão, remoção (`absent_since`), metadados, republicação idêntica e troca de gerador;
  - na integração, alteração e inclusão de registros pelo ETL real, com três SHA-256 diferentes, em SQLite e PostgreSQL.
- **Alteração feita por fora do ETL** não troca a chave. Para limitar o efeito, o pacote em cache vale no máximo 300 s (`CACHE_MAX_AGE_S`); depois disso é remontado (teste `test_changes_outside_the_etl_are_picked_up_after_the_cache_age`).
- **Pedidos simultâneos:** a montagem é serializada. Oito pedidos simultâneos geram uma única leitura e o mesmo pacote (teste `test_concurrent_requests_get_one_consistent_package`).
- **Leitura consistente:**
  - no PostgreSQL, `snapshot()` usa `REPEATABLE READ`, então metadados e registros vêm do mesmo instante;
  - no SQLite, a transação de leitura já vê um único instante;
  - antes de montar, `check_consistency` confere que cada conjunto publicado tem exatamente `record_count` registros correntes e que não há registros de conjunto não publicado;
  - se a leitura viu publicações diferentes, tenta de novo até 3 vezes e, depois disso, recusa com 503, sem detalhe (teste `test_an_inconsistent_read_is_retried_and_then_refused`).
- **Determinismo do ZIP:** preservado. Os testes de bytes iguais e de nova instância continuam passando.

### PostgreSQL
- **Disponível:** Docker 29.7.2, com a imagem `postgres:17-alpine` já local, sem download.
- **Execução:** `scripts/test-postgres.sh` sobe um container descartável em `127.0.0.1`, com dados em memória, e o remove ao fim (confirmado: nenhum container restante). Produção não foi tocada.
- **Testes:** `tests/integration/test_regulatory_derived_database.py`, `test_regulatory_api.py`, `test_regulatory_etl.py` e `test_regulatory_cli.py`.
- **Resultado:** **105 passed, 1 skipped**. O pulado é intencional: o plano de consulta é verificado só no SQLite.
- **Não executado em PostgreSQL:** os testes de unidade (sem banco) e o resto da suíte, fora do escopo desta revisão.

### Resultados desta revisão
- **SQLite e unidade:** 238 passed e 49 skipped (variantes PostgreSQL). Cobriram:
  - `test_odbl_export.py`;
  - `test_odbl_generator_identity.py` (novo, com repositório Git temporário);
  - `test_official_provenance.py`;
  - os testes de integração regulatórios e do pacote;
  - `test_entity_router_api.py`, `test_config.py` e a arquitetura.
- **PostgreSQL:** 105 passed, 1 skipped.
- **Lint e tipos:** `ruff` e `mypy` sem erros nos módulos alterados e no script.

### Limitações remanescentes
- **Commit:** em produção, depende de `VERITY_GIT_COMMIT` ou `RENDER_GIT_COMMIT` estar presente: NÃO CONFIRMADO.
- **Conferência da árvore:** em execução, `tree_state` é sempre `not_verified`. A conferência contra o commit só é feita fora da aplicação, pelo script.
- **Cache:** é por processo. Com várias instâncias, cada uma monta o seu pacote, com os mesmos bytes para a mesma versão.
- **Pendências jurídicas:** 4.7, 4.3, `absent_since`, 4.4(b) e 4.5(b) continuam dependendo de validação jurídica. Esta revisão não declara conformidade ODbL.

## 14. Correção (auditoria de prontidão, 2026-12-05)

A seção 13 diz que, "no SQLite, a transação de leitura já vê um único instante". **Isso está errado.** Uma sonda mostrou que as duas consultas de `snapshot()` rodam fora de transação no SQLite (driver `sqlite3`, `in_transaction False`). No PostgreSQL a sonda confirmou `REPEATABLE READ`.

No SQLite, a consistência depende só de `check_consistency`, que confere as contagens por conjunto e tenta de novo; uma alteração que não muda contagens não é detectada nessa leitura. O SQLite é usado só localmente.

Detalhes e demais achados: `docs/compliance/odbl-readiness-assessment.md`.

