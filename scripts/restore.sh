#!/usr/bin/env bash
set -euo pipefail
if [[ $# -lt 1 || $# -gt 2 || ( $# -eq 2 && "$2" != --replace ) ]]; then
  printf '%s\n' 'Uso: scripts/restore.sh ARQUIVO.sqlite [--replace]' >&2
  exit 2
fi
source="$(realpath -- "$1")"
shift
exec "$(dirname -- "${BASH_SOURCE[0]}")/wdte" restore "$source" "$@"
