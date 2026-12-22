# Vetores de comunicados oficiais v1 (VERITY)

Contrato do formato `VERITY-ADVISORY-v1` e da autorização `VERITY-ADVISORY-KEY-AUTHORIZATION-v1` (ADR-0034, Etapa 1). Vetores publicados não são alterados (`docs/delivery/engineering-rules.md` §7); mudança de formato gera nova `schema_version` e novo diretório. Novos casos para as etapas seguintes entram em arquivos novos, sem mudar os existentes.

## Chaves

Só as quatro chaves de teste da RFC 8032 §7.1 (as mesmas de `../../ed25519/rfc8032-section-7.1.json`). As sementes são públicas na própria RFC e **não estão no repositório**. Qualquer pessoa pode assinar com elas: são aceitas só no ambiente `TEST` (decisão D4) e listadas em `synthetic-key-ids.json` (classe `RFC8032_PUBLIC_SECRET`).

| Chave RFC | Papel |
|---|---|
| TEST 1 | chave do registro de teste; assina as autorizações |
| TEST 2 | chave de comunicados `ACTIVE` |
| TEST SHA(abc) | segunda chave de comunicados (`RETIRED`; `REVOKED` no caso `key-03`) |
| TEST 3 | chave estranha: fora das âncoras; também faz o papel de chave de auditoria |

`registry_id` de todos os vetores: `verity-test` (decisão D10).

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `synthetic-key-ids.json` | as quatro chaves, `key_id`, papel e ambiente aceito (`TEST`) |
| `registry-anchors.json` | âncoras do registro de teste (TEST 1 `ACTIVE`), no formato de `deploy/registry/anchors.json` |
| `advisory-anchors.json` | âncoras de comunicados (`environment` `TEST`, época 1) com as duas autorizações |
| `authorization-basic.json`, `authorization-rotated-key.json` | autorizações assinadas por TEST 1, com o `key_id` do registro dentro do payload (D12) |
| `feed-01-basic.json` a `feed-04-unicode.json` | feeds assinados por TEST 2, encadeados (sequências 1 a 4); o 3 é vazio; o 4 tem os limites de texto de D5 (título com 160 pontos de código, que são 320 unidades UTF-16) |
| `cases.json` | casos positivos e negativos: assinatura, prefixo, canonicalização, ambiente, esquema, texto, autorização, âncoras, chaves e sequência |

Cada vetor assinado tem `prefix`, `public_key_hex`, `key_id`, `payload`, `signing_input_hex` (prefixo + 0x0A + JCS), `document_hash` (SHA-256 dos bytes assinados) e `signature_b64url`, como `../../registry/v1/`. Os arquivos são ASCII: caracteres não ASCII, inclusive os invisíveis e os bidirecionais dos casos de texto, aparecem escapados (`\uXXXX`).

Em `cases.json`, `expected.schema` e `expected.signature` são conferidos na Etapa 1. `expected.later` e `expected.later_stage` registram o código esperado nas Etapas 3 a 5 (autorização, verificação e marca d'água); lista vazia quer dizer aceito.

## Geração

`scripts/generate-advisory-vectors.py` (decisão D3). Aceita só as quatro sementes da RFC, por pipe na entrada padrão, e confere a chave pública derivada de cada uma antes de assinar; qualquer outra semente é recusada sem eco. As sementes ficam num arquivo temporário fora do repositório, apagado depois. Ed25519 é determinístico: `--check` recalcula e compara byte a byte.

## Verificação independente (decisão D11)

Em 2026-12-07, com OpenSSL 3.0.13 (`openssl pkeyutl -verify -pubin -rawin`, chave pública em DER), sobre os bytes `prefixo + 0x0A + JCS`: 27 assinaturas conferidas, 19 esperadas válidas verificadas e 8 esperadas inválidas recusadas, sem divergência com o `cryptography`.

## SHA-256

```
fc247fb75c9a15cba8f2360c7ca0d4190b12e882e9736ed921221a9b7fef82f7  advisory-anchors.json
64cafd20069d7d35043496a4ebb9b0ddc3b5bbce38c536d722f5ffdd334933e8  authorization-basic.json
fc66cc914cbac70bda3a6e689292258979122e4d7f4338e8f608d81f7cad9196  authorization-rotated-key.json
3d849807fe2c7468614a00353c36ede101f69ac95cf709d2134a9429a0541946  cases.json
39a29024b96193930fa1a85536e5783859d24dc2cff9d01b828470687c77c33e  feed-01-basic.json
f7c3f32a484d8ecc5f40784acd5caa900063ed52cebc433b1cbdc4bf594e2655  feed-02-update.json
d78fb5bb9c8d2ee92af2627de6756811e0918d2c61293864f2ddd738d053034d  feed-03-empty.json
6dc7de1d75eb6ef57546c433b1fe96a6b5e279ee4207ee4f4cef227084711855  feed-04-unicode.json
b19cc03fa501ac5b2c8151933153173103dd32447af95901aa66804c4637c9d5  registry-anchors.json
e24d2fb7bd1a9604f90cb85d388641234fe9410df15a10974d3dc1714e2d8b63  synthetic-key-ids.json
```
