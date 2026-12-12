#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ $# != 1 ]]; then
  printf '%s\n' 'Usage: scripts/package-public.sh OUTPUT_DIRECTORY' >&2
  exit 2
fi
destination="$(realpath -m -- "$1")"
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
version="$(python3 -m wdte --version)"
version="${version#WDTE }"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
name="wdte-$version-portable"
[[ -f wdte/static/index.html ]] || { printf '%s\n' 'Build the dashboard first.' >&2; exit 1; }
mkdir -p -- "$destination"
stage="$(mktemp -d -- "$destination/.wdte-public.XXXXXXXX")"
trap 'rm -rf -- "$stage"' EXIT
root="$stage/$name"
mkdir -p "$root/wdte/static/assets" "$root/scripts"

cp README.md README.pt-BR.md INSTALLATION.md QUICKSTART.md ARCHITECTURE.md API.md \
  CONNECTORS.md CHANGELOG.md ROADMAP.md SECURITY.md CONTRIBUTING.md TESTING.md \
  INTELLIGENCE.md PORTFOLIO.md pyproject.toml .env.example .gitignore "$root/"
if [[ -f LICENSE ]]; then
  cp LICENSE "$root/"
fi
cp scripts/{wdte,install.sh,backup.sh,restore.sh} "$root/scripts/"
cp wdte/*.py wdte/[0-9][0-9][0-9].sql wdte/model.json "$root/wdte/"
cp wdte/static/index.html "$root/wdte/static/"
cp wdte/static/assets/index-*.js wdte/static/assets/index-*.css "$root/wdte/static/assets/"

# Keep the original notices for the frontend dependencies in the compiled build.
dependencies="$(npm --prefix frontend ls --omit=dev --all --parseable | LC_ALL=C sort -u)"
shopt -s nullglob
while IFS= read -r package; do
  [[ "$package" == "$PWD/frontend/node_modules/"* ]] || continue
  licenses=("$package"/LICENSE* "$package"/LICENCE* "$package"/COPYING* "$package"/NOTICE*)
  if (( ${#licenses[@]} == 0 )); then
    # npm omits the upstream MIT license for react-remove-scroll-bar 2.3.8.
    version="$(node -p 'require(process.argv[1]).version' "$package/package.json")"
    licenses=("frontend/licenses/${package#"$PWD/frontend/node_modules/"}@$version.txt")
  fi
  if [[ ! -f "${licenses[0]}" ]]; then
    printf 'Missing license file for %s\n' "${package#"$PWD/frontend/node_modules/"}" >&2
    exit 1
  fi
  for license in "${licenses[@]}"; do
    printf '\n===== %s / %s =====\n\n' "${package#"$PWD/frontend/node_modules/"}" "${license##*/}"
    cat -- "$license"
  done
done <<< "$dependencies" > "$root/THIRD-PARTY-NOTICES.txt"

tar -C "$stage" -czf "$stage/$name.tar.gz" "$name"
(
  cd "$stage"
  sha256sum -- "$name.tar.gz" > SHA256SUMS
  sha256sum -c SHA256SUMS
)
# Hard links publish the completed files without replacing previous artifacts.
ln -- "$stage/$name.tar.gz" "$destination/$name.tar.gz"
if ! ln -- "$stage/SHA256SUMS" "$destination/SHA256SUMS"; then
  rm -- "$destination/$name.tar.gz"
  exit 1
fi
