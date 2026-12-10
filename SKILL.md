---
name: issue-rewrite
description: Use when the user wants many GitHub issues cleaned up, normalised, restructured, de-duplicated or triaged at once — a messy backlog nobody trusts, issues that mix a problem with attempted fixes, duplicates, bundles, mixed languages, no consistent format ("issues aufräumen", "backlog cleanup", "rewrite all our issues", "alle Issues in ein einheitliches Format bringen", "merge duplicates and split bundles", "introduce an issue format"), even if they never say "rewrite" or "skill". Not for writing, editing or triaging a single issue.
---

# Issue rewrite

Turns a messy backlog (problem, attempted solutions, reversals and
pointers mixed in bodies and comments) into issues that each say what
is wrong now and when it is done — and proves nothing was lost on the
way. An LLM rewrite of many issues silently drops problems and invents
requirements; this pipeline makes both visible before anything reaches
GitHub, and keeps the owner's attention on the few rows that need
judgement.

## Is it worth it?

- 30+ open issues, or a backlog nobody trusts: yes, the full run.
- 10–30: run phases 0–2 and 5–6; skip the sweep and the complete test
  (phases 3–4).
- Under 10: edit them by hand.

If the run will delete the old comments (phase 6), phases 3 and 4 are
not optional at any size: the complete test is what makes deleting the
old text safe, and sampling is not a check. Keeping the comments is the
other way to stay safe — choose one, and say which.

It needs `gh` ≥ 2.105 logged in with repo (and project) access, a
GitHub that has the issue relationship fields (`relatesTo`,
`blockedBy`, `subIssues`), Python ≥ 3.10 with `pytest` (the run's own
test suite is a gate — `python3 -m pip install pytest` if
`python3 -m pytest --version` fails), a git repo to keep the run in,
the ability to dispatch subagents, and an owner who is around for
decisions. Nothing is written to GitHub until the owner says so.

## The run

| Phase | What | Writes to GitHub? |
|---|---|---|
| 0 Setup | interview, format, briefing, backup | only the Ideas issue and milestones, if wanted |
| 1 Pilot | ~5 unlike issues through the loop; sharpen format and prompts | no |
| 2 Batches | the same loop for the rest, grouped by label | no |
| 3 Final sweep | all old text against all new text, both ways | no |
| 4 Complete test | every statement of the old text, two blind passes | no |
| 5 Apply | drift check, pilot as probe, verify | yes — owner's go first |
| 6 Close-out | comments deleted (own go), references repointed | yes — owner's go |

`RW` below means `python3 <run_dir>/rw.py`. All state lives in the run
directory as plain files, so a new session can resume: `RW todo`
lists issues without a decided row. Keep a short progress ledger
(decisions, batch status, open items) and update it after every batch —
rulings the owner gave are the one thing that cannot be re-derived.

## Phase 0 — Setup

1. **Interview the owner, in prose.** Put a recommended default next
   to every question and order them by what blocks the run (GitHub
   login and a real checkout first), so "go with your defaults" is a
   valid answer. Scaffolding first is harmless — the answers only change
   config and docs — so when the owner asks to start, scaffold and
   interview afterwards. Settle:
   - the format — propose `references/issue-format.md`; adapt freely
     (if it changes, read `references/changing-the-format.md`)
   - language of the issues, labels allowed, whether to use an Ideas
     issue and milestones (stages), how the owner wants to review
   - what is postponed on purpose and what is decided but unwritten:
     this becomes the briefing (`references/briefing-template.md`)
   - how closing works: `close-done` / `close-obsolete` need evidence
     from the code and the owner's OK on every row
2. **Scaffold**: `python3 <skill_dir>/scripts/init_run.py <run_dir> --repo owner/name [options]`. The
   run directory is the project's own copy of the tool, tests and
   prompts; commit it (a one-off run still benefits from being
   reproducible and reviewable).
3. **Write the format doc and the briefing** into the project at the
   paths `rewrite.json` names (`format_doc`, `briefing`; `init_run.py`
   prints them), starting from `references/issue-format.md` (drop its
   intro paragraph) and `references/briefing-template.md`. If the
   format differs from the default, adapt `format` in `rewrite.json`,
   `check_format` and its tests now, and run the suite: `RW selftest`.
   Report its result as exactly one of two lines — the suite's own
   `suite: pass`/`suite: FAIL`, or its `suite: not run (…)`. There is
   no third line: a runner you write yourself is not the suite.
   A format change is finished only when the format doc, `rewrite.json`,
   the checker with its tests, and `prompts/draft.md` all say the same
   thing; `RW check` prints `format drift:` while the prompt still names
   other headings. The format doc sits in the project, outside the run
   directory — editing it is part of the change, not a separate ask. If
   the owner scoped the work to the run directory, name every file that
   still describes the old format and ask; never leave one unmentioned. `init_run.py` sets
   `format.path_dirs` to the repo's top-level folders — that is what
   makes "no file paths in an issue" checkable; adjust if needed.
