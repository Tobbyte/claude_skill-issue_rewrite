# Run layout and file formats

What `rw.py` reads and writes. All paths are relative to the run
directory (the folder `init_run.py` created, where `rw.py` and
`rewrite.json` sit).

```
rewrite.json                      config (repo, backup, labels, format rules …)
rw.py, test_rw.py, fixtures/      the tool and its tests — the project's own copy
prompts/{draft,loss,sweep,atoms}.md   templates; `rw.py prompt …` fills them
backup.sha256
index.md                          every open issue, title, labels, run status
batches/<b>/originals/<N>.md      from the backup: body + comments in order
batches/<b>/drafts/<key>.md       key = N, or N-s1, N-s2 for split parts
batches/<b>/loss-input/<key>.md   original(s) + draft title/body only
batches/<b>/loss/<key>.md         the loss agent's report
batches/<b>/table.md              one row per draft key; the owner's `ok`
sweep/…                           final sweep and complete test (optional phases)
review.html                       the owner's comparison page
```

## Draft file

Header lines, `---`, body. Close rows have an empty body. `–` marks an
empty header.

```
Issue: 12                 # or "new" for a split part
Action: rewrite           # rewrite | split | new | close-done | close-obsolete
                          # | duplicate-of | merge-into | to-ideas
Target: –                 # duplicate-of / merge-into: the kept issue;
                          # new: the issue it was split from
Title: Keep edits made offline when the client syncs
Labels: enhancement       # comma-separated
Parent: –
Blocked-by: –
Blocking: –
Relates-to: 14, 15        # existing open issue numbers only
Milestone: –              # idea-only issues: a milestone key, source in Evidence
Reason: one line          # posted publicly as the closing comment for close rows
Evidence: <file:line — what it shows>; …   # never in the body
Flag: –                   # or: verify: <what the code cannot show>
---
## Now
…
## Effect
…
## Done when
- …
```

## Actions

| Action | Meaning | Body |
|---|---|---|
| `rewrite` | still valid; new text in the format | yes |
| `split` | this issue keeps one part; further parts are `<N>-s<k>.md` | yes |
| `new` | a split part: `Issue: new`, `Target: N`, linked *relates to* N | yes |
| `close-done` | the code shows it is done — evidence required | no |
| `close-obsolete` | no longer applies — evidence required; never for a topic the briefing postpones | no |
| `duplicate-of N` | closes this issue as a duplicate; a second draft `N.md` (`rewrite`) carries both originals | no |
| `merge-into N` | same, for a merge; the owner's OK on the row covers both issues | no |
| `to-ideas` | idea-only issue: its text becomes a comment on the Ideas issue, the issue closes as absorbed | free text |

*merge-into / duplicate-of*: the target's draft is written in the same
batch as its sources, even if the target belongs to another batch.

## Table (`table.md`)

```
| applied | key | action | new title | evidence | flag | ok |
```

- `applied`: empty, `✓`, or `✓ #<n>` for a created issue
- `flag`: the draft's `verify`, `loss: n`, `added: n`, `split: n`,
  `stage n` for a set milestone, and the action when it is not `rewrite`
- `ok`: empty, `batch` (an unflagged `rewrite` the owner approved with
  the batch), `yes`, `no`. Only `yes`, or `batch` on an unflagged
  `rewrite`, is applied. An OK covers the action the owner saw; a
  changed action drops it, a changed text does not — reset it by hand

A later batch that redrafts an issue supersedes the earlier row
(`batch_order` in `rewrite.json` decides which is later). An approved
row settles its issue for later batches.

## Loss report (`loss/<key>.md`)

```
LOSS: none            (or LOSS: <count>)
ADDED: none           (or ADDED: <count>)
SPLIT: none           (or SPLIT: <count>)
- missing: "<quote from the original>" — what the draft lacks
- trace: "<Done-when line>" ← "<quote from the original>"
- added: "<Done-when line>" — no source / why the quote does not carry it
- own-issue: "<draft line>" — the effect on whom, why it is not a bundle item
```

Anything but exactly one `LOSS` and one `ADDED` line reads as
unchecked.

## What `apply` does, per row

Approved, unticked rows in the order `rewrite`/`split` → `new` →
closing actions. For each: `drift` must be clean (the live issue still
equals the backup, or the applied draft), `check_format` must pass,
then the `gh` commands run (bodies through `--body-file`, never the
shell), the row is ticked and the table saved. The first failure stops
the run; a rerun skips ticked rows and adds only relations that are
missing. A row held because its merge target is not written yet is
released when a later batch writes the target.

- rewrite/split: title, body, exact label set, milestone if set, then
  missing relations (parent, blocked-by, blocking, *relates to* via
  GraphQL)
- new: create (with project if configured), then relate to the target
- close-done / close-obsolete: comment `Closed: <reason>`, close as
  `completed`
- duplicate-of / merge-into: comment, close with `--duplicate-of`
- to-ideas: comment on the Ideas issue (`From #N: …`), comment on N
  (`Absorbed into the Ideas list (#I).`), close as duplicate of the
  Ideas issue

An issue that is CLOSED in the backup is never touched; the tool
refuses it.
