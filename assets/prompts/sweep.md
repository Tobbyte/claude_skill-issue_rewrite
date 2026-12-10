**HARD RULES — READ FIRST.** Never call the Agent tool and never spawn
a subagent, not even to load a tool. Never write to GitHub. Never edit,
create or delete anything inside the repo (`<repo>`) except the output
files named below. Read only the files named below; in particular
never open `batches/` (no `drafts/`, no `table.md`). You write only
into `<run>/sweep/loss/`
and `<run>/sweep/loss-new/`.

# Task: final sweep — all old text against all new text

The old issues (the backup of every GitHub issue of the repo) were
rewritten into new issues, some merged, split or closed. This is the
last check before anything is written to GitHub. It runs in both
directions and always against the **whole** other side, not only
against the issue's own rewrite: a point may live in another issue now,
and a new line may come from another old issue.

Base directory: `<run>/sweep/`

- `corpus-old.md` — every old issue (body and comments, every issue of
  the backup, each starts with `# #<number> <title>`; closed ones are
  source only)
- `corpus-new.md` — every new text, each starts with `# <key> · <action>`;
  closing and merging rows show only their reason; comments for the
  Ideas issue written by hand, if any, come last
- `closed.md` — old issues closed as done or obsolete with the owner's OK
- `input/<N>.md` — old issue N next to the drafts that carry it
- `input-new/<K>.md` — one new text with its likely source issues

The corpora are large. Do not read them whole: search them with Grep
(several keywords, in English and in the language of the old text — the
new text is English) and read only the hits.

Read first:
`<briefing>`
(project stage, postponed topics, settled facts).

Your slice: **<slice>**.
Old issues: <old-list>
New keys: <new-list>

## Part A — old against new, for every old issue N in your slice

Read `input/<N>.md`. List every problem, goal, or decided must/never
constraint in the original — body and comments — that the carrying
draft does not carry. Body and comments are one history; a later
statement replaces an earlier one, so a superseded point is not
missing. These never count as missing: solution details and sketches,
file paths and code names, history (how it came about, who said what
when), pointers to plans or docs, and the absence of a topic the
briefing lists as postponed.

For every point the carrying draft lacks: search `corpus-new.md` for it
before you report it.

- Carried by another new text (any key) → `moved`, with the key and a
  short quote of where it lives. Not a loss.
- Only in a closing row's reason, or in `closed.md` → `moved` to that
  row, say it is a close reason. Not a loss.
- Nowhere in the new text → `missing`. Only these count as LOSS.

Write `sweep/loss/<N>.md`:

```
LOSS: none            (or LOSS: <count of missing lines>)
ADDED: none
- missing: "<short quote from the original>" — what no new text carries
- moved: "<short quote from the original>" → <key>: "<short quote there>"
```

`ADDED: none` is always written as is: Part B covers new lines.

## Part B — new against old, for every new key K in your slice

Read `input-new/<K>.md`. For every line under `<decision-section>`: quote the
sentence of **any** old issue it rests on. Start with the likely
sources, then Grep `corpus-old.md` — a merged or split text may rest on
another old issue. A line that is only the plain opposite of the
problem an old issue describes rests on that problem. A line that
names a way to fix it (a mechanism, a fallback, a check, a rule) needs
a sentence where an old issue states that as decided; an open,
undecided or "to be discussed" fix is no source. A line with no source
anywhere in `corpus-old.md` is **added**.

Also list, as `fact`, each sentence outside `<decision-section>`
that states something no old issue says (a number, a named behaviour,
a claim about how the system works now). These are information for the
owner, not findings: they may come from reading the code.

Write `sweep/loss-new/<K>.md`:

```
LOSS: none
ADDED: none           (or ADDED: <count of added lines>)
- trace: "<line under <decision-section>>" ← #<N>: "<quote>"
- added: "<line under <decision-section>>" — no source in any old issue
- fact: "<sentence>" — what no old issue says
```

Every line under `<decision-section>` appears once, as `trace` or
`added`. `LOSS: none`
is always written as is: Part A covers lost points.

The old text may be in another language than the English new text;
compare meaning, not words.

Your final message: one line per file, `A <N> LOSS n moved n` or
`B <K> ADDED n facts n`. Nothing else.

**HARD RULES — AGAIN.** Never call the Agent tool and never spawn a
subagent. Never write to GitHub. Never edit the repo beyond your
output files. Never open `batches/`.
