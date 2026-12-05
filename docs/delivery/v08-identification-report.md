# V-08: avaliação sintética da identificação dinâmica

> Arquivo gerado. Não editar à mão. Regenerar com:
> `cd apps/backend && PYTHONPATH=src:../../packages/trust-core/src uv run --frozen python -m tests.evaluation.identification --markdown ../../docs/delivery/v08-identification-report.md`

**Resultados sintéticos.** Marcas, domínios, titulares e respostas de fonte são fictícios e montados em memória, sem nenhuma consulta real. As taxas medem as regras `CorrelationRuleSet` v1 e os sinais Unicode locais contra rótulos escritos pela equipe. Não representam desempenho em produção.

- Corpus: `identification-corpus-3` (40 casos), `apps/backend/tests/evaluation/identification_corpus.json`.
- Código avaliado: normalização do domínio, `unicode_signals` (índice sintético dos hosts registrados), Public Suffix List estática, `correlate_domain` e `findings`.
- As regras de produção não foram alteradas para a avaliação.

## Critérios de classificação

- **Verdade:** `RISK` (imitação de marca, homógrafo ou listagem em feed) ou `NO_RISK`.
- **Predição positiva:** `findings` contém `RISK_SIGNALS`.
- **Predição negativa:** sem `RISK_SIGNALS` e com todas as fontes respondendo (`completeness = COMPLETE`).
- **Abstenção:** sem `RISK_SIGNALS` e com fonte indisponível. Não conta como VN nem como FN: indisponibilidade não é ausência de ameaça.
- Sinal de risco com fonte indisponível só conta como positivo porque vem de regra local (C-06 ou sinais Unicode); o teste confere.
- **Conclusivo:** `findings` sem `INCONCLUSIVE`. Com fonte indisponível, nunca.

## Detecção de risco

| Classe | Casos | VP | FP | FN | VN | Abstenções (com ameaça real) | Precisão | Revocação |
|---|---|---|---|---|---|---|---|---|
| Domínios legítimos recentes | 5 | 0 | 3 | 0 | 2 | 0 (0) | 0,00 | n/a |
| Typosquatting | 11 | 10 | 0 | 1 | 0 | 0 (0) | 1,00 | 0,91 |
| Homógrafos | 5 | 4 | 0 | 1 | 0 | 0 (0) | 1,00 | 0,80 |
| Armadilhas de falso positivo | 8 | 0 | 2 | 0 | 6 | 0 (0) | 0,00 | n/a |
| Sinais de feed (inclui feed vencido) | 5 | 2 | 0 | 0 | 1 | 2 (1) | 1,00 | 1,00 |
| Fontes indisponíveis | 6 | 1 | 0 | 0 | 0 | 5 (0) | 1,00 | 1,00 |
| Total | 40 | 17 | 5 | 2 | 9 | 7 (1) | 0,77 | 0,89 |

Precisão 0,00 numa classe sem ameaça real quer dizer que todo alerta da classe foi falso. A revocação conta só casos decididos; ameaças perdidas por abstenção aparecem na coluna de abstenções.

## Capacidade conclusiva

| Classe | Casos | Fontes completas | Conclusivos (completas) | Fontes parciais | Conclusivos (parciais) | Taxa conclusiva (completas) |
|---|---|---|---|---|---|---|
| Domínios legítimos recentes | 5 | 5 | 4 | 0 | 0 | 0,80 |
| Typosquatting | 11 | 11 | 9 | 0 | 0 | 0,82 |
| Homógrafos | 5 | 5 | 5 | 0 | 0 | 1,00 |
| Armadilhas de falso positivo | 8 | 8 | 7 | 0 | 0 | 0,88 |
| Sinais de feed (inclui feed vencido) | 5 | 3 | 2 | 2 | 0 | 0,67 |
| Fontes indisponíveis | 6 | 0 | 0 | 6 | 0 | n/a |
| Total | 40 | 32 | 27 | 8 | 0 | 0,84 |

## Erros de detecção

- L-01 (FP): C-07: registro com menos de 30 dias é sinal de risco; domínio legítimo novo é sinalizado (informativo, não muda o veredito)
- L-02 (FP): C-07: registro recente sinalizado
- L-03 (FP): C-07: registro recente sinalizado
- T-07 (FN): C-06 olha só o domínio registrável; marca usada como subdomínio de outro domínio não é sinalizada
- H-05 (FN): acento latino (ó) não é script misto nem tem o mesmo skeleton; a variação vira xn-- e escapa da comparação de um caractere
- F-05 (FP): domínio secundário legítimo da marca fora da lista de domínios oficiais é sinalizado (lista incompleta)
- F-06 (FP): empresa legítima com nome a um caractere de uma marca listada é sinalizada

## Abstenções

- S-03: feed vencido ou ausente fica UNAVAILABLE (comportamento correto): o caso vira abstenção, não falso negativo; o sinal só volta com o arquivo atualizado
- S-05
- U-01
- U-02
- U-03
- U-04
- U-06

## Limitações

- Corpus pequeno (40 casos), escrito pela mesma equipe que escreveu as regras. Serve para comparar versões das regras, não para estimar desempenho real.
- Marcas sintéticas; a lista real de marcas (`phishing_brands.py`) não foi medida.
- RDAP, DNS e feed simulados: sem medida de cobertura, latência ou erro das fontes reais.
- Base CVM/BCB `DISABLED` em todos os casos (configuração padrão): corroboração institucional não medida.
- `tests/evaluation/test_identification_corpus.py` falha se aparecer erro sem lacuna documentada, se uma lacuna deixar de ocorrer, se um caso com fonte indisponível virar VN, FN ou conclusivo, ou se este arquivo ficar diferente do gerado.
