# claude_skill-issue_rewrite

A Claude Code skill that rewrites a whole GitHub issue backlog into one
fixed format without losing content: backup, drafting agents, format
and loss checks, a side-by-side review page for the owner, and one
final apply via `gh`.

`SKILL.md` is the entry point; the repo root is the skill directory.

## Install

Symlink the folder into your user skills:

```bash
ln -s /path/to/claude_skill-issue_rewrite ~/.claude/skills/issue-rewrite
```

Requires `gh` ≥ 2.105 (logged in), Python ≥ 3.10 with `pytest`
(`python3 -m pip install pytest`), a git repo for the run, and Claude
Code subagents.

## Layout

```
SKILL.md                 the workflow (phases 0–6)
references/              default format, briefing template, file formats,
                         changing the format
scripts/                 init_run.py (scaffold), rw.py + test_rw.py +
                         fixtures — copied into a project's run directory
assets/prompts/          draft, loss, sweep, atoms prompt templates
evals/                   eval cases for the skill itself, with the
                         baseline numbers in evals/README.md
```

To hand the skill to someone as one file:

```bash
bash scripts/package.sh
```

That writes `dist/issue-rewrite.skill` — a zip of SKILL.md, the
references, scripts and prompts under an `issue-rewrite/` folder, which
unzips straight into `~/.claude/skills/`. The evals and this repo's own
housekeeping stay out of it.

## Tests

```bash
cd scripts && python3 -m pytest -q
```

`pytest` is the only dependency. A run directory gets its own copy of
the suite, and `python3 <run_dir>/rw.py selftest` is the gate: it prints
the suite's verdict, or `suite: not run (pytest is missing …)` and exits
2. `init_run.py` says so too when it scaffolds.

The tool never talks to GitHub in tests; `gh` is faked.

## Using it

Ask Claude to clean up or rewrite your issues. It scaffolds a run
directory in your project (`init_run.py`) that holds its own copy of
the tool, tests and prompts, so another issue format is a local edit of
`check_format` and its tests (`references/changing-the-format.md`).

## License

MIT — see [LICENSE](LICENSE).
