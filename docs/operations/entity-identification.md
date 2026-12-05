# Roteador Unificado de Entidades e identificação por evidências
Decisões: ADR-0028 a ADR-0033 e D-ID-1.

**Situação:**
- Implementado e testado localmente com respostas gravadas.
- Evidências externas **desligadas por padrão**; nada foi ativado no Render.

## Rota
`POST /api/v1/verifications/entities` com `{"kind": <tipo>, "value": "...", "chain_id": <opcional>}`.

Tipos aceitos: `LINK`, `DOMAIN`, `EMAIL`, `PHONE`, `REFERENCE_CODE`, `MESSAGE`, `WALLET_OR_TRANSACTION`, `QR_CODE` (o texto já decodificado do QR; a imagem não é enviada), `SEAL` e `SESSION_CODE`.

Por entidade, a resposta traz:
- `registry`: o único veredito, do registro assinado;
- dados locais (domínio registrável, Pix, selo);
- sinais locais;
- `identification`, só com as evidências ligadas.

O campo `identification_notice` vem sempre e diz que identificação técnica não equivale a canal oficial nem a segurança.

## Rota principal do frontend
Com `IDENTIFICATION_EVIDENCE_ENABLED=true`, as rotas já usadas pela tela de verificação também trazem o bloco aditivo `identification`, sem mudar o veredito:
- `POST /api/v1/verifications`: para site, domínio, e-mail e carteira (`WALLET`, com `chain_id` opcional entre as redes habilitadas);
- `POST /api/v1/verifications/message`: por item extraído do texto (site, domínio, e-mail e carteira). O texto nunca sai da VERITY.

**Carteiras em mensagens:** o pedido aceita `chain_id` opcional. Com ele, cada carteira extraída do texto passa pelo mesmo adaptador EVM da rota principal, só na rede escolhida. Sem ele, nenhuma rede é consultada: o item da carteira vem com `evidence_limitation: "WALLET_NETWORK_NOT_SELECTED"` e sem bloco `identification`. Não existe consulta implícita a várias redes. A tela de mensagem tem o seletor "Rede das carteiras citadas na mensagem", com "Não consultar carteiras" como padrão.

Telefone e código de referência continuam só com o registro assinado: não existe fonte oficial externa compatível com a D-D7.

O bloco traz:
- `findings`: categorias independentes, que podem coexistir:
  - `REGISTERED`: correspondência no registro assinado;
  - `IDENTIFIED`: titular PJ informado pelo RDAP, ou leitura EVM com resultado;
  - `CORROBORATED`: CNPJ do titular na base CVM/BCB carregada;
  - `RISK_SIGNALS`: sinais técnicos de risco do `CorrelationRuleSet` v1, ou endereço parecido e alfabetos misturados do registro;
  - `INCONCLUSIVE`: evidência insuficiente ou fonte indisponível.
- `domain`: domínio registrável e subdomínio;
- `evm`: o endereço analisado;
- titular, sinais, completude e cada fonte, com horário, duração, resultado e idade do cache;
- o aviso de que identificação técnica não equivale a canal oficial.

Nenhum peso nem pontuação: as categorias saem só das regras implementadas e testadas. Sem o recurso ligado, as respostas ficam idênticas às anteriores.

**Lina:** a projeção para a Lina (ADR-0027) leva do bloco `identification` só códigos: `findings`, `domain_identification`, `institution`, sinais (código e regra), `completeness`, o booleano `subdomain`, cada fonte como par `source`/`outcome` e o titular pessoa jurídica (razão social e CNPJ). Domínio, host, endereço de carteira, nomes de fonte, detalhes de sinal, telefone, código e texto original ficam de fora. Valor que não tem formato de código rejeita o contexto inteiro. As decisões continuam determinísticas (ADR-0008).

**DNSSEC:** o campo `dnssec_resolver_ad` é a indicação AD do resolvedor DNS sobre HTTPS, que valida a cadeia do lado dele. A resposta traz junto `dnssec_scope: "RESOLVER_INDICATION_ONLY"`. A VERITY não valida localmente DNSKEY, DS e RRSIG e não declara um domínio "validado". O nome anterior, `dnssec_validated`, foi trocado porque sugeria validação local. O RDAP informa separadamente se a delegação é assinada (`dnssec_signed`).

