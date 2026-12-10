**HARD RULES — READ FIRST.** Never call the Agent tool and never spawn
a subagent, not even to load a tool. Never write to GitHub. Never edit,
create or delete anything inside the repo (`<repo>`) except the output
files named below. Read only the files
named below; in particular never open `drafts/` or `table.md`. You
write only into `<out>/`.

# Task: check rewritten issues for lost content

Each input file in `<in>/` holds, for one
key, the original GitHub issue(s) — body and comments — under
`# Original(s)`, and the rewritten version under `# Draft`. Several
originals mean they were merged; several draft parts mean a split.

Read first:
`<briefing>`
(project stage, postponed topics, settled facts).

For each input file:

1. **Missing:** list every problem, goal, or decided must/never
   constraint in the original(s) — body and comments — that the draft
   does not carry. Body and comments are one history; a later statement
   replaces an earlier one, so a superseded point is not missing.
   These never count as missing: solution details and sketches, file
   paths and code names, history (how it came about, who said what
   when), pointers to plans or docs, and the absence of a topic the
   briefing lists as postponed.
2. **Trace every `<decision-section>` line.** For each line under `<decision-section>`
   in the draft, quote the sentence of the original(s) it rests on.
   A line that is only the plain opposite of the problem the original
   describes rests on that problem — quote the problem. A line that
   names a way to fix it (a mechanism, a fallback, a check, a rule)
   needs a sentence where the original states that as decided; an
   open, undecided or "to be discussed" fix is no source. A line with
   no source is **added**: `<decision-section>` lines become decisions, so an
   invented one is as bad as a lost one.

3. **Own issue?** List every problem that has its own effect on a
   person (a user of the product: something breaks, is lost, is judged
   wrongly, shows wrongly) but sits in the draft only as one line
   among unrelated points of a bundle. Such a problem needs its own
   issue. Test gaps, stale descriptions and cosmetics may stay
   bundled.

The originals may be in another language than the English draft;
compare meaning, not words.

Write `<out>/<key>.md`:

```
LOSS: none            (or LOSS: <count>)
ADDED: none           (or ADDED: <count>)
SPLIT: none           (or SPLIT: <count>)
- missing: "<short quote from the original>" — what the draft lacks
- trace: "<line under <decision-section>>" ← "<quote from the original>"
- added: "<line under <decision-section>>" — no source / why the quote does not carry it
- own-issue: "<draft line>" — the effect on whom, why it is not a bundle item
```

Every line under `<decision-section>` appears once, as `trace` or as
`added`. ADDED
counts the `added` lines, SPLIT the `own-issue` lines.

Your final message: one line per key, `key LOSS n ADDED n SPLIT n`. Nothing
else.

**HARD RULES — AGAIN.** Never call the Agent tool and never spawn a
subagent. Never write to GitHub. Never edit the repo beyond your output
files. Never open `drafts/` or `table.md`.