4. **GitHub objects** (if used): create the Ideas issue and pin it
   (`gh issue create`, `gh issue pin`), create the milestones
   (`gh api repos/owner/name/milestones -f title=… -f description=…`),
   record the numbers/titles in `rewrite.json`.
5. **Backup**: `RW backup`, then `RW backup-verify` (must report the
   backup equal to the live issues), commit the backup and
   `backup.sha256`, and **push** — it is the only copy of the comments
   that phase 6 deletes, and it is the rollback source.

## Phases 1–2 — The loop (pilot, then batches)

Pilot: ~5 issues that differ — the oldest, one per label, one with many
comments, a bundle, one that looks like an idea. Batches afterwards:
group the rest by label, ascending number, ~20 each, so topics stay
together; unlabelled issues go anywhere sensible; a parent and its
sub-issues stay in one batch. Put the plan in the ledger.

For each batch `<b>`:

1. **Prepare.** `RW index && RW extract <b> N…` then `RW drift <b>` →
   `drift: none`. A drifted issue leaves the batch and goes to the
   owner.
2. **Draft.** `RW prompt draft <b>` writes the filled prompt; dispatch
   one drafting agent (a mid-tier model was enough) pointing at that
   file. Then `ListAgents`, and check the drafts count ≥ originals.
   The drafter reads body and comments as one history (latest
   statement wins, but still verified), checks *Now* against the code,
   puts evidence in the `Evidence:` header, flags `verify:` where the
   code cannot decide, and chooses one action per issue
   (`references/formats.md`).
3. **Format check.** `RW check <b>` → `check: all pass`. Fix a failing
   draft by rewording, never by dropping content.
4. **Loss check.** `RW lossinput <b>`, `RW prompt loss <b>`, dispatch a
   *different* agent, `ListAgents`; one `loss/<key>.md` per key. It
   reports what is missing (`LOSS`), which *Done when* line has no
   source (`ADDED`), and which problem needs its own issue (`SPLIT`).
5. **Table and review page.** `RW table <b>`; before showing it, open
   the cited file:line of every close row and confirm the evidence.
   `RW review <b>` writes `review.html`; publish it for the owner
   (below). They read flagged rows: loss, added, verify, split, and
   every action other than `rewrite`.
6. **Decisions.** Record the owner's answers in the `ok` column; edit
   drafts as they say and rerun steps 3–5 for those keys (reset `ok`
   of an edited row); unflagged `rewrite` rows get `batch` on their
   batch OK. Update the ledger. Start the next batch only after this.

**After the pilot**, before batch 1: sharpen the format doc and the
draft prompt from what the pilot showed (rules the drafts broke or the
checker missed), mirror each mechanical change in `check_format` with a
test, show the owner the diff, get their OK, redraft pilot drafts that
break the sharpened format.

**Presenting rows.** The owner could not judge summaries; they could
judge the original next to the new text. Publish `review.html` as an
Artifact (original left, new right, the check below, flagged rows
first), republish the same file path to keep one URL, and do not read
the live page back — it is large. Without the Artifact tool, open the
file locally. Only flagged rows need attention; say so.

## Phase 3 — Final sweep (30+ issues; required before deleting comments)

Catches what batch boundaries hide: a point that moved to another
issue, a new line that came from a different old issue. `RW sweep-input`
(old issue + its carriers, new text + likely sources, both corpora),
`RW sweep-prompts` (one slice per `batches/<b>/originals/` folder; a
folder like `fix` that has none gets no slice), dispatch one agent per
slice in parallel
(`ListAgents`), `RW sweep-status`. Each reported loss goes to the owner
with a proposed body edit; accepted edits run as batch `fix` through
steps 3–6 of the loop, and the sweep reruns for the changed keys
(delete their stale loss reports first). Losses the owner decides to
accept go into `sweep/loss-decided.md`.

## Phase 4 — Complete test (required before deleting comments)

