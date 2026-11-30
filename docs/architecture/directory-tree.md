# Estrutura de diretórios proposta

```text
verity/
├── .github/workflows/
├── apps/
│   ├── backend/
│   │   ├── src/verity/
│   │   │   ├── shared/                 # config, errors, clock, logging, security primitives
│   │   │   ├── trust_identity/
│   │   │   │   ├── domain/
│   │   │   │   ├── application/
│   │   │   │   ├── infrastructure/
│   │   │   │   └── presentation/
│   │   │   ├── transaction_intelligence/
│   │   │   │   ├── domain/
│   │   │   │   ├── application/
│   │   │   │   ├── infrastructure/
│   │   │   │   └── presentation/
│   │   │   ├── security_assurance/
│   │   │   │   ├── domain/
│   │   │   │   ├── application/
│   │   │   │   ├── infrastructure/
│   │   │   │   └── presentation/
│   │   │   ├── incident_response/
│   │   │   │   ├── domain/
│   │   │   │   ├── application/
│   │   │   │   ├── infrastructure/
│   │   │   │   └── presentation/
│   │   │   ├── api.py
│   │   │   └── main.py
│   │   ├── tests/unit/
│   │   ├── tests/integration/
│   │   ├── migrations/
│   │   ├── pyproject.toml
│   │   └── Dockerfile
│   └── frontend/
│       ├── src/
│       │   ├── app/
│       │   ├── components/ui/
│       │   ├── features/
│       │   │   ├── trust-verification/
│       │   │   ├── transaction-intelligence/
│       │   │   ├── incident-response/
│       │   │   └── security-evidence/
│       │   ├── design-system/
│       │   ├── assets/lina/            # somente assets autorizados
│       │   ├── i18n/
│       │   └── main.tsx
│       ├── e2e/
│       ├── package.json
│       └── Dockerfile
├── contracts/                          # contratos sintéticos e scripts Foundry
├── lab-security/                       # PENDING; somente alvo autorizado
├── infra/
│   ├── compose.yaml
│   └── docker/
├── docs/
├── specs/
├── scripts/
├── .env.example
├── .gitignore
├── Makefile
└── README.md
```

Não criar todos os diretórios vazios no primeiro commit. Criar cada pacote quando a primeira fatia vertical exigir seu uso. A árvore é o destino arquitetural, não uma obrigação de scaffolding integral.

Configurações locais de ferramentas de desenvolvimento não fazem parte do repositório nem da árvore versionada (D-REPO-1). Regras técnicas: `docs/delivery/engineering-rules.md`; estado atual: `docs/architecture/current-state.md`.

## Atualização do Lote 7 (decisão Q-ARCH-8)
A árvore acima é preservada. Acrescentam-se, na raiz do repositório:

```text
verity/
├── packages/
│   └── trust-core/          # pacote puro e mínimo: JCS (RFC 8785) e verificação Ed25519; sem rede, banco ou framework
│       └── test-vectors/    # vetores criptográficos versionados, compartilhados por backend e signer
└── signer/                  # Offline Signer (ADR-0013): CLI local, dependências próprias, perfis de chave
    └── tests/
```

Regras: `signer/` não importa `apps/backend` (DR-06 em `docs/architecture/c4.md`); chaves privadas nunca ficam nesses diretórios (`keys/` e `*.key` estão no `.gitignore`); o código do signer segue `docs/delivery/engineering-rules.md` §7.
