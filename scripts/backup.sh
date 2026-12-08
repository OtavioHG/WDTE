#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 1 ]]; then printf '%s\n' 'Uso: scripts/backup.sh ARQUIVO.sqlite' >&2; exit 2; fi
target="$(realpath -m -- "$1")"
exec "$(dirname -- "${BASH_SOURCE[0]}")/wdte" backup "$target"
