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
- Regras de desenvolvimento para esse código: DR-06 (`docs/architecture/c4.md`) e `docs/security/key-management.md`.
