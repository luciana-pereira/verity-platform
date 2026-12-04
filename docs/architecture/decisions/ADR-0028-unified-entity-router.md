# ADR-0028: Roteador Unificado de Entidades e modelo de evidências
- Status: Accepted (2026-12-04, pela responsável pelo produto, que aprovou arquiteturalmente a implementação). Implementado e testado localmente; evidências externas desligadas por padrão.
- Data: 2026-12-04
- Relacionados: ADR-0009, ADR-0010, ADR-0020, ADR-0022, ADR-0023, ADR-0027 (emendas) e ADR-0029 a ADR-0033.

## Contexto
O registro assinado era a única fonte de conhecimento sobre canais. Por isso, um domínio legítimo e fora do registro, como `google.com.br`, só podia receber `NO_MATCH`. O produto precisa identificar e analisar sites, domínios, e-mails e instituições por várias fontes, sem perder o registro como autoridade de reconhecimento.

## Decisão
1. **Rota nova e aditiva.** `POST /api/v1/verifications/entities` recebe `{kind, value, chain_id?}` e aceita 10 tipos: `LINK`, `DOMAIN`, `EMAIL`, `PHONE`, `REFERENCE_CODE`, `MESSAGE`, `WALLET_OR_TRANSACTION`, `QR_CODE` (conteúdo já decodificado; a imagem nunca chega ao backend), `SEAL` e `SESSION_CODE`. As rotas existentes não mudam.
2. **Extração pura** (`trust/domain/entities.py`), sem rede, DNS nem I/O. A entrada vira entidades atômicas tipadas: `RegistrableDomain`, `PhoneE164`, `ReferenceCode`, `SessionCode`, `SealCredential`, `PixEmvPayload`, `EvmAddress` e `EvmTxHash`.
   - O payload Pix é tratado inteiro: a chave que está dentro dele nunca vira outra entidade.
   - Até 20 entidades por pedido.
3. **Veredito.** Cada entidade com tipo correspondente no registro é verificada **de forma síncrona e local** pelo `VerifyIdentifier` existente (ADR-0009). Esse estado é o único veredito.
   - `SESSION_CODE` responde `UNABLE_TO_CONFIRM` com `INPUT_TYPE_NOT_SUPPORTED`: não existe fonte confiável de códigos de sessão.
   - `SEAL` confere a assinatura Ed25519 contra as âncoras, com o contexto `VERITY-SEAL-v1\n` mais o JCS do payload, e a validade do selo. Depois devolve o estado da própria entrada no registro vigente. O selo nunca cria reconhecimento por conta própria.
   - Hash de transação e host de cobrança Pix não têm tipo no registro (`registry: null`).
4. **D-D7, mantida.** Só `RegistrableDomain` (RDAP e DNS sobre HTTPS), `EvmAddress` e `EvmTxHash` (RPC em allowlist e Sourcify) podem acionar adaptadores de rede.
   - Telefone, código de referência, código de sessão, selo e Pix são avaliados 100% localmente.
   - Nunca saem: texto da mensagem, imagem de QR, telefone, parte local do e-mail, códigos, payload Pix e dados de pessoa física.
5. **Evidências**, só com `IDENTIFICATION_EVIDENCE_ENABLED=true` (padrão `false`):
   - coleta paralela, com prazo global de 7,5 s e timeout de 2,5 s por fonte;
   - no máximo 5 entidades de rede por pedido;
   - cache em memória com TTL por fonte: RDAP 6 h (negativo 15 min), DNS 10 min.
   Cada `EvidenceItem` registra fonte, nome da fonte, horário, duração, resultado e idade do cache, nunca o valor consultado.
6. **Correlação.** O `CorrelationRuleSet` v1 (ADR-0031) produz o bloco aditivo `identification`:
   - identificação técnica, corroboração institucional, titular, sinais e completude;
   - o aviso fixo "Identificação técnica não equivale a canal oficial nem a segurança", sempre na resposta.
7. **Pix local** (`trust/domain/pix.py`): TLV EMV e CRC16-CCITT conferidos localmente. A chave e o nome do recebedor nunca são devolvidos, só o tipo da chave. Uma chave CNPJ é conferida na base local CVM/BCB (ADR-0022).
8. **Lina** (ADR-0027): a rota publica o contexto `ENTITY_VERIFICATION`. A projeção leva códigos, o titular pessoa jurídica e as fontes com seus resultados, mas não os valores consultados.

## Consequências
- `google.com.br` continua `NOT_RECOGNIZED` / `NO_MATCH` no registro. Com as evidências ligadas, também mostra "titular identificado: Google Brasil Internet Ltda, CNPJ 06.990.590/0001-23, segundo o Registro.br, em <horário>".
- O frontend ainda usa as rotas antigas. A tela do seletor com os 10 tipos e do bloco `identification` é pendência.
- Nenhum perfil do Offline Signer emite selos ainda; a verificação está pronta e testada com chave de teste.

## Implementação
- Domínio: `trust/domain/{entities,registrable,pix,seal,correlation}.py`.
- Aplicação: `trust/application/entity_router.py` e as portas novas em `trust/application/ports.py`.
- Infraestrutura: `trust/infrastructure/identification/{rdap,doh,threat_feed,evm_evidence}.py`.
- Apresentação: `trust/presentation/entity_api.py`, `shared/config.py`, `main.py`; `lina_chat/domain/analysis_context.py`.
- Testes: `tests/unit/trust/test_entity_router_domain.py`, `tests/unit/trust/test_identification_adapters.py`, `tests/integration/test_entity_router_api.py`.
