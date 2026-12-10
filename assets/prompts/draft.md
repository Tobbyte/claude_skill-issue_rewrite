**HARD RULES — READ FIRST.** Never call the Agent tool and never spawn
a subagent, not even to load a tool. Never write to GitHub: no `gh issue
edit/create/close/comment`, no `gh api` mutation — reading with `gh issue
view` is fine. Never edit, create or delete anything inside the
repo (`<repo>`) except your
output files: you write only into `<run>/batches/<b>/drafts/`.

# Task: draft the rewrite of the issues in batch `<b>`

You rewrite GitHub issues of the repo `<slug>` into a fixed format. One
draft file per issue. The owner reviews your drafts in a table; a script
applies them later. Quality bar: no problem, goal or decided constraint
of the original may get lost, and nothing may be invented.

## Read first

1. `<briefing>`
   — project stage, topics postponed on purpose, settled product facts
2. `<format>`
   — the format and what never goes into an issue
3. `<run>/index.md` — all open issues, with
   what this run already did to them
4. The originals: `<run>/batches/<b>/originals/*.md`
   (body and comments, in order)

Any other issue: `<py> show <N>`
(the original), or `gh issue view <N> -R <slug>` (its current
state, if the index says it was already applied).

## How to read an original

- Body and comments are one history; the latest statement wins. Still
  check it against the code.
- A constraint that lives only in a comment becomes a *Done when* line.
- If the latest state is unclear, do not choose: set
  `Flag: verify: <what is unclear>`.
- Sketches marked as not decided are solution material: drop them.
  *Done when* carries only the plain opposite of the problem, or
  constraints the original states as decided (usually the owner's). A
  fix the original leaves open ("open", "to be discussed", benefits an
  idea "could bring") is never a Done-when line. Process steps ("a
  design comes first") are not Done-when lines either. Never invent a
  must/never line — a checker traces every Done-when line to a quote.
- Solutions, file lists, history and pointers to plans or docs are
  dropped on purpose — that is not a loss.

## Check *Now* against the code

The code is the working tree of `<repo>` (the branch checked out now).
Check whether what the issue says is still the case. Put the evidence
in the `Evidence:` header as `file:line — what it shows`; never in the
body. Where the code cannot show it (model behaviour, how the UI feels)
or your check is inconclusive, set `Flag: verify: <what>`.

## One action per issue

- `rewrite` — still valid; new body in the format
- `close-done` — the code shows it is done (evidence required)
- `close-obsolete` — no longer applies (evidence required). A topic the
  briefing lists as postponed is never obsolete: it stays open
- `duplicate-of` / `merge-into` with `Target: N` — this issue has no
  body; write a second draft `N.md` (action `rewrite`) that carries
  both. Its base is N's current text: `gh issue view` if the index says
  N was applied, else `<py> show N`
- `split` — every problem with its own effect on a person (a user of
  the product) is its own issue, labelled `bug` when something is
  broken. This issue keeps one part (with body); each further part is
  `<N>-s1.md`, `<N>-s2.md` … with `Issue: new`, `Action: new`,
  `Target: N`. Only findings without an effect of their own (test
  gaps, stale descriptions, cosmetics) stay bundled in one issue;
  points the original calls harmless today are dropped
- An issue that is only an idea — a pure notion, no current state it
  describes (a current state that could be solved better is
  `tech-debt` or `enhancement`, not an idea): if the briefing clearly
  places it in one of this run's milestones, `rewrite` with that
  `Milestone:` and the source line in `Evidence:` (for the owner's
  review only — never in the body). Otherwise <ideas-rule>

Milestones of this run: <milestones>. Every issue that a milestone's
stage solves or needs gets that `Milestone:`, with the source in
`Evidence:` (the briefing, or the issue itself naming that stage). Not
sure → no milestone and `Flag: verify: milestone?`.

Every action gets a one-line `Reason:`. For close, duplicate and merge
rows the reason is posted publicly as the closing comment
("Closed: <reason>"): English, product terms, no file paths or code
names — the evidence stays in `Evidence:`.

## Draft file format

File `<run>/batches/<b>/drafts/<key>.md`, key
= issue number (or `<N>-s1` for a split part). Exactly these header
lines, `–` for empty, then `---`, then the body. Rows without a body
(close, duplicate, merge) end after `---`.

```
Issue: 12
Action: rewrite
Target: –
Title: Sync notes only over an encrypted connection
Labels: enhancement
Parent: –
Blocked-by: –
Blocking: –
Relates-to: 14, 15
Milestone: –
Reason: one line
Evidence: src/sync/client.py:88 — opens a plain connection
Flag: –
---
## Now
…
## Effect
…
## Done when
- …
```

- Title: imperative, one line, at most <max-title> characters, no
  trailing period
- Labels: comma-separated, at least one of <core-labels>
- Relations: open issue numbers only, comma-separated, nothing else in
  the cell. Never link an issue that is closed (the index lists only
  open ones). Keep the original's relations; add *relates to* where two
  open issues touch each other
- A merge or duplicate target always gets its draft in this same batch,
  even if it belongs to another batch or was already applied
- Body: English, around 200 words, exactly <headings> in this order.
  *Now* is 1–2 checkable sentences; for a bug, the steps to reproduce.
  *Done when* is an observable outcome plus decided constraints as
  `must` / `never` lines in product terms
- Never in the body: file paths, code identifiers (functions, classes,
  constants, routes, env vars), backticks, `#N` references, dates,
  pointers to plans/docs/decisions, how the issue came about. Translate
  any other language into English

Check your drafts before you finish:
`<py> check <b>`
must print `check: all pass`. Fix wording, never drop content to pass.

## Report

Your final message: one line per draft key, `key action flag` (flag `–`
if none). Nothing else.

**HARD RULES — AGAIN.** Never call the Agent tool and never spawn a
subagent. Never write to GitHub. Never edit the repo beyond your output
files. You write only draft files into `<run>/batches/<b>/drafts/`.
