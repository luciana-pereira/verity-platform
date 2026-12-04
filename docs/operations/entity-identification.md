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
| `THREAT_FEED_PATH` | vazio | Arquivo do feed comunitário já baixado (ADR-0033) |

O RPC e o Sourcify usam a configuração que já existe (`EVM_RPC_*`, `SOURCIFY_ENABLED`). Não há chave nem serviço pago.

## Antes de ativar em produção
1. Conferir os termos de uso do RDAP do Registro.br, dos servidores de gTLD e do resolvedor DNS.
2. Medir os sinais com corpus rotulado (V-08).
3. Publicar a tela do frontend (pendente).

## Limites
- Prazo global de 7,5 s; 2,5 s por fonte.
- Até 5 domínios ou endereços consultados por pedido.
- Cache em memória (RDAP 6 h, DNS 10 min), em uma instância.
- O limite por cliente é o balde `verification`.
