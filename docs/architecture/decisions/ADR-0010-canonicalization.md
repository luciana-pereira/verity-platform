# ADR-0010: Canonicalização de payloads JSON e de identificadores
- Status: Accepted
- Data: 2026-11-28
## Contexto
ADR-0003 exige assinar bytes canônicos, mas não define o algoritmo. JSON serializado de formas diferentes produz bytes diferentes e pode invalidar assinaturas legítimas ou permitir ambiguidade. URLs e domínios têm múltiplas grafias equivalentes (caixa, IDN, ponto final, porta padrão) e grafias enganosas (`userinfo`, caracteres confundíveis), o que afeta diretamente falsos positivos e falsos negativos.
## Decisão
### Payload assinado
- Canonicalizar com JSON Canonicalization Scheme (RFC 8785, JCS).
- Proibir números de ponto flutuante no payload; inteiros acima de 2^53 − 1 e valores monetários são strings decimais.
- Timestamps em RFC 3339 UTC com sufixo `Z`.
- Bytes assinados = prefixo de separação de domínio `VERITY-REGISTRY-v1` + `0x0A` + bytes JCS. Outros documentos assinados usam prefixo próprio, impedindo reutilização de assinatura entre tipos.
- Publicar vetores de teste (payload, bytes canônicos em hex, chave pública, assinatura) junto da especificação.
### URLs e domínios
- Analisar com o algoritmo WHATWG URL; não usar regex nem substring.
- Esquemas aceitos: `https`. Outros esquemas não são comparados e retornam `UNABLE_TO_CONFIRM` com motivo específico.
- Host: IDNA UTS #46 (não transicional) para A-label, minúsculas, remoção de um único ponto final.
- Porta padrão (443) removida; porta explícita diferente faz parte da identidade.
- URL com `userinfo` é rejeitada para correspondência e sinalizada com motivo próprio.
- Correspondência exata por origem (esquema + host + porta). Subdomínio não herda reconhecimento do domínio pai. Caminho e parâmetros só participam se o tipo de entrada do registro declarar isso.
- Host com mistura de scripts ou confundível com entrada do registro gera `reason_code` adicional, sem mudar o estado por si só.
- Limite de tamanho de entrada (2048 caracteres) antes da análise.
### Outros identificadores
- Carteira: EIP-55 obrigatório mais chain ID; checksum inválido não é corrigido automaticamente.
- E-mail: domínio normalizado como host; parte local preservada.
- Telefone de teste: E.164.
## Alternativas descartadas
- `json.dumps(sort_keys=True)`: não especifica formato numérico nem escape de forma interoperável com o navegador.
- Comparação por substring ou sufixo de domínio: cria equivalências falsas (`glina.com.evil.example`).
## Consequências
- Backend e navegador precisam produzir os mesmos bytes; os vetores de teste são o contrato.
- A biblioteca para UTS #46 e JCS será escolhida na implementação, com justificativa de dependência (o módulo `idna` da stdlib implementa IDNA 2003 e não atende).
- Mudança de regra de normalização exige nova `schema_version` e atualização dos vetores.

## Emenda — 2026-12-04 (ADR-0028: Roteador Unificado de Entidades)
- O domínio registrável (ADR-0032) é um valor derivado do host normalizado (`www.google.com.br` vira `google.com.br`). Ele serve só para agrupar evidências.
- A normalização e a correspondência exata com o registro não mudam: `www.glina.example` continua `NO_MATCH`, agora com o sinal informativo C-02.
