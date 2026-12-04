# ADR-0023: Análise heurística de phishing integrada ao verificador de mensagens
- Status: Accepted (implementado e testado localmente em 2026-12-03; ainda não medido com corpus rotulado)
- Data: 2026-12-03

## Contexto
O verificador de mensagens (`POST /api/v1/verifications/message`) já extrai links, e-mails, telefones e códigos, normaliza cada um e dá o estado contra o registro assinado, com os sinais `LOOKALIKE_SUSPECTED` e `MIXED_SCRIPT`. Faltava ler o texto: expressões de engenharia social, links ofuscados e domínios que imitam marcas. O D-10 pede ajudar a pessoa a decidir antes de clicar, sem prometer detecção perfeita.

## Decisão
1. **Análise local, determinística, sem rede.** Regras fixas em `trust/domain/phishing.py`. Sem DNS, RDAP, reputação, abertura de URL, resolução de encurtador, NLP, LLM nem dependência nova (ADR-0008, ADR-0020, `docs/compliance/license-audit.md`).
2. **Complementar, nunca veredito.** O resultado vai no campo aditivo `analysis` da resposta de mensagem. Não cria estado de verificação, não altera o estado nem os `reason_codes` de nenhum item e não é um escore (ADR-0009, D-D1). A correlação (`correlation`) descreve a combinação de indícios e registro; não equivale a "fraude" nem a "seguro".
3. **Reuso, sem reimplementar:** `extract` e o normalizador (links e e-mails), `host_of` e o skeleton UTS #39 (`UnicodeSecurityPort`), o resultado do `VerifyIdentifier` por item e o `RegistryStatus` (registro indisponível ou expirado). Novo: links ofuscados, comparação com marcas, frases de engenharia social e a correlação.
4. **Link ofuscado nunca é confirmado.** Aparece em `analysis.links` com `registry_state = null` e não vira item verificável, mesmo que o domínio desofuscado conste do registro. Só são candidatos textos com marcador explícito (`[.]`, `hxxp://` e variantes).
5. **Lista de marcas controlada e versionada** (`phishing_brands.py`, `BRANDS_VERSION`). Não é o registro: domínios listados só servem para não gerar sinal em sites oficiais e subdomínios; não afirmam nada sobre autenticidade.
6. **Sem texto na saída de log.** A análise não registra o texto; falha na análise vira `analysis = null` e a verificação segue (I-TR-07).
7. **Sem rota nova.** Contrato existente preservado; clientes antigos ignoram `analysis`.
8. **Frontend:** painel "Indícios no texto e nos links" com textos vindos do backend (templates por código, sem texto gerado; ADR-0007), links exibidos só como texto e a lista de limitações sempre acessível.

## Alternativas descartadas
- **Escore de risco ou novo estado** (por exemplo "provável phishing"): contraria o ADR-0009 e dá falsa precisão sem corpus medido.
- **Resolver encurtadores ou consultar reputação/DNS**: rede e terceiros no caminho da verificação (ADR-0020 ainda Proposed); fora desta etapa.
- **Modelo de linguagem ou BERT**: viola o ADR-0008 e traria dependência pesada e licenças a auditar.
- **Segunda API só para phishing**: duplicaria extração e verificação.
- **Aceitar qualquer `x.y` como link ofuscado**: transformaria texto comum em URL; por isso exige marcador explícito.

## Consequências
- O texto continua sem persistência; a análise adiciona CPU em memória, linear no tamanho do texto (limite 10 000 caracteres).
- A taxa de falsos positivos e falsos negativos não foi medida. Medi-la exige um corpus rotulado de mensagens (V-08 da matriz D-10) e fica pendente.
- A lista de marcas e as frases precisam de manutenção humana; as mudanças têm versão (`rules_version`, `brands_version`) para reprodutibilidade.
- Nenhuma dependência nova: nada muda no inventário de licenças.

## Emenda — 2026-12-04 (ADR-0028: Roteador Unificado de Entidades)
- A lista de marcas (`phishing_brands.py`) também alimenta a regra C-06 do `CorrelationRuleSet` v1 (imitação de marca em domínio), com a mesma governança de versão.
- Os domínios oficiais da lista nunca geram sinal. Constar da lista continua não sendo reconhecimento.
