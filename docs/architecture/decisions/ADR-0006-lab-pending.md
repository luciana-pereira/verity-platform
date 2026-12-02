# ADR-0006: Laboratório próprio e isolado, conforme o edital confirmado do Desafio 10

- Status: Accepted (substitui a decisão original deste ADR)
- Data: 2026-11-28 (decisão original) / 2026-12-01 (revisão)

## Contexto

Decisão original (2026-11-28): o material do desafio descrevia um repositório vulnerável da
organização, cujo link ou pacote não havia sido localizado nem confirmado. A decisão era manter o
laboratório como dependência pendente e não construir alvo substituto sem confirmação formal.

Revisão (2026-12-01): a responsável pelo repositório confirmou o texto oficial do edital do
Desafio 10 (D-10), que diz:

> A equipe deve construir seu próprio laboratório de segurança. Podemos usar aplicação fictícia
> própria ou cópia isolada de aplicação open source. Devemos utilizar dados sintéticos quando
> necessário e declarar isso. É expressamente proibido testar sistemas da GLINA, da plataforma do
> hackathon ou de terceiros.

Isso é a confirmação formal exigida pela decisão original para liberar uma alternativa: não existe
um repositório vulnerável fornecido pela organização para localizar; o enunciado já autoriza
construir o laboratório com alvo próprio.

## Decisão

Encerrar o estado `pending official lab`. O laboratório da VERITY usa como alvo o
**OWASP Juice Shop**, uma aplicação deliberadamente vulnerável de terceiros, mantida pela OWASP,
rodando **somente como imagem oficial fixada por digest** (não por tag), nunca a partir de código
clonado para este repositório. Com isso:

- Não entra código de terceiros no Git nem na imagem da VERITY; o Juice Shop roda no seu próprio
  container, isolado (`docs/architecture/deployment.md`, rede `lab_net`).
- Dados usados no laboratório são sintéticos, e isso é declarado nos achados e nas evidências.
- Continuam proibidos: testar a plataforma da Glina, do hackathon ou de terceiros; qualquer alvo
  fora do Juice Shop isolado localmente; exposição do laboratório fora de `127.0.0.1`.
- O ciclo de achado (`specs/security-lab/design.md` A.5 a A.7) e a separação `LAB`/`SELF` (A.4)
  continuam valendo; `LAB` agora se refere ao Juice Shop isolado, não a um alvo da organização.
- Controles do OWASP ASVS 5.0.0 são usados como catálogo de referência para selecionar o que
  testar, sem alegar conformidade integral (regra já vigente em `30-security`).

## Consequências

- O laboratório deixa de estar bloqueado; passa a ser rastreável por achado, correção e
  regressão, como qualquer outro módulo.
- `docs/domain/security-assurance.md`, `specs/security-lab/design.md` e `docs/security/*`
  continuam valendo; onde mencionarem "laboratório oficial" ou "alvo da organização", leem-se
  como o Juice Shop isolado, atualizado por decisão e não por edição retroativa desses textos.
- Nenhuma alegação de certificação ou conformidade com ASVS; só controles verificados viram
  `implemented`, com teste e evidência (`specs/security-lab/design.md` Parte I).
- Se a organização ainda vier a fornecer um alvo oficial distinto, esta decisão é revista de novo.

## Nota - 2026-12-02 (Edital nº 01/2026, Versão 2, revisada em 30/11/2026)
Acrescenta fundamento normativo sem alterar a decisão acima. O item 4.5, o item 20.2 e o Anexo I (D-10) da **Versão 2** do Edital estabelecem que a Organizadora **não fornece** sistema para os testes de segurança do D-10 e que o laboratório é montado pela própria equipe. Texto adotado:

> A equipe é responsável por montar e executar seu próprio laboratório isolado, utilizando aplicação fictícia própria ou aplicação de treinamento open source. Toda massa de teste será sintética. Nenhum sistema real da GLINA, da Plataforma, de outras equipes ou de terceiros poderá ser testado.

- Não existe laboratório oficial a procurar, solicitar ou aguardar, e a ausência dele não é bloqueio. As menções a "laboratório oficial" e "alvo da organização" no contexto original e nos documentos que citam este ADR são históricas e leem-se como o laboratório da equipe (OWASP Juice Shop por digest, em `lab/`).
- A formulação "somente `127.0.0.1`" deve ser lida segundo `lab/compose.yaml`: a rede é `internal` e **não há porta publicada**; nem o host alcança o alvo.
- Testar qualquer sistema fora desse laboratório é causa de desclassificação (item 18.1, ix).
- A Versão 1 do Edital (19/10/2026) e a revisão de 27/11 não são mais regra vigente.