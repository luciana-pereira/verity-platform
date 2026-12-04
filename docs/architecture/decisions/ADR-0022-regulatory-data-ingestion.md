# ADR-0022: Base institucional local (CVM e Banco Central) e evidência cadastral
- Status: Accepted para os três conjuntos abaixo (implementado e testado localmente em 2026-12-03, ainda sem execução no GitHub Actions). Outras fontes continuam não aprovadas.
- Data: 2026-12-02 (proposta); 2026-12-03 (implementação)

## Contexto
O registro assinado cobre os canais da instituição que o publicou. Para dar contexto a uma entidade consultada, a VERITY mantém uma base local de entidades que constam em conjuntos abertos da CVM e do Banco Central, consultável por CNPJ sem chamar API externa a cada verificação. A base é **evidência complementar**: não substitui o registro assinado e nunca produz `RECOGNIZED` sozinha (ADR-0009, ADR-0020). Ausência na base não é indício de fraude.

## Fontes aprovadas (licença ODbL identificada em 2026-12-02 e 2026-12-03)
Detalhes (URLs, licença, campos, limites) em `docs/domain/regulatory-sources.md`.

| Dataset | Origem | Conteúdo |
|---|---|---|
| `cvm-intermed` | CVM, `cad_intermed.csv` dentro de `cad_intermed.zip` | Participantes intermediários |
| `cvm-cia-aberta` | CVM, `cad_cia_aberta.csv` | Companhias abertas |
| `bcb-processos-autorizacao` | BCB, OData Olinda "Processos de autorização" | Processos de autorização **em aberto** |

Não ingeridos: fundos de investimento (`cad_fi`, `registro_fundo_classe`; layouts diferentes e licença não confirmada), agentes autônomos da CVM (pessoas físicas), `cad_intermed_resp.csv` (dados pessoais de responsáveis), BCBase, STR/Pix. Sem licença identificada, o conjunto não é ingerido.

## Decisão
### 1. Contexto dono e agendamento
- O armazenamento pertence a Trust & Identity (Q-ETL-3 decidida). Nenhum outro contexto escreve nele.
- Agendador: GitHub Actions, diário às 02:00 UTC (23:00 em `America/Sao_Paulo`), mais `workflow_dispatch` (Q-ETL-2 decidida). O agendamento só roda a partir do branch padrão e pode atrasar. O processo web do Render não agenda nada.
- Segredo `DATABASE_URL` somente em GitHub Actions Secrets. O modo manual padrão é `dry-run` (SQLite temporário, sem credencial); `publish` usa o segredo.
- Concorrência: `concurrency` do workflow mais uma **trava por lease** em `trust_reg_datasets` (`lease_run_id`, `lease_expires_at`, 30 minutos), atualizada por `UPDATE` condicional. Funciona em SQLite e PostgreSQL. Uma segunda execução simultânea termina como `SKIPPED_LOCKED` sem alterar dados. Descartados: advisory locks (só PostgreSQL) e trava no processo web.

### 2. Pipeline (um dataset por vez, tudo ou nada)
download (HTTPS, allowlist `dados.cvm.gov.br` e `olinda.bcb.gov.br`, timeout, limite de tamanho) → validação do arquivo (ZIP íntegro, encoding, cabeçalho) → extração e normalização → staging da execução → validação por registro e por CNPJ → upsert transacional → auditoria.
- Idempotência: mesmo hash de arquivo resulta em `UNCHANGED`.
- Falha preserva a última versão publicada. Registros que somem viram `absent_since`; não são apagados.
- Limites: rejeição acima de 2% dos registros avaliados (`MAX_REJECTION_RATIO`) ou encolhimento acima de 30% (`MAX_SHRINK_RATIO`) bloqueia a publicação. Exclusões por política (`NATURAL_PERSON`, `NO_IDENTIFIER_IN_SOURCE`) não entram nos 2%.
- Reprocessamento manual: `--force`.
- Cliente de saída único (`verity.trust.infrastructure.regulatory.egress`), biblioteca padrão (`http.client`, `ssl`), sem dependência nova. É o único módulo autorizado a importar rede; os testes de arquitetura foram reescritos para essa regra (coerente com o ADR-0020, ainda Proposed).

