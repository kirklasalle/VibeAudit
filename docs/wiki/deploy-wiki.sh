#!/usr/bin/env bash
set -euo pipefail

# Deploys docs/wiki/*.md to the GitHub Wiki repository (VibeAudit.wiki.git).
# NOTE: On a new GitHub repo, initialize the Wiki once in the GitHub Web UI ("Create the first page")
# so GitHub provisions VibeAudit.wiki.git, then run this script.

WIKI_REMOTE="${1:-https://github.com/kirklasalle/VibeAudit.wiki.git}"
WIKI_SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

git clone "$WIKI_REMOTE" "$TMP_DIR"
cp "$WIKI_SRC"/*.md "$TMP_DIR"/

cd "$TMP_DIR"
git add -A
if [ -z "$(git status --porcelain)" ]; then
  echo "Wiki is already up to date."
  exit 0
fi
git commit -m "Sync VibeAudit Wiki from docs/wiki"
git push origin HEAD
echo "Wiki deployed successfully to $WIKI_REMOTE"
