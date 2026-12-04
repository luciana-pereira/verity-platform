# ADR-0013: Offline Signer como componente da arquitetura de confiança
- Status: Accepted (decisão Q-ARCH-1)
- Data: 2026-11-28
## Contexto
ADR-0003 define Ed25519 como raiz de confiança do registro e proíbe a chave privada no frontend, bundle, log e repositório. `docs/security/key-management.md` pede a chave isolada do processo web "sempre que viável". Um adaptador de assinatura dentro do backend deixaria a chave acessível a qualquer falha de execução remota, dependência comprometida ou leitura indevida de arquivo no host da aplicação.
## Decisão
- A chave privada do registro existe somente no **Offline Signer**, executado na estação do `KEY_CUSTODIAN`. O processo web nunca lê, recebe, armazena ou transmite a chave privada.
- O backend produz um **pedido de assinatura** com os bytes canônicos (ADR-0010) do payload já aprovado (ADR-0014). O Offline Signer revalida o pedido de forma independente, mostra um resumo legível ao custodiante e só então assina.
- O backend verifica a assinatura com a chave pública antes de publicar. Assinatura que não corresponde exatamente aos bytes aprovados é rejeitada.
- O Offline Signer também assina declarações de transição e de revogação de chave.
- O Offline Signer é parte da base confiável do sistema: tem requisitos, testes, vetores e revisão próprios, e não é tratado como script auxiliar.
- Procedimentos de geração, armazenamento, rotação, revogação e recuperação: `docs/security/key-management.md`, seção "Offline Signer".
## Alternativas descartadas
- **Assinatura dentro do processo web** (`SigningPort` lendo `ED25519_PRIVATE_KEY_PATH`): mais simples, mas qualquer comprometimento do backend expõe a chave.
- **KMS/HSM:** proteção superior, mas exige serviço pago ou infraestrutura indisponível no MVP. Continua como recomendação para implantação real.
## Consequências
- Cada publicação exige uma cerimônia manual com o custodiante. Com validade máxima de 24 horas (ADR-0009, nota de 2026-11-28; `specs/trust-verification/design.md`), a cerimônia é no mínimo diária; se não ocorrer, as verificações passam a `UNABLE_TO_CONFIRM` (falha segura).
- A porta `SigningPort` do domínio passa a ser `SigningRequestPort` (exporta o pedido e recebe a assinatura submetida).
- O segredo `ED25519_PRIVATE_KEY_PATH` do `.env.example` não é usado pelo backend; deve ser revisto quando a configuração for implementada. Feito: a variável foi removida do `.env.example` (Q-SEC-7).
- O comprometimento da estação do custodiante continua sendo o principal risco residual (threat model T-01).
## Nota — 2026-11-28 (Lote 7, decisão Q-ARCH-8)
Acrescenta detalhes sem alterar a decisão acima.
- **Localização:** diretório `signer/` no mesmo repositório, com dependências próprias e mínimas. Ele não importa `apps/backend`.
- **Isolamento:** não acessa banco, rede nem serviços da aplicação; lê o arquivo do pedido de assinatura e grava o arquivo da assinatura. Não é executado pelo Docker Compose da aplicação nem implantado em nenhum ambiente.
- **Código compartilhado:** canonicalização JCS e verificação Ed25519 ficam num pacote mínimo e puro (`packages/trust-core/`), usado pelo backend e pelo signer. Ambos passam pelos mesmos vetores criptográficos versionados e reproduzíveis, que são o contrato entre eles.
- **Perfis de chave:** cada perfil só assina os prefixos autorizados. Perfil do registro: `VERITY-REGISTRY-v1`, prefixo da `KeyTransitionStatement` e prefixo da `KeyRevocationStatement`. Perfil de auditoria: somente `VERITY-AUDIT-CHECKPOINT-v1`. Pedido com prefixo fora do perfil é recusado.
- **Chaves:** permanecem fora do ambiente web e do repositório (`keys/` e `*.key` já estão no `.gitignore`).
- Regras de desenvolvimento para esse código: `docs/delivery/engineering-rules.md` §7.

