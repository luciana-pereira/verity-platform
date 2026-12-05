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

**Lina:** a projeção para a Lina (ADR-0027) leva do bloco `identification` só códigos: `findings`, `domain_identification`, `institution`, sinais (código e regra), `completeness`, o booleano `subdomain`, cada fonte como par `source`/`outcome` e só o tipo de titular (`holder.kind`). Razão social e CNPJ não entram, também na projeção da rota de entidades: a explicação usa o código `domain_identification`, e o nome de um empresário individual (MEI) é nome de pessoa física. Domínio, host, endereço de carteira, e-mail, telefone, código, texto original, nomes de fonte e detalhes de sinal ficam de fora; `tests/integration/test_entity_router_api.py` confere isso com uma mensagem que traz todos esses valores. Valor que não tem formato de código rejeita o contexto inteiro. As decisões continuam determinísticas (ADR-0008).

**DNSSEC:** o campo `dnssec_resolver_ad` é a indicação AD do resolvedor DNS sobre HTTPS, que valida a cadeia do lado dele. A resposta traz junto `dnssec_scope: "RESOLVER_INDICATION_ONLY"`. A VERITY não valida localmente DNSKEY, DS e RRSIG e não declara um domínio "validado". O nome anterior, `dnssec_validated`, foi trocado porque sugeria validação local. O RDAP informa separadamente se a delegação é assinada (`dnssec_signed`).

**Base CVM/BCB (ODbL):** desligada por padrão no roteador (`REGULATORY_CORROBORATION_ENABLED=false`). Desligada, a fonte `OFFICIAL_BASE` aparece como `DISABLED`. Ligada, cada correspondência traz `provenance` com órgão, conjunto, URL, licença e frase de atribuição. A base derivada é disponibilizada sob ODbL 1.0 em `GET /api/v1/regulatory/derived-database` (decisão D-ODBL-1). Matriz, obrigações e pendências jurídicas: `docs/compliance/odbl-cvm-bcb-matrix.md`.

## Feed de ameaça (URLhaus ou equivalente)
**Situação:** desativado. `THREAT_FEED_PATH` fica vazio e nenhum arquivo está instalado até a confirmação dos termos aplicáveis à VERITY (abaixo). Não existe coletor agendado: nem workflow, nem tarefa no serviço web.

**Leitura pela API.** A VERITY só lê o arquivo de `THREAT_FEED_PATH`. Nenhum download acontece durante um pedido. Arquivo ausente, maior que 32 MiB ou mais velho que `THREAT_FEED_MAX_AGE_HOURS` (padrão 48 h, pela data de modificação) deixa a fonte `UNAVAILABLE`, nunca "não listado".

**Atualização** pela operação, com `scripts/update-threat-feed.py`, fora do fluxo HTTP:

```bash
# baixar (a chave vem só da variável de ambiente do operador)
THREAT_FEED_AUTH_KEY=<chave> python3 scripts/update-threat-feed.py --url <URL HTTPS do feed em texto> --dest <THREAT_FEED_PATH>
# instalar um arquivo já baixado, sem rede
python3 scripts/update-threat-feed.py --from-file feed.txt --dest <THREAT_FEED_PATH>
# conferir tamanho, formato, hash do manifesto e idade
python3 scripts/update-threat-feed.py --check --dest <THREAT_FEED_PATH> --max-age-hours 48
```

**Autenticação.**
- A chave vai só no cabeçalho `Auth-Key` e só quando `THREAT_FEED_AUTH_KEY` existe no ambiente de quem roda o script.
- A chave não é aceita por argumento nem dentro da URL (`FEED_KEY_IN_URL`); exportações que exigem a chave no caminho da URL não são suportadas.
- A chave não aparece em log, manifesto ou erro.
- `Settings` não tem campo para ela, e nenhum arquivo de `apps/backend/src` lê `THREAT_FEED_AUTH_KEY` ou monta `Auth-Key` (teste `test_the_web_service_never_reads_the_feed_key`). Não configurar a variável no serviço web do Render.

**Limites e validação do script.**
- Só HTTPS, timeout de 30 s, teto de 32 MiB.
- UTF-8, uma URL, domínio ou IP por linha (`#` comenta), no mínimo 95% de linhas válidas, número mínimo de entradas (`--min-entries`) e SHA-256 esperado, se informado (`--expect-sha256`).
- Troca atômica (`os.replace`); arquivo reprovado nunca substitui o anterior.
- `<dest>.manifest.json` com origem (sem parâmetros da URL), hash, tamanho, contagem e horário.