**Base CVM/BCB (ODbL):** desligada por padrão no roteador (`REGULATORY_CORROBORATION_ENABLED=false`) até a decisão B-3. Desligada, a fonte `OFFICIAL_BASE` aparece como `DISABLED`. Ligada, cada correspondência traz `provenance` com órgão, conjunto, URL, licença e frase de atribuição. Matriz e pendências: `docs/compliance/odbl-cvm-bcb-matrix.md`.

## Feed de ameaça (URLhaus ou equivalente)
A VERITY só lê o arquivo de `THREAT_FEED_PATH`. Nenhum download acontece durante um pedido. Arquivo ausente, maior que 32 MiB ou mais velho que `THREAT_FEED_MAX_AGE_HOURS` (padrão 48 h, pela data de modificação) deixa a fonte `UNAVAILABLE`, nunca "não listado".

A atualização é feita pela operação com `scripts/update-threat-feed.py`, fora do fluxo HTTP:

```bash
# baixar (a chave, se o provedor exigir, vem só da variável de ambiente)
THREAT_FEED_AUTH_KEY=... python3 scripts/update-threat-feed.py --url <URL do feed em texto> --dest <THREAT_FEED_PATH>
# instalar um arquivo já baixado, sem rede
python3 scripts/update-threat-feed.py --from-file feed.txt --dest <THREAT_FEED_PATH>
# conferir tamanho, formato, hash do manifesto e idade
python3 scripts/update-threat-feed.py --check --dest <THREAT_FEED_PATH> --max-age-hours 48
```

O script:
- aceita só HTTPS, com timeout de 30 s e teto de 32 MiB;
- valida UTF-8, uma URL, domínio ou IP por linha (`#` comenta), no mínimo 95% de linhas válidas e um número mínimo de entradas (`--min-entries`), e o SHA-256 esperado se informado (`--expect-sha256`);
- grava em arquivo temporário no mesmo diretório e troca com `os.replace`; arquivo reprovado nunca substitui o anterior;
- escreve `<dest>.manifest.json` com origem (sem parâmetros da URL), hash, tamanho, contagem e horário;
- envia a chave no cabeçalho `Auth-Key` só quando `THREAT_FEED_AUTH_KEY` existe. A chave não é aceita por argumento e não aparece em log, manifesto ou erro.

O script não foi executado contra o serviço real nesta entrega; os testes usam obtenção falsa (`apps/backend/tests/unit/test_update_threat_feed.py`). Antes de usar o URLhaus, conferir os termos de uso atuais do serviço e se o download exige chave.

## Sufixos públicos (PSL)
O domínio registrável sai de uma tabela própria e reduzida (`apps/backend/src/verity/trust/domain/registrable.py`, versão `suffixes-2026-12-04`): cerca de 80 sufixos de segundo nível do `.br`, 14 de outros ccTLDs (`co.uk`, `com.ar`, `com.mx`, `com.pt`, `com.au`, `co.jp`, `com.cn` e afins) e a regra "dois últimos rótulos" para o resto. Sufixos privados (por exemplo, plataformas de hospedagem) e muitos ccTLDs de segundo nível não estão nela, e o domínio registrável pode sair largo demais nesses casos.