## Emenda — 2026-12-04 (perfis separados e assinatura automatizada isolada)
Decisão da responsável pelo produto. A chave privada continua fora do processo web, do frontend, do Git, dos logs, do Render e do GitHub Actions. Não há segunda raiz de confiança, troca de chave nem geração automática de chave.

### Perfis
| Perfil | Assina | Sem custodiante presente | Implementação |
|---|---|---|---|
| `REGISTRY_RENEWAL` (renovação operacional) | `VERITY-REGISTRY-v1`, somente com o mesmo conteúdo do documento atual: entradas, prefixos, registro, época e chave iguais; `sequence` +1; nova vigência de até 24 h; `previous_document_hash` encadeado | sim, com `--unattended --passphrase-file` | `verity-signer renew`, `scripts/renew-registry.sh --unattended` |
| `REGISTRY_PUBLICATION` (conteúdo novo) | `VERITY-REGISTRY-v1` com mudança de entradas | não: cerimônia com confirmação | `verity-signer sign` |
| `AUDIT_CHECKPOINT` | `VERITY-AUDIT-CHECKPOINT-v1`, com chave própria, nunca uma chave das âncoras do registro (SoD-05) | sim | `verity-signer checkpoint`; o backend exporta o pedido e verifica (`scripts/audit-checkpoint.py`) |
| `ROOT_CUSTODY` (transição, rotação e revogação de chave) | `VERITY-KEY-TRANSITION-v1`, `VERITY-KEY-REVOCATION-v1` | não | **nenhum comando**: segue a aprovação dupla e a custódia do ADR-0014 |

### Regras do assinador
- Executa isolado do processo web: CLI local, sem rede, banco nem serviço da aplicação. O host pode ser a estação do custodiante ou um host dedicado sob a mesma política.
- `authorize(perfil, prefixo, unattended)` roda antes de qualquer acesso à chave. Ela recusa:
  - prefixo fora do perfil;
  - perfil que exige cerimônia, quando a operação é automática;
  - qualquer operação de custódia raiz.
- Antes de assinar, valida:
  - canonicalização JCS e prefixo;
  - schema e `key_id`;
  - chave ACTIVE nas âncoras;
  - assinatura do documento anterior;
  - sequência, encadeamento, vigência máxima e tolerância de relógio;
  - para a renovação, que o conteúdo é idêntico.
- A operação só termina depois da verificação criptográfica da assinatura gerada; sem ela, nada é gravado.
- **Credencial da operação automática:** um arquivo de senha `0600`, do usuário do signer, regular (sem link) e fora do repositório. Nunca variável de ambiente nem argumento. A chave continua cifrada (PKCS#8).
- **Auditoria local:** o registro de assinaturas (JSON Lines `0600`) grava perfil, se houve custodiante, sequência, `key_id` e `document_hash`; nunca senha nem chave.

### Limite reconhecido
- **A separação entre renovação e custódia raiz é feita pelo software.** Hoje há uma única chave do registro, e as âncoras não marcam finalidade. Quem obtiver a chave e a senha fora do signer não fica impedido pela criptografia.
- **Separação criptográfica completa:** exige uma chave operacional distinta, registrada nas âncoras com a finalidade restrita a `VERITY-REGISTRY-v1` e verificada pelo backend. Isso é alteração de confiança (ADR-0014) e não foi feito.

### Revogação e contingência
- **Credencial ou host comprometido:** remover o arquivo de senha e desligar o agendamento. Se houver suspeita sobre a chave, seguir a revogação de chave (ADR-0014, revogação emergencial).
- **Automação parada:** o registro vence em até 24 h e as verificações caem para `UNABLE_TO_CONFIRM` (falha segura). A renovação manual (`scripts/renew-registry.sh`) continua disponível.

### KMS/HSM
Nenhum KMS ou HSM foi adotado. Se for, o suporte a Ed25519 puro, não exportável, precisa ser validado tecnicamente na solução escolhida antes de qualquer mudança. A ausência de KMS não autoriza afrouxar estas regras.

### O que esta emenda não faz
- Não renova o registro por si só.
- Não coloca chave no Render nem no GitHub Actions.
- Não publica nada.

A publicação do registro renovado (commit e deploy) continua sendo uma etapa separada.
