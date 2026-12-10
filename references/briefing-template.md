# Briefing template — project context for every agent

Every drafting, loss-checking and sweep agent reads the project's
briefing. Without it agents flag, as a bug or a loss, what the owner
postponed on purpose, close a postponed topic as "obsolete" because the
code does not have it yet, and invent product facts. Write it in the
setup interview, save it in the project (set `briefing` in
`rewrite.json`), and say in its header when it can be deleted (after
the run).

Sources to read before asking the owner: README / roadmap, CLAUDE.md or
CONTRIBUTING, architecture docs. Then ask only for what they do not
settle: what is postponed on purpose, and what is decided but not
written down.

## Template

```markdown
# Project context for the issue rewrite agents

Read this before drafting or checking any issue. Valid only for this
rewrite; <who deletes it, when>. Sources: <files>, as of <date>.

## Where the project stands

<Team size, maturity (prototype / beta / production), and the next
stages with rough timing. One line per stage — these become the
milestones in rewrite.json, if the project uses them.>

## Deliberately not handled now

Known and postponed on purpose. Do not flag their absence as a bug, a
loss or a risk.

| Topic | Now | Planned for |
|---|---|---|
| <e.g. security audit> | <what is true today> | <stage / open> |

**Rule:** postponed is not done and not irrelevant. An issue about a
postponed topic stays open. Do not close it as obsolete, and do not
raise its urgency, because the topic is not built yet.

## Settled product facts

<Things the owner has decided that issues must not contradict: what the
product is not, who decides what, constraints from law or contracts.
Only decided facts — agents treat them as ground truth.>

## Terms

<Domain words with one-line definitions, so agents write the same word
for the same thing in product terms.>
```

## Notes

- Keep it to one page. Agents read it in every run, and a long briefing
  gets skimmed.
- "Code and docs are the truth about the current state" is the right
  default — but if nothing is set in stone yet, say so: agents then
  report a conflict instead of treating the code as a constraint.
- Anything the owner tells you in the interview that decides how issues
  are judged belongs here, not only in your head: the next session and
  every subagent start cold.
