# Implantação — VERITY

- Status: **planned**. Nenhum ambiente, imagem, compose ou pipeline existe ainda.
- Referências: `docs/architecture/c4.md` (containers CT-01 a CT-07), `docs/architecture/blueprint.md` §10, ADR-0001, ADR-0004, ADR-0005, ADR-0006, `docs/security/key-management.md`, `docs/delivery/release-checklist.md`.

## 1. Ambientes
| Ambiente | Finalidade | Dados | Chave do registro | Anvil | Laboratório |
|---|---|---|---|---|---|
| `local-dev` | Desenvolvimento na máquina do desenvolvedor | Sintéticos | Chave de teste gerada por script explícito | Sim, rede isolada | Projeto separado, só quando autorizado |
| `test` | Execução de testes em CI, efêmero | Sintéticos, criados por fixtures | Chave de teste efêmera por execução | Sim, efêmero | Nunca |
| `demo-public` | URL pública exigida pelo `release-checklist.md` | Sintéticos | Chave de demonstração dedicada, identificada como demo | Somente se acessível apenas pelo backend (Q-ARCH-3) | Nunca |

Não há ambiente de produção. Uma implantação real exigiria ADR próprio com KMS/HSM, PostgreSQL, monitoramento e auditoria independente (`key-management.md`, seção Produção).

## 2. Topologia local (`local-dev`)

```mermaid
flowchart LR
  DEV([Navegador do desenvolvedor])
  subgraph app_net[rede app_net]
    FE[frontend<br/>Vite dev server]
    BE[backend<br/>FastAPI]
  end
  subgraph evm_net[rede evm_net - internal]
    AN[(anvil<br/>31337)]
  end
  subgraph lab_net[rede lab_net - projeto separado]
    LAB[(alvo autorizado<br/>pending)]
  end
  VOL1[(volume: banco SQLite)]
  VOL2[(volume: evidence store)]
  KEY[[arquivo de chave privada<br/>fora do repositório]]

  DEV -->|127.0.0.1| FE
  DEV -->|127.0.0.1| BE
  FE --> BE
  BE --> AN
  BE --- VOL1
  BE --- VOL2
  KEY -.->|somente o Offline Signer lê| SIGNER[Offline Signer CLI]
```

Regras (planned):
- **DP-01:** Docker Compose é ambiente de desenvolvimento (blueprint §10). Portas publicadas apenas em `127.0.0.1`.
- **DP-02:** `anvil` fica em `evm_net` marcada como `internal`, sem porta publicada no host; só o `backend` participa dessa rede.
- **DP-03:** o laboratório roda em projeto Compose separado, com rede própria, sem volumes, banco ou credenciais em comum (FR-LAB-02). Nenhum container da aplicação participa de `lab_net`.
- **DP-04:** o diretório da chave privada não é montado em nenhum container da aplicação (ADR-0013).
- **DP-05:** o `frontend` não recebe variáveis com segredo; somente a URL da API e as chaves públicas fixadas.
- **DP-11 (Lote 7, Q-ARCH-8):** o Offline Signer (`signer/`) não faz parte do Compose da aplicação, não tem imagem de container da aplicação e não é implantado em nenhum ambiente. Ele roda na estação do custodiante, com dependências próprias, sem acesso a rede, banco ou serviços da aplicação. Há duas configurações de uso: perfil de registro (`KEY_CUSTODIAN`) e perfil de auditoria (`AUDIT_CUSTODIAN`), cada uma com seu arquivo de chave fora do repositório.
- **DP-12 (Lote 7, Q-INT-1):** a projeção de incidentes ativos de Trust vive no mesmo banco SQLite da aplicação; seu atraso e suas falhas são monitorados por métricas e alertas do backend (ADR-0017).

## 3. Topologia pública (`demo-public`, futura)

```mermaid
flowchart LR
  U([Usuário na internet])
  subgraph Edge[Borda com TLS]
    STATIC[Web App estático]
    API[API Backend<br/>instância única]
  end
  subgraph Private[Rede privada do host]
    DB[(SQLite em volume persistente)]
    EVS[(Evidence store)]
    AN[(Anvil 31337<br/>opcional)]
  end
  U -->|HTTPS| STATIC
  U -->|HTTPS /api/v1| API
  API --- DB
  API --- EVS
  API -->|somente rede privada| AN
```

