# Spec — Security Assurance / Lab

> **Nota normativa (2026-12-02):** Edital nº 01/2026, **Versão 2** (30/11/2026), itens 4.5 e 20.2 e Anexo I - D-10. A equipe é responsável por montar e executar seu próprio laboratório isolado, utilizando aplicação fictícia própria ou aplicação de treinamento open source. Toda massa de teste será sintética. Nenhum sistema real da GLINA, da Plataforma, de outras equipes ou de terceiros poderá ser testado. Onde este documento mencionar "laboratório oficial", `pending official lab` ou "alvo da organização" (texto da Versão 1, que não é mais regra), leia-se o laboratório da equipe (OWASP Juice Shop por digest, em `lab/`); isso não é bloqueio. Ver ADR-0006 e D-D10-1 em `docs/architecture/decision-register.md`.

## Status

Laboratório da equipe ativo (OWASP Juice Shop isolado, `lab/`). Os requisitos condicionais abaixo valem para esse alvo. Estado de implementação por requisito: `docs/delivery/d10-completion-matrix.md`.

## Requisitos condicionais

- FR-LAB-01: Executar testes somente em cópia local explicitamente autorizada.
- FR-LAB-02: Isolar rede, dados, volumes e credenciais do laboratório.
- FR-LAB-03: Para cada finding, registrar reprodução, impacto, causa raiz, correção e regressão.
- FR-LAB-04: Não testar sistemas da organização, terceiros ou outras equipes.
- FR-LAB-05: Não declarar substituto até confirmar que a regra do desafio permite essa alternativa.

## Critérios de aceite

- Origem e autorização do alvo estão documentadas.
- Evidências correspondem a commit e ambiente reproduzíveis.
- Testes demonstram comportamento antes e depois da correção.
