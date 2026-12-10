#!/usr/bin/env bash
set -eu
S="$(cd "$(dirname "$0")/../.." && pwd)"
git init -q .
mkdir -p docs
python3 "$S/scripts/init_run.py" issue_run --repo acme/notes --backup docs/issues-backup.md >/dev/null
cp "$S/scripts/fixtures/backup.md" docs/issues-backup.md
mkdir -p issue_run/batches/pilot/drafts issue_run/batches/pilot/originals
cp "$(dirname "$0")/files/2.md" issue_run/batches/pilot/drafts/2.md
cp "$(dirname "$0")/files/table.md" issue_run/batches/pilot/table.md
