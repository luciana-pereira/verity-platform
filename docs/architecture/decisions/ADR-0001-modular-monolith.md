# ADR-0001: Modular Monolith como estilo inicial

- Status: Accepted
- Data: 2026-11-28

## Contexto

O prazo do hackathon exige implementação integrada, testável e simples de operar. Microsserviços adicionariam rede, deploy, observabilidade e consistência distribuída sem benefício comprovado no MVP.

## Decisão

Usar um único backend FastAPI com quatro Bounded Contexts isolados por pacotes, contratos e regras de dependência. Preparar extração futura sem antecipar distribuição.

## Consequências

- Menor custo operacional e menor tempo de integração.
- Fronteiras de domínio são verificadas por revisão e testes de arquitetura.
- Falha de processo pode afetar o monólito; mitigar com timeouts, tratamento de exceção e isolamento do lab.
- Extração de serviço exige ADR próprio e evidência de necessidade.