Proposta, ainda não incorporada (decisão D-06):
- fonte: a Public Suffix List oficial (https://publicsuffix.org/list/public_suffix_list.dat), licença MPL-2.0 declarada no cabeçalho do arquivo;
- cópia estática versionada no repositório, com a linha `VERSION` e o `COMMIT` do cabeçalho registrados (o arquivo conferido em 2026-12-05 era `2026-12-04_14-00-15_UTC`, commit `ac5bc7fb4ad642a1911190bed1d4d059e7db1ed0`);
- atualização por script do operador com revisão de diff, nunca download em execução. A publicsuffix.org desaconselha cópia estática sem processo de atualização;
- `tldextract` continua fora: baixa a lista em execução e é proibido pelo teste de arquitetura.

Decisão pendente: aceitar MPL-2.0 para um arquivo de dados incorporado (ligada à pergunta B-2 sobre MPL) e quem mantém a atualização.

## O que sai da VERITY
| Entidade | Fonte externa | O que sai |
|---|---|---|
| Domínio registrável (de link, domínio, e-mail ou cobrança Pix dinâmica) | RDAP (bootstrap IANA), DNS sobre HTTPS (`cloudflare-dns.com`) | só o domínio registrável |
| Endereço e hash EVM | RPC das redes habilitadas, Sourcify (se ligado) | endereço ou hash público |
| Telefone, código de referência, código de sessão, selo, Pix, texto da mensagem, parte local do e-mail | nenhuma | nada |

Dados de titular pessoa física do RDAP são descartados no adaptador.

## Configuração
| Variável | Padrão | Efeito |
|---|---|---|
| `IDENTIFICATION_EVIDENCE_ENABLED` | `false` | Liga RDAP, DNS sobre HTTPS, feed local e evidências EVM. Valor inválido desliga. |
| `THREAT_FEED_PATH` | vazio | Arquivo do feed comunitário já baixado (ADR-0033), por exemplo o `text_online` do URLhaus |
| `THREAT_FEED_MAX_AGE_HOURS` | `48` | Idade máxima do arquivo do feed, de 1 a 720 h; acima disso a fonte fica indisponível |
| `REGULATORY_CORROBORATION_ENABLED` | `false` | Usa a base local CVM/BCB (ODbL) como corroboração. Só ligar depois da decisão B-3. Valor inválido desliga |
| `IDENTIFICATION_DEADLINE_SECONDS` | `7.5` | Prazo interno da coleta, de 1 a 9 s; a resposta cabe nos 10 s do cliente web |
| `IDENTIFICATION_SOURCE_TIMEOUT_SECONDS` | `2.5` | Timeout por fonte, de 0,5 a 3 s |

O RPC e o Sourcify usam a configuração que já existe (`EVM_RPC_*`, `SOURCIFY_ENABLED`). Não há chave nem serviço pago. `THREAT_FEED_AUTH_KEY` é lida só pelo script de atualização, nunca pela API, e não deve ser configurada no serviço web.

## Antes de ativar em produção
1. Conferir os termos de uso do RDAP do Registro.br, dos servidores de gTLD e do resolvedor DNS.
2. Medir os sinais com corpus rotulado real. Hoje só existe o corpus sintético (seção abaixo).
3. A tela de verificação já mostra o bloco "Identificação técnica" quando o recurso está ligado.

## Limites
- Prazo global de 7,5 s; 2,5 s por fonte.
- Até 5 domínios ou endereços consultados por pedido.
- Cache em memória (RDAP 6 h, DNS 10 min), em uma instância.
- O limite por cliente é o balde `verification`.

## Avaliação V-08 (corpus sintético)
Corpus: `apps/backend/tests/evaluation/identification_corpus.json` (39 casos, marcas e domínios fictícios, evidências montadas em memória, nenhuma consulta real). O avaliador roda a normalização, os sinais Unicode do verificador, `correlate_domain` e `findings`. Classe positiva: `RISK_SIGNALS`.

```bash
cd apps/backend
PYTHONPATH=src:../../packages/trust-core/src uv run --frozen python -m tests.evaluation.identification
```

Resultado em 2026-12-05. **Métricas sintéticas, contra rótulos da equipe; não são evidência de produção.**

| Classe | Casos | VP | FP | FN | VN | Precisão | Revocação |
|---|---|---|---|---|---|---|---|
| Domínios legítimos recentes | 5 | 0 | 3 | 0 | 2 | n/a (sem positivos) | n/a |
| Typosquatting | 10 | 9 | 0 | 1 | 0 | 1,00 | 0,90 |
| Homógrafos | 5 | 4 | 0 | 1 | 0 | 1,00 | 0,80 |
| Armadilhas de falso positivo | 8 | 0 | 2 | 0 | 6 | n/a (sem positivos) | n/a |
| Sinais de feed | 5 | 2 | 0 | 1 | 2 | 1,00 | 0,67 |
| Fontes indisponíveis | 6 | 1 | 0 | 0 | 5 | 1,00 | 1,00 |
| Total | 39 | 16 | 5 | 3 | 15 | 0,76 | 0,84 |

Erros, todos documentados no corpus:
- FP L-01, L-02, L-03: domínio legítimo com menos de 30 dias recebe `RECENTLY_REGISTERED` (C-07).
- FP F-05: domínio secundário legítimo da marca fora da lista de domínios oficiais.
- FP F-06: empresa legítima com nome a um caractere de uma marca listada.
- FN T-07: marca usada como subdomínio de outro domínio (C-06 olha só o domínio registrável).
- FN H-05: variação com acento latino (`ó`) não é script misto nem tem o mesmo skeleton.
- FN S-03: feed vencido fica indisponível, e o sinal se perde até a atualização.

Fonte indisponível sempre gera `INCONCLUSIVE` e nunca gera sinal de risco por ausência; o teste `tests/evaluation/test_identification_corpus.py` falha se isso mudar ou se aparecer erro sem lacuna documentada. Sinais de risco nunca mudam o veredito do registro.
