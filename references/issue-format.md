# Issue format — the proposed default

Propose this to the owner in the setup interview; every line is
adjustable. It is the format this pipeline was built around and the
one its checker enforces out of the box. If the owner changes it,
read `changing-the-format.md` — the checker and its tests change with
it. The finished version goes into the project's own docs (set
`format_doc` in `rewrite.json`); the agents read that copy, not this
file.

An issue says, compactly, what is wrong now and when it is done. The
solution is worked out when work on the issue starts, against the code
as it is then — never stored in the issue, where it goes stale.

## Format

```
Title: imperative, one line
## Now        – what is the case today, 1–2 sentences, checkable;
                for a bug the steps to reproduce
## Effect     – what this leads to, for whom
## Done when  – observable outcome; decided constraints as
                must/never lines in product terms
Label: at least one of bug / enhancement / tech-debt; more allowed
```

- Body: around 200 words, exactly these three headings in this order.
  The length is a guideline, not a check — a hard limit made drafts
  drop content to pass
- Title: at most 72 characters, no trailing period
- Language: one language for all issues (quoted UI text keeps its own)

*Done when* holds only the plain opposite of the problem in *Now*, or a
constraint that was decided. A fix that is still open is not written
down: the issue names the outcome, not a way to reach it. This matters
because *Done when* becomes a decision source — an invented line is as
harmful as a lost one, and the loss check traces every line to a quote.

## Not in an issue

- The solution, or a sketch of one
- File paths and code identifiers (functions, classes, constants,
  routes) — describe the behaviour in product terms instead
- Pointers to plans, decisions or docs
- How the issue came about (which review, which session, which date)
- Process steps such as "a design comes first"
- References to other issues in the text — those are relations

## Labels

At least one of `bug`, `enhancement`, `tech-debt`; several are fine. A
new label only where it is clear and self-explanatory.

## Current state only

An issue shows its current state. When that changes, the issue is
edited, split or merged — never extended into a history. Comments are
not part of the issue's state: a constraint decided in a comment goes
into *Done when*.

Every problem with its own effect on a person is its own issue,
labelled `bug` when something is broken. Only findings without an
effect of their own (test gaps, stale descriptions, cosmetics) are
bundled in one issue; points that are harmless today, and their
history, are dropped. (A bundle in the original often hides a real bug
as one line among nits — this rule is what surfaced them.)

## Relations

GitHub's native relationships, never a line in the body:

- parent / sub-issue: `gh issue edit N --parent P`, `--add-sub-issue`
- blocked by / blocking: `--add-blocked-by`, `--add-blocking`
- relates to: no `gh` flag; `gh api graphql` with the mutation
  `addRelatesTo(input: {issueId, relatedIssueId})`, both node IDs
- duplicate: `gh issue close N --duplicate-of M`

When a new issue touches an existing one, both are linked with
*relates to*. If it changes the existing one, that issue's body is
re-examined. Never link an issue that the run closes.

Closing: done and obsolete both close as `completed` with a one-line
comment giving the reason. "Not planned" means "won't do" and is not
used for either.

## Ideas (optional)

Ideas have no format. An idea is a pure notion: nothing decided, no
current state described. A current state that could be solved more
elegantly is not an idea but tech-debt or an enhancement. One pinned
issue "Ideas" collects ideas as informal comments; an idea that becomes
concrete gets its own issue in the format, and its comment is edited to
`→ #N`. Without an Ideas issue (`ideas_issue: null`) the `to-ideas`
action does not exist — idea-like issues then stay open in the format.

## Milestones (optional)

If the project has stages, an issue that a stage solves or needs gets
that stage's milestone (`milestones` in `rewrite.json`). An idea that
clearly belongs to a stage is an issue in the format with that
milestone instead of an Ideas comment. What a stage shows to be
obsolete is edited or closed afterwards; no other mechanism marks it.
