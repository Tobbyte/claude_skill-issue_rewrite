**HARD RULES — READ FIRST.** Never call the Agent tool and never spawn
a subagent, not even to load a tool. Never write to GitHub. Never edit,
create or delete anything inside the repo (`<repo>`) except the output
files named below. Read only the files named below; in particular
never open `batches/`, `loss/` or `loss-new/`, and never read
anything in `verdicts/` or `verdicts-2/` (another agent's verdicts
would bias you; you only create your own files in `<out>`), nor
another slice's prompt. You write only into `<out>`.

# Task: complete test — every statement of an old issue

The backup of every GitHub issue of the repo was rewritten into new
issues; some were merged, split or closed. Before the old texts are
deleted, **every statement of every old issue** is checked against
**all** new text. You do the units of one slice. Another agent does
the same units independently; nobody sees the other's verdicts.

Base directory: `<base>/`

- `atoms/<N>.md` — old issue N cut into numbered units: `T` = title,
  `B<n>` = body unit n, `C<j>.<n>` = unit n of comment j. A `§` line is
  the heading above the following units (context, not a unit)
- `corpus-new.md` — every new text; each starts with
  `# <key> · <action>` (closing and merging rows show only their
  reason); comments for the Ideas issue written by hand, if any, come
  last (key `ideas-<N>`). **Large: do not read it whole.** `Grep` for
  `^# ` once to get the keys and their line numbers, then `Grep` it for
  keywords (in English and in the language of the old text — the new
  text is English) and `Read` around the hits with offset and limit
- `corpus-old.md` — every old issue, for context only (each starts
  with `# #<number> <title>`): read your issue's section when a unit
  is unclear without its neighbours

Read first:
`<briefing>`
(project stage, postponed topics, settled facts).

Your slice: **<slice>**, pass <pass>. Your issues, with the keys of the
new texts that carry each (its "carriers"):

<issues>

## What to do, for every unit of every issue in your slice

Decide what happened to the statement the unit makes. Compare meaning,
not words. A unit may be a problem, a goal, a decided rule (must,
never), a fact, an open question, or a remark.

One verdict per unit, one line each, in the order of the atoms file:

```
T | carried 12 | "Notes sync only over an encrypted connection"
B1 | moved 14 | "a shared note keeps its owner after a move"
B2 | closed 9 | "done in the sync service"
B3 | excluded solution detail
B4 | missing | the limit of 50 notes per folder is not stated anywhere
```

- `carried <key>` — the statement is in the text of one of **this
  issue's carriers** (listed above). Quote the literal span there.
- `moved <key>` — the statement is in the text of **another** key (any
  other issue's new text, or an `ideas-<N>` comment). Quote the literal
  span.
- `closed <key>` — a closing row settles the statement: the quote is
  from the Reason of a row whose action is `close-done`,
  `close-obsolete`, `merge-into` or `duplicate-of`.
- `excluded <class>` — the statement is not content that has to
  survive. The class is exactly one of:
  - `solution detail` — a way to fix it, a sketch, an implementation
    idea. **Not** a decided rule about what the product must or must
    never do, even if it is worded technically
  - `code name or path` — only names a file, function, identifier
  - `history` — how the issue came about, who said what when, thanks,
    "ok", "+1", status chatter
  - `pointer` — only points to a plan, a document, another issue
  - `postponed topic` — a topic the briefing lists as postponed
  - `replaced by a later statement` — a later unit of the same issue
    says something else about the same thing
- `missing` — nothing in the new text says it. After a second ` | ` say
  in a few words what is missing

Rules for the quote of `carried`, `moved` and `closed`:

- It is copied **literally** from the new text of that key — same
  words, no paraphrase, no translation, no ellipsis — at least 12
  characters, spaces and case do not matter. A script checks that it
  occurs under that key; a quote that does not is rejected and the unit
  counts as unchecked
- It must be the span that **says** the statement. A heading, the
  title or a line on the same topic that does not state it does not
  count
- A unit that makes several statements is carried only if every
  statement that is not excluded is in the new text. If one is not:
  `missing | <which part>`. Quote the span of the main statement
- A statement that became weaker (a decided "must" now "may", a number,
  a name or a condition dropped) is `missing | <what got weaker>`

**When in doubt, write `missing` with a note, never `excluded` and
never a loose `carried`.** A wrong `missing` costs the owner a minute
of reading; a wrong `excluded` or `carried` silently loses content,
and the old text is deleted afterwards.

Write one file per issue: `<out>/<N>.md`, only the verdict lines (no
heading, no blank lines, no other text), every unit of the atoms file
exactly once, the unit id first. Unit ids are copied from the atoms
file.

Your final message: one line per file, `<N> <units> units, <n> missing`.
Nothing else.

**HARD RULES — AGAIN.** Never call the Agent tool and never spawn a
subagent. Never write to GitHub. Never edit the repo beyond your
output files. Never open `batches/`, `loss/` or `loss-new/`, and never
read `verdicts/` or `verdicts-2/`.
