# ADR-0011: Sessões opacas gerenciadas pelo servidor
- Status: Accepted
- Data: 2026-11-28
## Contexto
Operadores publicam e revogam registros e conduzem incidentes. Essas ações exigem sessão autenticada que possa ser revogada imediatamente. A verificação pública por investidores não exige login.
## Decisão
- Sessão administrativa com token opaco aleatório de 256 bits, armazenado no servidor apenas como hash SHA-256.
- Cookie `__Host-` com `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/`, sem `Domain`.
- Expiração por inatividade e expiração absoluta. Valores iniciais propostos: 15 minutos e 8 horas, a confirmar no Lote 3.
- Novo token no login e em mudança de privilégio (prevenção de fixação). Logout e revogação administrativa invalidam no servidor.
- Proteção CSRF por token sincronizado para métodos que alteram estado, além de `SameSite`.
- Registro de criação, renovação e encerramento de sessão na auditoria, sem o valor do token.
- Senha local, se houver, com Argon2id; MFA quando viável; OIDC como evolução.
## Alternativas descartadas
- JWT em `localStorage`: exposto a XSS e difícil de revogar antes de expirar.
- JWT em cookie sem estado: revogação exige lista de bloqueio, o que recria estado no servidor sem ganho no monólito.
## Consequências
- Uma consulta ao banco por requisição autenticada; aceitável com SQLite em instância única.
- Escala horizontal exigiria armazenamento de sessão compartilhado (PostgreSQL), registrado em ADR próprio quando necessário.
## Nota — 2026-11-28 (Lote 5)
Acrescenta detalhes sem alterar a decisão acima. Especificação em `specs/security-lab/design.md` Partes B e C.
- Os valores de 15 minutos e 8 horas passam a ser os parâmetros iniciais P-SEC-01 e P-SEC-02, configuráveis e sujeitos a teste.
- Cookie nomeado `__Host-verity_admin`; rotas públicas não recebem nem aceitam esse cookie.
- CSRF com token sincronizado e conferência de `Origin`.
- Reautenticação recente (P-SEC-03) para ações críticas; MFA por TOTP proposta como obrigatória para papéis privilegiados (Q-SEC-1).
- Limite de sessões simultâneas (P-SEC-04) e revogação de todas as sessões em troca de senha, redefinição ou desativação de conta.