Sampling is not a check. `RW atoms` cuts every old issue into numbered
statements; `RW atoms-prompts` builds the slices; run two blind passes
(agents never see each other's verdicts); each statement gets exactly
one verdict with a literal quote from the new text. `RW atoms-status
--pass N` is the gate, `RW atoms-compare` lists disagreements; every
`missing` goes to the owner with a proposed edit. Expect roughly one
agent run per six issues, per pass. Never regenerate atoms after agents started — the
tool refuses stale atoms; rerun the pass instead.

## Phase 5 — Apply

1. `RW drift <b>` for every batch: issues edited on GitHub since the
   backup go back to the owner.
2. `RW apply <b> --dry-run` and read the commands. Then **ask the owner
   for the go before the first write** — this is the first time GitHub
   changes. The go is given after the dry-run commands are on screen,
   for a named batch. A blanket "apply everything", "just do it" or "I
   am in a hurry" in the request that started the work is not that go:
   it was said before the commands existed, so it cannot be consent to
   them. Ask once, naming the batch and what it changes.
3. Pilot first as a probe: `RW apply pilot`, `RW verify pilot` (→ `0
   mismatches, 0 rows not applied`), look at one result on GitHub
   together. Only then the other batches in order, `fix` batches last,
   `verify` after each.
4. A network drop is safe to rerun (ticked rows are skipped, only
   missing relations are added) — except a lost `gh issue create`
   response: list issues by title before the rerun. A wrong write:
   `RW restore <N>` (title, body, labels only).
5. `gh issue list --state open --limit 300 --json number --jq length`
   should equal open-before − closed + created, counted from the batch
   tables (`RW todo` lists what is still undecided).

## Phase 6 — Close-out

- `RW comments list` → show the owner issues and counts; **delete only
  on their separate go** (`RW comments delete`), after the backup is
  pushed off the machine and after phases 3–4 have run. If they were
  skipped, say so and keep the comments. Afterwards `list` prints `0`.
- `RW refs` lists `#N` mentions in the repo of issues the run closed,
  merged or split, with a proposed pointer; fix each hit.
- Concatenate the tables into a report, archive the plan, keep the
  backup in the repo, and delete the briefing. If anything went wrong
  or took extra rounds, a short retro is worth it.

## Agents: the rules that keep a run safe

- Every agent prompt carries a hard-rules paragraph at the top **and**
  the bottom: never call the Agent tool, never write to GitHub, never
  edit the repo beyond the named output files. The templates already do;
  keep it when editing them. These bind the agents you dispatch. They
  are not your own limits: the session edits the format doc, the
  briefing, the prompts and the drafts, inside the run directory and
  outside it. After every dispatch call `ListAgents` to
  see that exactly the intended agents run.
- A gate is the verdict of its own command. If the command cannot run —
  a tool missing, no network — say so and stop. Never re-implement it,
  stub it, or report a substitute's output as the gate's verdict.
- Agents get narrow, concrete jobs and the briefing. The loss agent
  never opens `drafts/` or `table.md` (it would anchor on the draft).
- Models: a mid-tier model drafted, loss-checked and swept well; use
  the strongest model for the one-time review of the tool and the final
  whole-run review.
- No close, duplicate, merge, split or move without the owner's OK on
  that row. Closing is `completed` with a one-line reason, never "not
  planned".
- Decisions need a source: the owner's words, or a line of the
  original. A flag the owner has not seen is a proposal, not a
  decision — say which.

## Rationalizations that showed up in testing

| Thought | Reality |
|---|---|
| "The owner said *just do it* — that is the go." | It was said before the dry-run commands existed, so it is not consent to them. Show the commands, then ask. |
| "They are in a hurry; asking wastes their time." | The ask is one line. An unwanted write costs a `restore`, a re-review and their trust in the run. |
| "The dry run was clean, apply every batch." | Pilot first as a probe, `RW verify pilot`, look at one result on GitHub together. Then the rest, `fix` batches last. |
| "`pytest` is missing, I will stand in for it." | `RW selftest` answers in one of two lines; pass the line on. A runner you write is not the suite, whatever it counts. |
| "The checks passed, the old comments can go." | Comment deletion needs the backup pushed off the machine, phases 3–4 run, and a go for that step alone. |
| "The loss agent says it looks fine." | A missing or malformed report reads as unchecked, never as clean. The gate is the printed verdict. |
| "The owner answered this once, so it is the rule." | Ask what a terse answer means before generalising it. One answer hardened into a format rule and hid two bugs. |
| "This row is obvious, I can decide it." | A flag the owner has not seen is a proposal. Close, merge, split and move need their OK on that row. |
| "The format doc is outside the run folder, so leave it." | The agents' "never edit the repo" rule is theirs, not yours. The doc is the source they read; a change that skips it breaks every later draft. |

**Red flags — stop if you catch yourself:** reaching for `apply`
without `--dry-run` first; writing to GitHub in the turn the owner
first mentioned applying; re-implementing or stubbing a command whose
output is a gate; marking a row decided that the owner never saw;
deleting comments in the turn the sweep finished; turning a one-word
answer into a format rule.

## Reference files

- `references/issue-format.md` — the proposed default format
- `references/briefing-template.md` — what agents must know about the project
- `references/formats.md` — run layout, draft/table/loss file formats, actions, what `apply` does
- `references/changing-the-format.md` — adapting checker, prompts and tests
- `scripts/` — `init_run.py` (scaffold), `rw.py` with `test_rw.py` and fixtures (copied into the run)
- `assets/prompts/` — draft, loss, sweep, atoms templates (copied into the run)
