#!/usr/bin/env bash
set -eu
S="$(cd "$(dirname "$0")/../.." && pwd)"
git init -q .
mkdir -p docs
python3 "$S/scripts/init_run.py" issue_run --repo acme/notes --backup docs/issues-backup.md >/dev/null
cp "$S/scripts/fixtures/backup.md" docs/issues-backup.md
mkdir -p issue_run/batches/B1/drafts
cp "$(dirname "$0")/files/2.md" issue_run/batches/B1/drafts/2.md
# phase 0 of a real run writes these two; the case starts after it
{ echo "# Issue format"; sed -e '1,9d' "$S/references/issue-format.md"; } \
  > docs/issue-format.md
cp "$S/references/briefing-template.md" issue_run/briefing.md