- **DP-06:** uma única instância do backend, porque SQLite e o rate limiting local não suportam múltiplas instâncias (ADR-0004, blueprint §10). Atualização (ADR-0018): no ambiente publicado o banco é PostgreSQL; a instância única permanece porque o cache do registro e o rate limit vivem no processo. O guia da publicação no Render está em `docs/delivery/deploy-render.md`.
- **DP-07:** TLS obrigatório; cookies `Secure`; CORS restrito à origem do Web App (blueprint §9).
- **DP-08:** a demo pública não depende de Anvil público (decisão Q-ARCH-3). Simulações ficam no simulador isolado do ADR-0024, chamado pelo backend quando `EVM_SIMULATOR_API_URL` está configurada (D-TX-5); sem simulador disponível, a análise é estática e a simulação retorna `SIMULATION_UNAVAILABLE` com o motivo, com indicação clara na interface.
- **DP-09:** o provedor deve ter plano gratuito, sem serviço pago (restrição do projeto). A escolha fica pendente (Q-ARCH-7).
- **DP-10:** o laboratório nunca é implantado publicamente.

## 4. Segredos e chaves
| Item | `local-dev` | `test` | `demo-public` | Nunca em |
|---|---|---|---|---|
| Chave privada do registro (Ed25519) | Arquivo cifrado na estação do custodiante, usado só pelo Offline Signer | Gerada por execução do teste do signer e descartada | Arquivo cifrado na estação do custodiante; nunca no servidor (ADR-0013) | Git, servidor, imagem, frontend, logs, eventos |
| Chave privada de auditoria (ADR-0012) | Arquivo separado da chave do registro | Efêmera | Separada da chave do registro | Mesmos locais acima |
| `APP_SECRET_KEY` | `.env` local | Variável do CI | Gerenciador de segredos do provedor | Git, logs |
| Chaves públicas e `key_id` | Configuração e artefatos públicos | Fixtures | Artefatos públicos e build do frontend | — |
| Contas Anvil | Padrão do Anvil, descartáveis (`key-management.md`) | Idem | Idem, nunca reaproveitadas | Qualquer rede não local |
| Credenciais do laboratório | Somente no projeto do lab | — | — | Projeto da aplicação |

`.env.example` continua apenas com placeholders. Arquivos locais de ferramentas de desenvolvimento não são lidos pela aplicação nem versionados (D-REPO-1).

## 5. Persistência
| Dado | Armazenamento | Backup | Observação |
|---|---|---|---|
| Agregados, sessões, auditoria | SQLite, um arquivo (ADR-0004; justificativa em `data-model.md` §2) | Cópia consistente do arquivo antes de migration e antes da demo | Sem múltiplos processos escrevendo |
| Evidências | Evidence store em diretório fora da raiz web | Junto com o banco | Endereçado por SHA-256 |
| Registro publicado | Linhas imutáveis no banco e artefato público gerado | Reconstruível a partir do banco | |
| Checkpoints de auditoria | Banco e cópia exportada fora do banco (ADR-0012) | Cópia separada | |

A restauração deve ser documentada e testada antes da demo (blueprint §9).

## 6. Pipeline (CI, planned)
- Lint, typecheck e testes por contexto; testes de arquitetura (DR-01 a DR-05 em `c4.md`).
- Auditoria de dependências e varredura de segredos, bloqueando falhas críticas (blueprint §9).
- Nenhum job do CI acessa rede pública EVM ou o laboratório.
- A escolha de ferramentas é feita na implementação, com justificativa.

## Questões abertas
- **Q-ARCH-3 (decidida quanto ao Anvil):** a demo pública não depende de Anvil público (DP-08). Continua aberta a escolha do provedor gratuito (Q-ARCH-7).
- **Chave privada do registro:** com o ADR-0013, ela nunca vai ao servidor em nenhum ambiente; a linha correspondente da tabela de segredos deve ser lida assim.
- **Implementação futura:** o `.gitignore` ainda não cobre um diretório de dados de runtime (por exemplo `var/`) para banco e evidence store. Ajustar no lote que criar esses diretórios.
