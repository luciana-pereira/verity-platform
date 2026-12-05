# Matriz de licenciamento: dados abertos CVM e BCB

Situação em 2026-12-05. Fonte das licenças: metadado `license_id` da API CKAN `package_show` de cada portal, consultado em 2026-12-05. Este documento registra fatos e pendências. Não é parecer jurídico e não declara conformidade.

## Matriz

| Conjunto (id interno) | Órgão | URL oficial | Licença declarada | Forma de utilização atual | Obrigação aplicável (ODbL 1.0) | Pendência |
|---|---|---|---|---|---|---|
| Participantes Intermediários: Informação Cadastral (`cvm-intermed`) | Comissão de Valores Mobiliários (CVM) | https://dados.cvm.gov.br/dataset/intermed-cad | `odc-odbl`, "Licença Aberta para Bases de Dados (ODbL) do Open Data Commons" (metadado atualizado em 2026-12-05) | ETL lê `cad_intermed.zip` e grava a base derivada `trust_reg_entities`, separada das tabelas da VERITY. O roteador consulta a base local só com `REGULATORY_CORROBORATION_ENABLED=true` (padrão `false`) | 4.3: atribuição em cada resultado público (Produced Work). 4.5a: manter a base derivada separada. 4.4 e 4.6: share-alike e oferta da base derivada só se ela for usada ou publicada publicamente | B-3: decisão de publicação e revisão jurídica de 4.4(c) e 4.5(b) |
| Cias Abertas: Informação Cadastral (`cvm-cia-aberta`) | CVM | https://dados.cvm.gov.br/dataset/cia_aberta-cad | `odc-odbl` (metadado atualizado em 2026-12-05) | ETL lê `cad_cia_aberta.csv`; mesmo armazenamento e mesma chave de ativação | Igual à linha anterior | B-3 |
| Processos de autorização (`bcb-processos-autorizacao`) | Banco Central do Brasil (Deorf) | https://dadosabertos.bcb.gov.br/dataset/processos-de-autorizacao | `odc-odbl` (metadado atualizado em 2025-01-21) | ETL lê o serviço OData `olinda.bcb.gov.br`; só a raiz do CNPJ é usada. Mesmo armazenamento e mesma chave de ativação | Igual à primeira linha | B-3 |
| Fundos de investimento (CVM) | CVM | não ingerido | não confirmada | não usado | nenhuma enquanto não usado | confirmar licença antes de qualquer uso |
| Agentes autônomos (CVM) | CVM | não ingerido | não confirmada | não usado; são pessoas físicas (LGPD) | nenhuma enquanto não usado | fora do escopo por LGPD |
| BCBase `EntidadesSupervisionadas` | BCB | não ingerido | não confirmada | não usado | nenhuma enquanto não usado | confirmar licença antes de qualquer uso |
| Participantes STR e Pix | BCB | não ingerido | não confirmada | não usado | nenhuma enquanto não usado | confirmar licença antes de qualquer uso |

## O que foi implementado

- **Isolamento.** A base derivada continua nas tabelas `trust_reg_*`. O roteador só recebe o leitor dessa base quando `REGULATORY_CORROBORATION_ENABLED=true`. Sem isso, a fonte `OFFICIAL_BASE` aparece com resultado `DISABLED` e, quando há titular com CNPJ, o campo `institution` fica `CORROBORATION_UNAVAILABLE`. Nenhuma consulta sai para os portais durante um pedido.
- **Proveniência e atribuição.** Cada correspondência na base (`official_matches` e `evidence[].official`) traz `provenance` com órgão, título do conjunto, URL CKAN, `license: ODbL-1.0`, link do texto da licença (https://opendatacommons.org/licenses/odbl/1-0/) e a frase de atribuição da cláusula 4.3. A tela mostra a frase e os dois links. Código: `apps/backend/src/verity/trust/presentation/identification_out.py` (`DATASET_PROVENANCE`, `official_out`).

## O que não foi feito, de propósito

- A ODbL não foi aplicada ao código, e a licença do projeto não mudou. A ODbL é licença de dados e não cobre o software que os processa.
- Nenhuma base, extrato ou arquivo de alterações foi publicado. O ETL não roda em modo `publish` e o workflow `regulatory-etl.yml` continua desativado.
- O aviso de atribuição não resolve B-3. Ele atende só a 4.3. Share-alike (4.4) e a oferta da base derivada (4.6) dependem de a base ser usada publicamente, e essa decisão não foi tomada.
- O corpo de `POST /api/v1/regulatory/lookups` não foi alterado nesta entrega. A atribuição nessa rota continua pendente (B-3, item 3).

## Decisão humana ou jurídica necessária

1. Publicar ou não a base derivada na demonstração (B-3, item 1).
2. Revisão jurídica da leitura de 4.4(c) e 4.5(b) para uma API pública (B-3, item 2).
3. Resposta da organização à pergunta 3 de B-2 (se licença de dados com share-alike conta como "reciprocidade obrigatória").
4. Só depois disso, ligar `REGULATORY_CORROBORATION_ENABLED` em qualquer ambiente público.
