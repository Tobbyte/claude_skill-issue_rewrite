#!/usr/bin/env bash
# Build dist/issue-rewrite.skill: the skill as a user installs it.
# Leaves out what only the skill's own development needs (evals, memory,
# the git ignore file, caches). Run from anywhere.
set -euo pipefail

name=issue-rewrite
root="$(cd "$(dirname "$0")/.." && pwd)"
out="$root/dist/$name.skill"
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT

mkdir -p "$stage/$name"
for item in SKILL.md README.md references scripts assets; do
  cp -R "$root/$item" "$stage/$name/"
done
rm -f "$stage/$name/scripts/package.sh"
# development notes of this repo, not part of the skill
rm -f "$stage/$name/references/lessons.md"
find "$stage" -name '__pycache__' -type d -prune -exec rm -rf {} +
find "$stage" -name '.pytest_cache' -type d -prune -exec rm -rf {} +
find "$stage" -name '.DS_Store' -delete

mkdir -p "$root/dist"
rm -f "$out"
(cd "$stage" && zip -qr "$out" "$name")
files=$(unzip -Z1 "$out" | grep -vc '/$')
size=$(du -h "$out" | cut -f1 | tr -d ' ')
printf '%s — %s files, %s\n' "${out#"$root/"}" "$files" "$size"
