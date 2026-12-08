#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ $# -gt 1 ]]; then printf '%s\n' 'Uso: scripts/package.sh [DIRETÓRIO]' >&2; exit 2; fi
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
destination="$(realpath -m -- "${1:-backups}")"
git diff --quiet
git diff --cached --quiet
if [[ ! -f wdte/static/index.html ]]; then
  printf '%s\n' 'Compile o dashboard antes de empacotar.' >&2
  exit 1
fi
mkdir -p -- "$destination"
artifacts=(wdte-2.0-portatil.tar.gz wdte-2.0.bundle wdte-evidencias.sqlite SHA256SUMS)
for artifact in "${artifacts[@]}"; do
  if [[ -e "$destination/$artifact" ]]; then
    printf 'Artefato já existe: %s\n' "$destination/$artifact" >&2
    exit 1
  fi
done
stage="$(mktemp -d -- "$destination/.wdte-pack.XXXXXX")"
trap 'rm -rf -- "$stage"' EXIT
mkdir "$stage/source"
git archive --format=tar --prefix=wdte-2.0/ HEAD | tar -xf - -C "$stage/source"
mkdir -p "$stage/source/wdte-2.0/wdte/static" "$stage/source/wdte-2.0/data"
cp -a wdte/static/. "$stage/source/wdte-2.0/wdte/static/"
scripts/wdte backup "$stage/wdte-evidencias.sqlite"
cp "$stage/wdte-evidencias.sqlite" "$stage/source/wdte-2.0/data/wdte.sqlite"
git bundle create "$stage/wdte-2.0.bundle" --all
git bundle verify "$stage/wdte-2.0.bundle"
tar -C "$stage/source" -czf "$stage/wdte-2.0-portatil.tar.gz" wdte-2.0
(
  cd "$stage"
  sha256sum -- "${artifacts[@]:0:3}" > SHA256SUMS
  sha256sum -c SHA256SUMS
)
for artifact in "${artifacts[@]}"; do
  ln -- "$stage/$artifact" "$destination/$artifact"
done
printf '%s\n' "$destination"
