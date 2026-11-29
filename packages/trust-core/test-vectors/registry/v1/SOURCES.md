# Vetores do documento de registro v1 (VERITY)

Contrato entre backend, Offline Signer e navegador (ADR-0010, D-F2-2). Vetores publicados não são alterados; mudança de formato gera nova `schema_version` e novo diretório.

| Arquivo | Conteúdo |
|---|---|
| `registry-document-basic.json` | Payload v1 com entradas `URL_ORIGIN`, `DOMAIN` (IDN) e `EMAIL` revogada; bytes assinados em hex (`VERITY-REGISTRY-v1` + 0x0A + JCS), `document_hash`, `key_id` e assinatura base64url sem padding |

Assinado com a chave de teste da RFC 8032 §7.1 TEST 1, cuja semente é pública na própria RFC. A semente não está no vetor. Ed25519 é determinístico: qualquer implementação conforme reproduz a mesma assinatura sobre os mesmos bytes.

SHA-256: `7dd8bce784be7114d2e83fc0f5bd96d875e0f95c80628e6a2d8f6275cc8ffb49  registry-document-basic.json`
