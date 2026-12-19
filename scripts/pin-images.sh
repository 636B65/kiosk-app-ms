#!/usr/bin/env bash
# A release can be newer than the last version selected for production.
# Update only this project's image entries, regardless of their previous tag.
set -euo pipefail
version=${1:?expected a release version}
overlay=${2:-deploy/overlays/prod/kustomization.yaml}
if [[ ! $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "Expected a release version like 1.2.3" >&2
  exit 1
fi
sed -i -E '/^  - name: ghcr\.io\/636b65\/kiosk-app-ms\// {
  n
  s/^    newTag: .*/    newTag: '"$version"'/
}' "$overlay"
