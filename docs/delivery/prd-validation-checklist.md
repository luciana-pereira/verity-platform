# Checklist de validação funcional em produção (PRD)

Validação **funcional**, não teste de segurança ofensivo. Nada aqui envia carga, payload de ataque ou varredura para a aplicação publicada. As rotas `POST` de verificação gravam contadores agregados no banco de produção. Por isso, só devem ser usadas na validação manual pela interface, uma vez por item.

- Backend: Render, `https://verity-vxp8.onrender.com` (`render.yaml`, imagem do `Dockerfile`, banco Neon).
- Frontend: servido pelo próprio backend em `/`.
- Vercel: existe `apps/frontend/vercel.json`, que reescreve `/api` para o Render. A URL da Vercel não está registrada no repositório e não foi conferida.

## Evidência disponível (GETs de leitura em 2026-12-03, 16:08 UTC)
Estado **antes** do deploy das alterações locais desta branch.

| Item | Requisição | Resultado | Situação |
|---|---|---|---|
| Backend no ar | `GET /api/v1/health` | 200 `{"status":"ok"}` | ok |
| Frontend servido | `GET /` | 200, HTML da aplicação | ok |
| Registro assinado | `GET /api/v1/registry/current` | **503 `REGISTRY_EXPIRED`** | **falha**: sequência 2 venceu em 2026-12-03 10:23:46Z; precisa de renovação |
| Âncoras públicas | `GET /api/v1/registry/trust-anchors` | 200, `key_id` `ed25519:52d459371ea331fa078d39e8247f500b` (igual a `deploy/registry/anchors.json`) | ok |
| Decodificador | `GET /api/v1/transactions/catalog` | 200, catálogo 1.0.0 | ok; ainda sem os campos novos (`networks`) desta branch |
| Documentação interativa | `GET /docs` | 404 | ok (desligada em `demo-public`) |
| Laboratório fora do produto | `GET /api/v1/security-assurance/findings` | **200 com LAB-001 e LAB-002** | **falha** até o deploy desta branch, que deixa a rota inexistente (404) |

Monitor executado localmente contra PRD (`scripts/check-registry.py`, 2026-12-03 16:04 UTC):
- Estado `EXPIRED`, assinatura válida, sequência 2 encadeada com a 1.
- Publicado: HTTP 503 `REGISTRY_EXPIRED`.

## Checklist depois do deploy e da renovação
Marcar só com execução real e anotar data e hora.

- [ ] `GET /api/v1/health` responde 200.
- [ ] Página inicial abre sem login, em aba anônima, no desktop e no celular.
- [ ] Desktop: sem barra superior; um único seletor de tema no menu lateral. Celular: barra com botão de menu.
- [ ] Indicador do registro discreto ("Registro vigente") e tela "Registro de Confiança" com sequência e validade.
- [ ] Workflow "Monitor do registro assinado" disparado manualmente: "Publicado: HTTP 200, igual ao repositório: True".
- [ ] Verificador: um canal do registro de demonstração aparece como reconhecido. Um canal fora dele aparece como não reconhecido, com o texto de confirmação independente.
- [ ] Analisador de phishing: uma mensagem com urgência e link mostra indícios, justificativa e limitações. Uma mensagem neutra não mostra indícios.
- [ ] Decodificador: o exemplo "Aprovação ilimitada" mostra rede, contrato, permissão ilimitada e riscos. Uma rede diferente de 31337 é recusada.
- [ ] Indisponibilidade: com o registro vencido ou o backend fora, a interface mostra "Registro vencido" ou "Sem conexão com a verificação" e nunca "reconhecido".
- [ ] Laboratório ausente: nenhuma tela ou menu, e `GET /api/v1/security-assurance/findings` responde 404.
- [ ] A aplicação sobe sem o laboratório: a imagem não contém `/app/lab` (`scripts/smoke-image.sh`).
