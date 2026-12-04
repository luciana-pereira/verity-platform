# ADR-0032: Domínio registrável e detecção de imitação
- Status: Accepted (2026-12-04). Implementado em `trust/domain/registrable.py` e `correlation.py`.
- Data: 2026-12-04
- Relacionados: ADR-0010, ADR-0023, ADR-0031.

## Decisão
1. **Tabela de sufixos própria e versionada** (`suffixes-2026-12-04`), no lugar da Public Suffix List completa. A tabela cobre:
   - os sufixos de segundo nível do `.br` publicados pelo Registro.br, com as categorias restritas;
   - alguns sufixos de outros ccTLDs.
   Fora dela, o último rótulo é o TLD. Isso evita incorporar um arquivo MPL-2.0 ao produto, decisão que continua aberta (D-06), e evita uma dependência nova (`tldextract` é proibido).
2. **Valor derivado.** O domínio registrável só agrupa evidências. A normalização e a correspondência exata do ADR-0010 não mudam.
3. **Imitação.**
   - Compara o rótulo registrável com a lista de marcas do ADR-0023: nome contido ou a uma edição, incluindo troca de letras vizinhas.
   - Os domínios oficiais listados de cada marca e seus subdomínios nunca geram sinal.
   - Homógrafos e alfabetos misturados continuam com os sinais do ADR-0010, em relação ao registro.

## Limitações
- Um sufixo privado ou de terceiro nível fora da tabela gera um domínio registrável curto demais.
- Por isso nenhum resultado depende só dele.
