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
- `POST /api/v1/verifications/message`: por item extraído do texto (site, domínio, e-mail). O texto nunca sai da VERITY.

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

**DNSSEC:** `dnssec_validated` é a indicação AD do resolvedor DNS sobre HTTPS, que valida a cadeia do lado dele. A VERITY não valida localmente DNSKEY, DS e RRSIG. O RDAP informa separadamente se a delegação é assinada (`dnssec_signed`).

**URLhaus:** a lista `text_online` do URLhaus (ou outra lista comunitária com uma URL por linha), baixada pela operação, é lida localmente por `THREAT_FEED_PATH`. Nenhuma consulta por pedido é feita ao serviço.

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
| `IDENTIFICATION_DEADLINE_SECONDS` | `7.5` | Prazo interno da coleta, de 1 a 9 s; a resposta cabe nos 10 s do cliente web |
| `IDENTIFICATION_SOURCE_TIMEOUT_SECONDS` | `2.5` | Timeout por fonte, de 0,5 a 3 s |

O RPC e o Sourcify usam a configuração que já existe (`EVM_RPC_*`, `SOURCIFY_ENABLED`). Não há chave nem serviço pago.

## Antes de ativar em produção
1. Conferir os termos de uso do RDAP do Registro.br, dos servidores de gTLD e do resolvedor DNS.
2. Medir os sinais com corpus rotulado (V-08).
3. A tela de verificação já mostra o bloco "Identificação técnica" quando o recurso está ligado.

## Limites
- Prazo global de 7,5 s; 2,5 s por fonte.
- Até 5 domínios ou endereços consultados por pedido.
- Cache em memória (RDAP 6 h, DNS 10 min), em uma instância.
- O limite por cliente é o balde `verification`.
