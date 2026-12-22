<p align="center">
  <!-- <img src="docs/assets/verity-banner.svg" alt="VERITY by OneMind" width="100%"> -->
  <img width=""100%" alt="VERITY by OneMind" src="https://github.com/user-attachments/assets/ba6608d2-6877-4048-8717-bebd15e7f83e" />
</p>

# VERITY by OneMind

[Português](README.md) | [English](README.en.md)

A digital trust verification and transaction intelligence platform.

| | |
|---|---|
| Demo | Interface: https://verity-platform-two.vercel.app · API: https://verity-vxp8.onrender.com |
| License | [MIT](LICENSE), with third-party components in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) |

## What VERITY is

VERITY helps people assess institutional communication channels before interacting with them. It also surfaces technical evidence about digital entities and explains what a blockchain operation asks for before it is authorized.

The platform answers three practical questions:

- Does this website, email, phone number, code or wallet actually belong to the institution?
- What does this message contain, and where does it lead?
- What will this transaction authorize or move if it is signed?

## The problem

Impersonation scams copy official channels: look-alike domains, emails carrying brand names, made-up phone numbers and service codes. For the person receiving the message, telling the legitimate channel from the copy is hard.

On blockchains, the same problem shows up at signing time. The wallet displays encoded data, and an unlimited token approval can look like a harmless operation.

VERITY handles both problems with the same method:

- **Verifiable evidence:** every result states its source, the registry version and the time of the check.
- **Deterministic rules:** authenticity and risk are decided by versioned rules. No AI model takes part in the decision.
- **Explicit uncertainty:** when something cannot be confirmed, the result says so instead of assuming safety.
- **Absence is not an accusation:** not being in the institutional registry does not prove fraud. The result points to confirmation through an independent channel.

## Contents

