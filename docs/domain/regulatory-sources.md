# Fontes regulatórias (CVM e Banco Central)

Conferido em 2026-12-02 e 2026-12-03 pela API CKAN dos portais de dados abertos e por download real. Decisão: ADR-0022. Operação: `docs/operations/regulatory-etl.md`.

## Conjuntos ingeridos

### CVM: Participantes Intermediários (`cvm-intermed`)
- Pacote: `intermed-cad`. Arquivo: `https://dados.cvm.gov.br/dados/INTERMED/CAD/DADOS/cad_intermed.zip`, membro `cad_intermed.csv`.
- Dicionário: `https://dados.cvm.gov.br/dados/INTERMED/CAD/META/meta_cad_intermed.zip`.
- Licença: ODbL (`odc-odbl`), `http://www.opendefinition.org/licenses/odc-odbl`. Periodicidade declarada: diária. Última modificação observada: 2026-12-02.
- Formato: CSV `;`, ISO-8859-1, CRLF, sem BOM. UTF-8 com acentos, BOM ou bytes 0x80 a 0x9F resultam em `UNEXPECTED_ENCODING`.
- Amostra real: 2354 linhas, 1761 CNPJs; chave CNPJ + `TP_PARTIC` + `CD_CVM` única; 1 CNPJ inválido (rejeitado).
- Situações vistas: `CANCELADA`, `EM FUNCIONAMENTO NORMAL`, `LIQUIDAÇÃO EXTRAJUDICIAL`.
- Campos ingeridos: `CNPJ`, `DENOM_SOCIAL` (nome), `DENOM_COMERC` (nome comercial), `TP_PARTIC` (tipo), `CD_CVM` (compõe a chave do registro), `SIT` (situação, valor original), `DT_REG` (início) e `DT_CANCEL` (fim), quando existirem.
- Ignorados: contatos, endereços, site, auditor, responsável. Os arquivos contêm outras colunas além das listadas; só as listadas são lidas.
- **Nunca lido:** `cad_intermed_resp.csv` (dados pessoais), que fica no mesmo ZIP.

### CVM: Companhias Abertas (`cvm-cia-aberta`)
- Pacote: `cia_aberta-cad`. Arquivo: `https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv`. Dicionário: `.../CIA_ABERTA/CAD/META/meta_cad_cia_aberta.txt`.
- Licença: ODbL (`odc-odbl`). Periodicidade: diária.
- Formato: CSV `;`, ISO-8859-1.
- Amostra real: 2682 linhas; chave CNPJ_CIA + `CD_CVM` + `TP_MERC` única.
- Situações vistas: `CANCELADA`, `ATIVO`, `SUSPENSO(A) - DECISÃO ADM.`. `SIT_EMISSOR` (situação secundária), `CATEG_REG` (categoria) e `TP_MERC` (compõe a chave) são preservados sem tradução.
- Ignorados: contatos, endereços, auditor, responsáveis.

### BCB: Processos de autorização em aberto (`bcb-processos-autorizacao`)
- Pacote: `processos-de-autorizacao`. Base OData: `https://olinda.bcb.gov.br/olinda/servico/Processos_Autorizacao/versao/v1/odata/`.
- Licença: ODbL (`odc-odbl`). Pacote modificado em 2025-01-21.
- Funções usadas: `ProcessosAutorizacaoFuncionamentoEmAberto(dataBase=@dataBase)` (com `AAAA-MM`; o mês corrente devolve HTTP 500 até haver dados, então o cliente tenta o mês anterior) e `SituacaoProcessosAutorizacao(numeroPE=@numeroPE)`. O `$metadata` exige `Accept: application/xml`.
- Campos ingeridos: `NumeroPE` (chave do registro), `NomeInteressado`, `CNPJInteressado` (**só a raiz de 8 dígitos**), `SegmentoPretendido` (categoria), `Situacao` (situação) e `DataProtocolo` (início, quando existir).
- Ignorados: `CPFInteressado` (mascarado), `SubunidadeResponsavel` e `DataBase`. `DataProtocolo` quase sempre vem vazia.
- Amostra real: 288 linhas; 224 com raiz de CNPJ; 64 sem (61 sem identificador e 3 pessoas físicas, descartadas e apenas contadas).

## Limites que o consumidor precisa conhecer
- BCB: o dado é raiz de CNPJ, não CNPJ completo. Gera evidência **parcial** (mesma raiz), nunca correspondência exata.
- BCB: são processos de autorização **em aberto**. Não são entidades autorizadas. O tipo gravado é `PROCESSO_AUTORIZACAO_EM_ABERTO` e a interface não pode descrever isso como autorização. A fonte adequada para "entidades autorizadas" seria o BCBase (pendente, Q-ETL-4).
- CVM: a mesma empresa pode ter vários registros (tipo de participante, mercado, código CVM). Nos dados atuais nenhuma raiz tem mais de um CNPJ completo, então não há exemplo real de matriz e filial; o caso é coberto por teste sintético.
- A situação é preservada como veio. Não se deriva "ativo/inativo".
- Ausência de uma empresa nas bases não significa fraude: varejo, tecnologia e holdings não são supervisionadas.
- A base envelhece: o status informa a idade, e acima de `REGULATORY_STALE_AFTER_DAYS` (3) aparece como atrasada.

## Conjuntos fora do escopo
| Conjunto | Motivo |
|---|---|
| CVM Fundos (`cad_fi.csv`, `registro_fundo_classe.zip`) | Layouts diferentes entre os arquivos e licença não confirmada |
| CVM Agentes Autônomos | Pessoas físicas (LGPD) |
| `cad_intermed_resp.csv` | Dados pessoais de responsáveis |
| BCBase (`EntidadesSupervisionadas`) | Licença e escopo não confirmados; candidata para Q-ETL-4 |
| Lista STR/Pix | Licença não confirmada |

## ODbL: obrigações (não é parecer jurídico)
- Atribuição: citar CVM e Banco Central como fontes e a licença ODbL; registrado em `THIRD_PARTY_NOTICES.md`.
- Base derivada: a tabela `trust_reg_entities` é uma base derivada. Se for distribuída ou disponibilizada publicamente como base, ela precisa seguir a mesma licença (share-alike) e indicar as alterações.
- Uso apenas para consulta interna e respostas de API sobre um CNPJ é diferente de publicar a base. Antes de qualquer publicação ou exportação da base, é preciso revisão jurídica.
- A licença não cobre dados pessoais de forma automática; por isso eles não são ingeridos.

## Normalização
- CNPJ: só dígitos e letras (formato alfanumérico), 14 posições, dígitos verificadores conferidos (`ord - 48`, pesos 5..2 e 6..2). Raiz = 8 primeiros.
- Textos: espaços aparados, conteúdo preservado.
- Datas: ISO 8601; formatos inesperados rejeitam o registro.
