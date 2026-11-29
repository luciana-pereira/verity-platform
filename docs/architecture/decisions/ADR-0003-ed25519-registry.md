# ADR-0003: Ed25519 para assinatura do registro

- Status: Accepted
- Data: 2026-11-28

## Contexto

O investidor precisa verificar o registro de forma independente e detectar adulteração.

## Decisão

Assinar bytes canônicos do payload com Ed25519. Publicar chave pública/`key_id` por mecanismo de bootstrap documentado. A chave privada não será enviada ao frontend, incluída em bundle, log ou repositório.

O payload terá `schema_version`, `registry_id`, `sequence`, `issued_at`, `not_before`, `expires_at`, `key_id` e entradas. A canonicalização e o formato de assinatura serão especificados e testados com vetores conhecidos.

## Consequências

- Verificação pode ocorrer no backend e no navegador usando chave pública.
- Rotação e revogação de chave precisam de procedimento documentado.
- Assinatura válida não impede replay; o verificador precisa de validade e anti-rollback.
- A demo usa chave de teste; produção exigiria KMS/HSM ou serviço de assinatura isolado e controles de aprovação.