- [What VERITY is](#what-verity-is)
- [The problem](#the-problem)
- [How VERITY works](#how-verity-works)
  - [Institutional channel verification](#institutional-channel-verification)
  - [Message and identifier analysis](#message-and-identifier-analysis)
  - [EVM transaction intelligence](#evm-transaction-intelligence)
  - [Institutional registry integrity](#institutional-registry-integrity)
  - [Lina, the explanatory assistant](#lina-the-explanatory-assistant)
- [Usage flows](#usage-flows)
- [Solution architecture](#solution-architecture)
- [Technologies](#technologies)
- [Availability and limitations](#availability-and-limitations)
- [Running the project](#running-the-project)
- [Tests and quality](#tests-and-quality)
- [Further documentation](#further-documentation)
- [Use of AI in development](#use-of-ai-in-development)
- [License](#license)

## How VERITY works

### Institutional channel verification

The person submits an identifier: URL, domain, email, phone number, reference code, wallet, channel seal, session code or the content of a QR code.

1. **Intake and identification.** The input is classified by type.
2. **Normalization and validation.** URLs and domains follow the WHATWG standard and IDNA (UTS #46); phone numbers follow E.164. IP hosts and malformed inputs are rejected with a reason.
3. **Signed registry lookup.** The normalized value is compared, by exact match, with the entries of the current institutional registry.
4. **Deterministic result.** The registry yields one of three states:
   - `RECOGNIZED`: the identifier is in a valid, non-revoked registry.
   - `NOT_RECOGNIZED`: the identifier is not in the registry, or the channel was revoked.
   - `UNABLE_TO_CONFIRM`: confirmation was not possible, for example with an expired registry, an invalid signature or an unavailable service.
5. **Additional evidence, when enabled.** For domains, the platform can query RDAP and DNS over HTTPS. For wallets and EVM hashes, it can read the network. In each case, only the registrable domain or the public address leaves the platform.
6. **Result and guidance.** The interface shows the state, the reasons (`reason_codes`), the registry version, the time and the next safe action.

The registry and the evidence play different roles:

| | Signed institutional registry | Dynamic technical evidence |
|---|---|---|
| Origin | document signed by the institution, outside the server | lookups at verification time (RDAP, DNS, on-chain reads) |
| Role | defines the result | gives context to the result |
| Can it change the state? | yes, it is the only source of the state | no |
| Example | "this domain is in the registry" | "the domain has MX, SPF and DMARC records; holder not disclosed" |

Technical evidence never makes a channel official. A holder identified in RDAP, for example, is not a confirmation from the institution.

### Message and identifier analysis

The person can paste the text of a received message, up to 10,000 characters.

- **Extraction:** the platform finds up to 20 identifiers in the text, such as links, domains, emails and phone numbers, and sends each one to the channel verification flow.
- **Phishing signals:** a local heuristic analysis looks for obfuscated links, brand names in third-party domains and typical social-engineering phrases. It runs without network access and does not change the state of any identifier.
- **Privacy:** the text is neither stored nor logged.

The result applies to each identifier found. The analysis **does not prove that the message as a whole, or its sender, is legitimate**. A message with no recognizable identifier yields `UNABLE_TO_CONFIRM`.

### EVM transaction intelligence

These are three separate capabilities, with different guarantees.

| Capability | What it does | What it does not do |
|---|---|---|
| Static analysis | Decodes the pasted calldata with a closed catalog of functions (`transfer`, `transferFrom`, `approve`, `setApprovalForAll`) and native currency transfers, and applies 23 versioned deterministic rules. Shows permissions, movements and the risk classification | Does not execute the transaction or read the network |
| On-chain lookup | Reads a transaction that is already published: status, block, confirmations, fees and `Transfer`, `Approval` and `ApprovalForAll` events. It then applies the same static analysis | Does not sign, broadcast or simulate anything on the public network |
| EVM simulation | Runs synthetic scenarios in an independent service, with Anvil on `127.0.0.1:8545` and chain ID 31337. Each run happens under a snapshot and the state is restored afterwards | Does not use public networks or real wallets, and the Anvil RPC is not exposed |

Static analysis **is not equivalent to executing** the transaction. The main API does not execute transactions. Synthetic execution happens only in the independent simulator, which the backend calls when simulation is configured; without it, a simulation request returns `SIMULATION_UNAVAILABLE` and the static analysis continues.

Rules that depend on missing data, such as the prior balance or counterparty recognition, are shown as "not evaluated". A rule that was not evaluated never counts in the transaction's favor.

### Institutional registry integrity

The institutional registry is a JSON document canonicalized with JCS (RFC 8785) and signed with Ed25519. Before using it, the backend checks:

- **Signature:** the document was signed by a trusted key from the published anchors.
- **Validity:** the registry is valid for at most 24 hours.
- **Anti-rollback:** the sequence never goes back to an older document.
- **Revocation:** revoked channels are no longer recognized.

If any check fails, every verification returns `UNABLE_TO_CONFIRM`.

The **Offline Signer** (`signer/`) is a command-line tool kept apart from the server. It generates the key and signs and renews the registry on the custodian's workstation, with no access to the network, the database or the application. The backend receives only the signed document and the public key. The private key never reaches the server, the frontend or the repository.

### Lina, the explanatory assistant

Lina explains results in plain language and suggests the next safe action.

- **Deterministic replies:** reviewed texts, selected by the result's `reason_codes`. They are always available.
- **Optional AI replies:** these depend on the Gemini API. They receive only a restricted, allowlist-based projection of the result already computed, without addresses, hashes or looked-up values, and are labeled as AI.
  - Without a valid reply from the provider, Lina falls back to the reviewed catalog.
  - Lina does not decide authenticity or risk and does not recommend investments.

## Usage flows

```mermaid
flowchart TB
    subgraph canal["Channel verification"]
        c1["URL, domain, email, phone,<br/>code, wallet, seal, QR code"] --> c2["Normalization and validation"]
        c2 --> c3["Signed registry lookup"]
        c3 --> c4["State: RECOGNIZED, NOT_RECOGNIZED<br/>or UNABLE_TO_CONFIRM"]
        c2 -.->|when enabled| c5["Evidence: RDAP, DNS, EVM read"]
        c4 --> c6["Result, reasons and next action"]
        c5 -.-> c6
    end
    subgraph mensagem["Message analysis"]
        m1["Message text"] --> m2["Extraction of up to 20 identifiers"]
        m1 --> m3["Heuristic phishing signals"]
        m2 -->|each identifier| c2
        m3 --> c6
    end
    subgraph transacao["EVM transaction"]
        t1["Pasted calldata"] --> t3["Decoding with the closed catalog"]
        t2["Hash of a published transaction"] --> t4["Read-only on-chain lookup"]
        t4 --> t3
        t3 --> t5["Rules R-TX-001 to R-TX-023"]
        t5 --> t6["Risk classification and rules not evaluated"]
        t7["Synthetic scenario"] -.->|optional service| t8["EVM simulator: before and after"]
    end
    subgraph registro["Registry maintenance"]
        r1["Custodian"] --> r2["Offline Signer: signs or renews"]
        r2 --> r3["Registry published with the public key"]
        r3 --> r4["Backend checks signature, validity and sequence"]
        r4 --> c3
    end
```

## Solution architecture

The main application is a modular monolith: a single FastAPI service serves the API and, in the published environment, the frontend build as well. The EVM simulator is a separate service. The Offline Signer runs outside any server.

```mermaid
flowchart LR
    user(["User"]) --> web["Frontend<br/>React + TypeScript"]
    subgraph principal["Main service"]
        api["FastAPI API<br/>/api/v1"]
        trust["Trust & Verification"]
        tx["Transaction Intelligence"]
        lina["Lina"]
        api --> trust
        api --> tx
        api --> lina
    end
    subgraph simsvc["EVM simulator, optional service"]
        sim["Simulator API"] --> anvil["Anvil 127.0.0.1:8545<br/>chain ID 31337"]
    end
    web --> api
    web -.-> sim
    api --> db[("SQLite in development<br/>PostgreSQL when published")]
    trust --> registry[("Signed registry<br/>and public anchors")]
    signer["Offline Signer<br/>outside the server"] -.->|signs| registry
    subgraph externas["Optional integrations and evidence sources"]
        rdap["RDAP and DNS over HTTPS"]
        rpc["EVM RPC providers<br/>read-only"]
        sourcify["Sourcify"]
        gemini["Gemini API"]
    end
    trust -.-> rdap
    tx -.-> rpc
    tx -.-> sourcify
    lina -.-> gemini
```

Solid lines are dependencies of the main operation. Dashed lines are optional components, turned on by configuration.

- **Trust & Verification** validates the registry, verifies channels and messages and correlates evidence.
- **Transaction Intelligence** decodes calls, applies the risk rules and reads published transactions.
- **Lina** produces the explanations. AI replies receive only the restricted projection of the result.
- The code follows DDD, Clean Architecture and Ports & Adapters, with dependency rules between layers checked by architecture tests. Decisions are recorded in [ADRs](docs/architecture/decisions/).

## Technologies

| Category | Technologies |
|---|---|
| Frontend | React 19, TypeScript in `strict` mode, Vite |
| Backend | Python 3.12, FastAPI, Uvicorn, Pydantic Settings, ada-url (WHATWG URL and IDNA), uv |
| Persistence | SQLAlchemy 2, Alembic, SQLite (development), PostgreSQL with psycopg 3 (published environment, Neon) |
| Blockchain and cryptography | Ed25519 with `cryptography`, in-house JCS (RFC 8785) in `packages/trust-core`, Keccak-256 with `pycryptodome` (selectors and EIP-55), read-only JSON-RPC, Anvil (Foundry) and solc in the simulator |
| Infrastructure and deployment | Docker multi-stage builds, Render (main service and simulator), Vercel (frontend), Neon (PostgreSQL), GitHub Actions |
| Tests and quality | pytest, HTTPX, Vitest, Testing Library, jsdom, Ruff, mypy in `strict` mode, pip-audit, `npm audit`, in-house secret scan |

Exact versions are in `apps/backend/pyproject.toml`, `apps/frontend/package.json` and the lock files.

## Availability and limitations

The "Public demo" column summarizes public queries made on 2026-12-06. It can change with the services' configuration. Each option's default is in [`.env.example`](.env.example).

| Module | Implementation | Public demo |
|---|---|---|
| Signed registry verification | Implemented | Active, with a synthetic registry renewed every 24 hours |
| Message analysis | Implemented | Active |
| RDAP and DNS over HTTPS evidence | Implemented; off by default (`IDENTIFICATION_EVIDENCE_ENABLED`) | On (`evidence_enabled: true`); depends on external services |
| Local threat feed | Implemented | Disabled: `THREAT_FEED_PATH` is empty and the provider's terms of use have not been validated |
| CVM/BCB corroboration | Implemented | Disabled (`REGULATORY_CORROBORATION_ENABLED=false`) until the ODbL licensing review is complete |
| Static transaction analysis | Implemented | Active on networks 31337, 1, 137, 56, 42161 and 8453 |
| On-chain lookup | Implemented | Active on the five public networks (Ethereum, Polygon PoS, BNB Smart Chain, Arbitrum One and Base), checked at `/api/v1/transactions/networks` on 2026-12-06 |
| Sourcify auxiliary ABI | Implemented; off by default (`SOURCIFY_ENABLED`) | On; no successful decoding has been observed |
| EVM simulator | Implemented; ADR-0024 in `Proposed` status | Published (9 scenarios, `simulation-evidence-v1` contract); the backend call to the simulator was validated in production (`SIMULATED` analysis). Not yet in the Vercel browser: `SIMULATOR_ALLOWED_ORIGINS` only allows the Render origin, so the panel does not load |
| Wallet recognition and contract profiles in the rules | Implemented (`RuleSet` 1.1.0; profiles `DEMO_TOKEN_31337` and `DIVERGENT_TOKEN_31337`) | Active; the published registry has no `WALLET` entries, so every counterparty shows as not recognized |
| Simulator results in the rules | Implemented (`RuleSet` 1.2.0, D-TX-5) | Active through the backend (catalog at 1.2.0); independent review of the `RuleSet` pending |
| Deterministic Lina | Implemented | Active |
| Lina with AI | Implemented; optional, depends on the Gemini API | Not validated: the queries were answered from the catalog (timeout or provider unavailable) |
| Incident response | Implemented; admin API without authentication | Not exposed |
| Sessions and roles, English and Spanish interface | Planned | — |

**Known limitations:**

- **Email:** the analysis uses the domain and its DNS records (MX, SPF and DMARC). The mailbox is not probed, and no message is sent.
- **Phone number and reference code:** checked only against the signed registry, with no external lookup.
- **`NO_MATCH`:** means only that the identifier is not in the registry that was checked. It does not mean an invalid domain or fraud.
- **On-chain reads:** depend on the configured RPC provider. The platform checks the network and the response format, not network consensus.
- **Single instance:** rate limits, queues and caches live in memory, per process.
- **Security:** the project has not been independently audited and does not claim compliance with any standard.

## Running the project

### Prerequisites

- Linux or WSL 2 with `bash`
- [uv](https://docs.astral.sh/uv/) and Python 3.12
- [nvm](https://github.com/nvm-sh/nvm) with Node.js 24
- Docker, for the simulator, the PostgreSQL tests and the image test

### One-command run

From the repository root. The script installs whatever is missing, generates a temporary synthetic key and registry, and listens only on `127.0.0.1`.

```bash
git clone https://github.com/luciana-pereira/verity-platform.git
cd verity-platform
bash scripts/dev-stack.sh        # backend on :8000 and Vite on :5173, with auto-reload
bash scripts/dev.sh              # frontend build served by the backend, as in production
bash scripts/dev.sh --tampered   # tampered registry, to see the safe failure
```

### Manual run

Backend, in `apps/backend`. It needs a valid registry and anchors; without them, every verification returns `UNABLE_TO_CONFIRM`.

```bash
uv sync --frozen
mkdir -p data
export PYTHONPATH=src:../../packages/trust-core/src
uv run --frozen alembic upgrade head
TRUST_ANCHORS_PATH=<anchors.json> REGISTRY_DOCUMENT_PATH=<registry.json> \
  uv run --frozen uvicorn verity.main:create_app --factory --host 127.0.0.1 --port 8000 --reload
```

Frontend, in `apps/frontend`, in another terminal:

```bash
source ~/.nvm/nvm.sh && nvm use 24
npm ci
npm run dev   # http://127.0.0.1:5173, proxying /api to 127.0.0.1:8000
```

### EVM simulator (optional)

The default build produces the final `release` stage, which is the runtime image. In `apps/evm-simulator`:

```bash
docker build -t verity-evm-simulator .
docker run --rm -p 127.0.0.1:7860:7860 \
  -e SIMULATOR_ALLOWED_ORIGINS=http://127.0.0.1:5173,http://localhost:5173 verity-evm-simulator
```

To use the simulator in the interface, run the frontend with `VITE_EVM_SIMULATOR_API_URL=http://127.0.0.1:7860 npm run dev`.

### Configuration

The backend reads only environment variables; no `.env` file is loaded automatically.

| Variable | Purpose |
|---|---|
| `APP_ENV` | `local-dev`, `test` or `demo-public` |
| `DATABASE_URL` | SQLite in development; PostgreSQL when published |
| `TRUST_ANCHORS_PATH`, `REGISTRY_DOCUMENT_PATH` | trust anchors and signed registry |
| `IDENTIFICATION_EVIDENCE_ENABLED` | RDAP and DNS evidence in the entity router |
| `EVM_RPC_*`, `EVM_RPC_ALLOWED_HOSTS` | RPC providers for on-chain reads |
| `VITE_EVM_SIMULATOR_API_URL` | simulator URL, read at frontend build time |
| `EVM_SIMULATOR_API_URL`, `EVM_SIMULATOR_TIMEOUT_SECONDS` | simulator the backend calls when an analysis asks for simulation (D-TX-5); empty, the analysis stays static only |

The full list and the defaults are in [`.env.example`](.env.example). The guides for each integration are in [`docs/operations/`](docs/operations/). Secrets, such as the database URL and provider keys, belong in the provider dashboard and never in the repository.

## Tests and quality

| Target | Directory | Commands |
|---|---|---|
| Backend and trust-core | `apps/backend` | `uv run pytest` · `uv run ruff check . ../../packages/trust-core` · `uv run mypy` |
| Backend on real PostgreSQL | root | `bash scripts/test-postgres.sh` |
| Offline Signer | `signer` | `uv run pytest` · `uv run ruff check .` · `uv run mypy` |
| Frontend | `apps/frontend` | `npm run typecheck` · `npm test` · `npm run build` |
| EVM simulator, with real Anvil and no network | root | `docker build --target test -t verity-evm-simulator:test apps/evm-simulator` and `docker run --rm --network none verity-evm-simulator:test` |
| Main service image | root | `bash scripts/smoke-image.sh` |
| Secrets | root | `python3 scripts/scan-secrets.py` and `python3 scripts/scan-secrets.py --history` |

The [`ci.yml`](.github/workflows/ci.yml) workflow runs these targets. This document does not record run results; each run is documented together with the scope that was executed.

## Further documentation

Most linked documents are written in Portuguese.

| Topic | Documents |
|---|---|
| Architecture and decisions | [blueprint](docs/architecture/blueprint.md), [C4](docs/architecture/c4.md), [context map](docs/architecture/context-map.md), [current state](docs/architecture/current-state.md), [ADRs](docs/architecture/decisions/), [decision register](docs/architecture/decision-register.md) |
| Operations | [local development](docs/operations/local-development.md), [entity identification](docs/operations/entity-identification.md), [EVM networks and Sourcify](docs/operations/evm-rpc.md), [registry renewal](docs/operations/registry-renewal.md), [regulatory ETL](docs/operations/regulatory-etl.md), [conversational Lina](docs/operations/lina-conversational.md), [AI summary](docs/operations/lina-ai-summary.md) |
| Deployment | [deployment architecture](docs/architecture/deployment.md), [Render and Neon](docs/delivery/deploy-render.md), [release checklist](docs/delivery/release-checklist.md), [D-10 delivery matrix](docs/delivery/d10-completion-matrix.md) |
| Security and key management | [threat model](docs/security/threat-model.md), [controls](docs/security/security-controls.md), [key management](docs/security/key-management.md), [Offline Signer](signer/README.md), [security lab](lab/README.md) |
| Compliance and licenses | [license audit](docs/compliance/license-audit.md), [CVM/BCB ODbL matrix](docs/compliance/odbl-cvm-bcb-matrix.md), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) |
| EVM simulator | [operations and security](docs/operations/evm-simulator.md), [service README](apps/evm-simulator/README.md) |
| Testing | [test strategy](docs/testing/test-strategy.md) |

## Use of AI in development

- **In development:** some tests, scripts and documents were produced with assistance from an AI coding assistant, always at the author's request and under her review. Technical decisions were approved by her and are recorded in the ADRs and the decision register.
- **In the product:** AI does not decide authenticity, risk or fraud. States, reasons and classifications come from deterministic rules. AI appears only in Lina's optional texts, always labeled.
- **Limit:** AI assistance does not replace independent review.

## License

The repository code is distributed under the [MIT license](LICENSE). Third-party components, such as test vectors, Unicode data, dependencies and the original files of the Lina mascot, follow their own licenses and terms, described in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
