#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
case "${1:-}" in
  "") command -v npm >/dev/null || { printf '%s\n' 'Instale Node.js e npm ou use --prebuilt com a distribuição portátil.' >&2; exit 1; }
      npm --prefix frontend ci --no-audit --no-fund
      npm --prefix frontend run build ;;
  --prebuilt) test -f wdte/static/index.html || { printf '%s\n' 'Arquivos do dashboard pré-compilado ausentes.' >&2; exit 1; } ;;
  *) printf '%s\n' 'Uso: scripts/install.sh [--prebuilt]' >&2; exit 2 ;;
esac
python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else "WDTE requer Python 3.11 ou superior.")'
python3 -m venv --without-pip .venv
if [[ ! -e .env ]]; then
  (umask 077; set -o noclobber; cat .env.example > .env)
fi
scripts/wdte init
printf '\n%s\n' 'Execute scripts/wdte dashboard e abra o endereço informado.'