**Validade.** O arquivo vale por `THREAT_FEED_MAX_AGE_HOURS` a partir da instalação. Vencido, a fonte fica indisponível e o caso vira abstenção na avaliação V-08 (o sinal se perde até a próxima atualização). A frequência de atualização precisa respeitar o uso justo do provedor.

O script não foi executado contra o serviço real; os testes usam obtenção falsa (`apps/backend/tests/unit/test_update_threat_feed.py`).

**Termos do URLhaus (abuse.ch/Spamhaus), conferidos em 2026-12-05, sem parecer jurídico:**
- a Community API da abuse.ch é gratuita sob princípios de uso justo; uso por empresas, redes ou pessoas com fins comerciais ou lucrativos pode exigir assinatura da API comercial da abuse.ch/Spamhaus (https://threatfox.abuse.ch/api/);
- os termos da abuse.ch (https://abuse.ch/terms-and-conditions/) vedam uso comercial do conteúdo sem licença (8.3), pedem reconhecimento da autoria (8.2) e não autorizam uso dos dados para desenvolver, treinar, ajustar ou validar sistemas de IA (6.6);
- relatos públicos indicam que, desde 2025, os downloads exigem `Auth-Key` pessoal. Não confirmei isso para cada exportação.

Nenhuma autorização comercial foi obtida e nenhuma é declarada aqui. Pendências antes de instalar qualquer arquivo:
1. decidir se o uso da VERITY (HackLab e depois) é não comercial ou exige a API comercial;
2. confirmar que mostrar o código `LISTED_IN_THREAT_FEED` à Lina não conflita com a cláusula 6.6;
3. definir a frequência de atualização compatível com o uso justo.

## Sufixos públicos (PSL)
**Decisão D-06 (Accepted):** o domínio registrável sai da Public Suffix List oficial, numa cópia estática versionada, sem download em execução.

| Item | Valor |
|---|---|
| Arquivo | `apps/backend/src/verity/trust/domain/data/public_suffix_list.dat`, sem alteração |
| Origem | https://publicsuffix.org/list/public_suffix_list.dat (a lista pede que a cópia venha só deste endereço) |
| Versão | `2026-12-04_14-00-15_UTC`, commit `ac5bc7fb4ad642a1911190bed1d4d059e7db1ed0` |
| SHA-256 | `e9de58df2a953240db833fd0a7d7c173ac75e5b3c09a69e93cd85ca0b76eeb2c` |
| Obtida em | 2026-12-05 |
| Licença | MPL-2.0, aviso no cabeçalho do próprio arquivo (conferido na fonte oficial); registro em `THIRD_PARTY_NOTICES.md` |

**Uso no código** (`apps/backend/src/verity/trust/domain/registrable.py`):
- algoritmo da publicsuffix.org: regra mais longa; exceção (`!`) vence; curinga (`*.`) casa um rótulo; sem regra, o último rótulo é o sufixo;
- seções ICANN e PRIVATE. Com sufixo PRIVATE (por exemplo `github.io`), `private_suffix` é verdadeiro e o RDAP não é consultado (`NOT_APPLICABLE`), porque o titular do registro de domínio é a plataforma, não o dono do endereço;
- regras IDN convertidas para A-label na carga;
- na carga, o SHA-256 do arquivo e as linhas `VERSION` e `COMMIT` são conferidos contra os valores fixados; arquivo diferente impede a importação;
- as categorias restritas do `.br` continuam iguais, agora também para sufixos abaixo delas (ex.: `sp.gov.br`).

**Compatibilidade com o extrator anterior:** os casos existentes (`www.google.com.br`, `fazenda.gov.br`, `itau.b.br`, `bbc.co.uk`, sufixo sozinho e `localhost`) dão o mesmo resultado. Mudam, para melhor, sufixos privados (`alice.github.io` deixa de virar `github.io`), curingas (`*.nom.br`, `*.ck`) e ccTLDs de segundo nível fora da tabela antiga.

**Atualização (procedimento do operador):**
1. `python3 scripts/update-public-suffix-list.py --download` (ou `--from-file`). O script valida UTF-8, aviso MPL-2.0, `VERSION`, `COMMIT`, seções, número mínimo de regras e regras essenciais, troca o arquivo de forma atômica e atualiza `PSL_VERSION`, `PSL_COMMIT` e `PSL_SHA256` em `registrable.py`.
2. Revisar o diff da lista.
3. Rodar `tests/unit/trust/test_public_suffix.py`, `tests/unit/trust/test_entity_router_domain.py` e a avaliação V-08.
4. Atualizar versão, commit, hash e data em `THIRD_PARTY_NOTICES.md` e nesta seção.
5. Commit com revisão.

Responsável: o responsável pelo projeto, ou quem ele designar como operador. Frequência sugerida: mensal, ou antes de cada entrega. `python3 scripts/update-public-suffix-list.py --check` confere a cópia contra os valores fixados.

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
| `THREAT_FEED_PATH` | vazio | Arquivo do feed comunitário já baixado (ADR-0033). Fica vazio até a confirmação dos termos do URLhaus |
| `THREAT_FEED_MAX_AGE_HOURS` | `48` | Idade máxima do arquivo do feed, de 1 a 720 h; acima disso a fonte fica indisponível |
| `RATE_LIMIT_ODBL_EXPORT_PER_MINUTE` | `20` | Limite por cliente das rotas do pacote ODbL (`/regulatory/derived-database`), separado das verificações; de 1 a 10 000 |
| `VERITY_GIT_COMMIT` | vazio | Revisão do código registrada no manifesto da base derivada. Sem ela, vale `RENDER_GIT_COMMIT` se a plataforma fornecer; sem nenhum dos dois, o manifesto diz `unknown` |
| `REGULATORY_CORROBORATION_ENABLED` | `false` | Usa a base local CVM/BCB (ODbL) como corroboração. Não ligar em produção antes da validação jurídica pendente (matriz ODbL). Valor inválido desliga |
| `IDENTIFICATION_DEADLINE_SECONDS` | `7.5` | Prazo interno da coleta, de 1 a 9 s; a resposta cabe nos 10 s do cliente web |
| `IDENTIFICATION_SOURCE_TIMEOUT_SECONDS` | `2.5` | Timeout por fonte, de 0,5 a 3 s |

O RPC e o Sourcify usam a configuração que já existe (`EVM_RPC_*`, `SOURCIFY_ENABLED`). Não há chave nem serviço pago. `THREAT_FEED_AUTH_KEY` é lida só pelo script de atualização, nunca pela API, e não deve ser configurada no serviço web.

## Antes de ativar em produção
1. Conferir os termos de uso do RDAP do Registro.br, dos servidores de gTLD e do resolvedor DNS.
2. Medir os sinais com corpus rotulado real. Hoje só existe o corpus sintético (`docs/delivery/v08-identification-report.md`).
3. A tela de verificação já mostra o bloco "Identificação técnica" quando o recurso está ligado.

## Limites
- Prazo global de 7,5 s; 2,5 s por fonte.
- Até 5 domínios ou endereços consultados por pedido.
- Cache em memória (RDAP 6 h, DNS 10 min), em uma instância.
- O limite por cliente é o balde `verification`.

## Avaliação V-08 (corpus sintético)
Relatório gerado e versionado: `docs/delivery/v08-identification-report.md`, com versão do corpus, critérios de classificação, métricas por classe, erros, abstenções e limitações. **Os resultados são sintéticos e não representam desempenho em produção.**

Regenerar:

```bash
cd apps/backend
PYTHONPATH=src:../../packages/trust-core/src uv run --frozen python -m tests.evaluation.identification --markdown ../../docs/delivery/v08-identification-report.md
```

O teste `tests/evaluation/test_identification_corpus.py` falha se o arquivo versionado ficar diferente do gerado.

Critérios, em resumo:
- detecção de risco, abstenção e capacidade conclusiva são medidas separadas;
- abstenção é ficar sem `RISK_SIGNALS` com fonte indisponível, e não conta como VN nem como FN;
- conclusivo é ter `findings` sem `INCONCLUSIVE`, o que nunca acontece com fonte indisponível.

Histórico:
- `identification-corpus-1` contava indisponibilidade como VN e o feed vencido como FN. Foi corrigido na versão 2.
- `identification-corpus-3` acrescenta T-11 (`bancoexemplo.github.io`), que depende da PSL com sufixos privados.
