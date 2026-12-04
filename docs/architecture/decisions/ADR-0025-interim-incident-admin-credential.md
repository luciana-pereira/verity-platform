# ADR-0025: Credencial administrativa provisória para escrever incidentes

- Status: **Proposed** (implementação pronta na branch `feat/evm-simulator`, desligada por padrão)
- Data: 2026-12-04
- Relaciona: ADR-0011 (sessões, `PLANNED`), ADR-0014, Q-SEC-1 a Q-SEC-4, controle D10-SEC-01

## Contexto
A API de Incident Response (`/api/v1/admin/incidents`) não tem autenticação. Hoje ela só é montada com `INCIDENT_ADMIN_API_ENABLED`, e a aplicação recusa subir assim em `demo-public`. A responsável pediu:
- consulta pública dos incidentes sintéticos;
- criação e alteração só com credencial verificada no backend;
- nenhuma tela de login para o investidor;
- nenhuma credencial no frontend.

## Decisão proposta
1. **Novo modo** `INCIDENT_PUBLIC_READ_ENABLED`, permitido em `demo-public`:
   - as rotas `GET` ficam abertas;
   - as rotas `POST` (criar e transicionar, o que inclui encerrar) exigem `Authorization: Bearer <token>`.
2. **Segredo e comparação.** O backend recebe só o **SHA-256** do token (`INCIDENT_ADMIN_TOKEN_SHA256`) e compara em tempo constante. O token deve ser aleatório, com pelo menos 32 caracteres; a recomendação é `openssl rand -hex 32`. Ele é guardado fora do repositório e nunca vai para o frontend, o bundle, o log ou a resposta.
3. **Respostas de erro:**
   - sem hash configurado, a escrita responde **503** `ADMIN_WRITE_DISABLED`;
   - sem cabeçalho, ou com token errado, responde **403** `ADMIN_CREDENTIAL_INVALID`.
4. **Ordem das verificações.** O rate limit das escritas roda antes da verificação, então tentativas erradas também contam. A validação dos dados, o tratamento de erros sem detalhes e a timeline somente inserção continuam como estão.
5. **Registro.**
   - Cada tentativa de escrita grava no log `incident_admin_write outcome=<OK|MISSING|INVALID|NOT_CONFIGURED>`, sem token nem corpo.
   - As escritas aceitas já entram na auditoria encadeada do ADR-0012 pelo repositório de Incident Response (`INCIDENT_DECLARED`, `INCIDENT_STATUS_CHANGED`), com o ator fixo `system:incident-response`.
   - Tentativas recusadas não entram na auditoria encadeada, só no log.
6. **Modo local sem autenticação.** `INCIDENT_ADMIN_API_ENABLED` continua existindo só para ambiente local e continua recusado em `demo-public`.

## O que isto NÃO é
Não implementa o ADR-0011. Faltam:
- sessão opaca com cookie `HttpOnly`/`Secure`/`SameSite`;
- CSRF e validação de `Origin`;
- MFA;
- rotação de sessão;
- papéis e separação de funções (SoD);
- aprovação dupla (ADR-0014);
- identificação da pessoa na auditoria (ADR-0011 e ADR-0012): a cadeia registra a escrita, mas o ator é sempre `system:incident-response`, e as criações e o encerramento de sessão exigidos pelo ADR-0011 não existem.

Uma credencial compartilhada não identifica a pessoa. Por isso, também não atende a revogação integrada nem o quórum de Incident Response.

## Riscos
- Quem tiver o token escreve como administrador. Mitigações: token longo, só o hash no servidor, rate limit e rotação manual (trocar o hash no painel do Render).
- A consulta pública mostra tudo o que for gravado. Só se registram incidentes **sintéticos**; nada de dados pessoais ou reais.

## Alternativas
- **Ligar a API atual em `demo-public`:** sem nenhuma proteção. Rejeitada.
- **Implementar o ADR-0011 completo antes do prazo:** inviável com qualidade até 04/12.
- **Manter tudo desligado em produção:** é o padrão e continua valendo até a aceitação e a configuração.