### 3. Modelo de dados (migration `0006_regulatory_registry`)
- `trust_reg_datasets` (versão publicada, lease), `trust_reg_runs` (execuções), `trust_reg_entities`, `trust_reg_staging`.
- **Identidade do registro: (`dataset`, `source_record_key`)**. O CNPJ é atributo. A chave nasce do que a fonte oferece (CVM: CNPJ, tipo de participante/mercado e código CVM; BCB: número do processo).
- `cnpj_full` é **anulável**; `cnpj_root` guarda os 8 primeiros dígitos. Restrição: `cnpj_full IS NULL OR substr(cnpj_full,1,8)=cnpj_root`.
- Descoberta nos dados reais: o BCB publica só a **raiz** (8 dígitos) em `CNPJInteressado`, e o CPF vem mascarado. Registros do BCB geram, no máximo, evidência parcial por raiz.
- Índices: `cnpj_full`, `cnpj_root`, (`source`, `regulatory_status_raw`). O valor original da situação (`regulatory_status_raw`) é preservado; a situação não vira booleano.
- CNPJ: validação com dígitos verificadores, compatível com o formato alfanumérico.

### 4. Evidência cadastral
- CNPJ completo coincidente: correspondência cadastral positiva.
- CNPJ divergente: inconsistência registrada, sem bloqueio automático.
- Somente a raiz coincide: evidência parcial e inconclusiva (`completeness: PARTIAL`); a raiz sozinha não prova relação entre empresas.
- CNPJ ausente no RDAP: informação indisponível, não divergência.
- Ausente da CVM e do BCB: "não encontrada nas bases consultadas", sem sentido de fraude.
- Nenhum estado novo de confiança. Usa-se `completeness` e `threat_signals` (D-D1). A regra está em `trust/domain/cadastral_evidence.py` (`assess_cadastral`), validada em nível de domínio; não há adaptador RDAP, então a API não expõe esse cruzamento.
- Dados desatualizados (mais de `REGULATORY_STALE_AFTER_DAYS`, padrão 3) são rotulados e a última versão válida continua sendo usada.

### 5. API
- `POST /api/v1/regulatory/lookups` (`{"cnpj": "..."}`), compartilha o balde de rate limit de verificação.
- `GET /api/v1/regulatory/status` (idade e situação por dataset).
- Respostas não incluem dados pessoais.

### 6. Privacidade
Somente pessoas jurídicas. `cad_intermed_resp.csv` nunca é lido; colunas de contato, endereço, auditor e responsável da CVM são ignoradas; linhas de pessoa física do BCB são descartadas na borda (apenas contadas). Logs, resumo do workflow e auditoria não contêm CNPJ nem dados pessoais.

### 7. ODbL
Os conjuntos são ODbL. A base local é uma base derivada: exige atribuição e, se for **redistribuída** ou disponibilizada publicamente como base, as condições de compartilhamento pela mesma licença. O uso interno para consulta tem obrigações menores. A VERITY registra a atribuição em `THIRD_PARTY_NOTICES.md`. A análise de redistribuição precisa de revisão jurídica (não é parecer jurídico).

## Alternativas descartadas
- Consultar CVM/BCB a cada verificação: latência e disponibilidade de terceiros no caminho crítico.
- Raiz do CNPJ como identidade: mistura matriz e filial. Pelos dados reais, a raiz é o único dado do BCB, então ela existe como atributo e índice, não como chave.
- Agendar no processo web: sem execução persistente garantida.
- Advisory lock de banco: só PostgreSQL, quebraria os testes em SQLite.

## Consequências
- A base é dado derivado de terceiros, com idade conhecida e exibida.
- Nova superfície operacional: workflow, segredo, usuário de banco. Recomenda-se papel de banco restrito às tabelas `trust_reg_*`.
- A migration é aplicada pelo entrypoint do app (`alembic upgrade head`), não pelo workflow. Se as tabelas não existem, a CLI sai com código 2.
- Os testes usam fixtures sintéticas; nenhum teste acessa os servidores oficiais.

## Pendências
BCBase como fonte de "entidades autorizadas" (Q-ETL-4); fundos e agentes autônomos; uso de `SITE_WEB` e contatos (Q-ETL-5); papel de banco com privilégio mínimo; revisão jurídica ODbL.

## Emenda — 2026-12-04 (ADR-0028: Roteador Unificado de Entidades)
- O CNPJ do titular informado pelo RDAP, ou de uma chave Pix CNPJ, é conferido na base local CVM/BCB. O CNPJ nunca sai da VERITY.
- Base vazia ou com falha vira `CORROBORATION_UNAVAILABLE`, nunca "não consta".
