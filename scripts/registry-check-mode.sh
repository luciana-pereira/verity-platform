#!/usr/bin/env bash
# Decide o modo do monitor do registro (.github/workflows/registry-monitor.yml).
#
# Uso: bash scripts/registry-check-mode.sh <evento> [<branch base do PR>]
# Saída (uma palavra):
#   candidate  PR que altera deploy/registry/registry.json: exige renovação válida e encadeada
#   document   PR sem alteração no registro, ou push: valida o documento e o encadeamento
#   published  schedule ou workflow_dispatch: também compara com a aplicação publicada
#
# Falha segura: se não for possível comparar com a base do PR, o modo é `candidate` (o mais
# estrito). Só lê o Git; não acessa rede nem altera nada.
set -uo pipefail

event="${1:-}"
base_ref="${2:-}"
file="deploy/registry/registry.json"
root="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo candidate; exit 0; }

case "$event" in
  pull_request)
    if [[ -z "$base_ref" ]]; then echo candidate; exit 0; fi
    git -C "$root" diff --quiet "origin/$base_ref...HEAD" -- "$file" 2>/dev/null
    case "$?" in
      0) echo document ;;   # registro igual ao da base: mudança só em script, workflow etc.
      *) echo candidate ;;  # 1 = registro alterado; outro código = comparação impossível
    esac
    ;;
  push) echo document ;;
  schedule | workflow_dispatch) echo published ;;
  *) echo candidate ;;
esac
