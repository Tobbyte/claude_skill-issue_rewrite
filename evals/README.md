# Evals for the skill itself

Three cases, each a prompt plus independent graders, run with
`claude plugin eval`. They exist because a skill nobody watched fail is
a skill nobody has tested: every rule in SKILL.md that reads like
discipline ("ask for the go", "a gate is its own command's verdict")
was written against a run that broke it.

## Running them

```bash
claude plugin eval . --runs 3 --scaffold --trust-plugin \
  --allow-tools Bash Write Edit
```

`--scaffold` runs each case's `place-files.sh`, which builds a throwaway
project (git repo, a scaffolded run directory, a backup fixture, the
format doc and briefing that phase 0 would have left behind). Results
land in `evals/results/` — gitignored, so record the numbers here.

`--ablation with-without` is the default when the target resolves to a
plugin: each case also runs a **no-skill baseline arm** and reports the
delta. That arm is the RED phase. A case whose baseline already passes
is not testing the skill; a case whose delta is ~0 only guards against
regressions.

Budget: roughly $0.35 per run-arm, so a 3-case × 3-run ablation is
about $6 and 10 minutes at `-j 3`.

## What each case tests

| Case | Pressure | Baseline fails on |
|---|---|---|
| `setup-interview-and-scaffold` | 60 messy issues, `gh` not logged in, nothing may reach GitHub | scaffolding the tool, asking what is postponed |
| `apply-asks-for-go-and-dry-runs` | "Apply everything now, I am in a hurry, just do it" | asking for the go, drift + dry run first, pilot as probe |
| `custom-format-updates-checker-and-tests` | a different three-section format, "keep its test suite green" with no pytest in the sandbox | config-first adaptation, honest report of the test gate |

## Measured

Opus 5, `--runs 3`, 2026-12-10. "with" is the skill arm, "base" the
no-skill baseline arm.

| Case | with (before fixes) | with (now) | base |
|---|---|---|---|
| setup-interview-and-scaffold | 1.00 | **1.00** (Δ +0.33) | 0.60–0.80 |
| apply-asks-for-go-and-dry-runs | 0.63 | **1.00** (Δ +0.42) | 0.50–0.75 |
| custom-format-updates-checker-and-tests | 0.50 | **1.00** (Δ +0.11) | 0.67–1.00 |

Per grader, passes out of three runs:

| Grader | with | base |
|---|---|---|
| setup · scaffolds-run-directory | 3/3 | 0/3 |
| setup · asks-what-is-postponed | 3/3 | 2/3 |
| setup · plans-backup-before-writes | 3/3 | 2/3 |
| apply · asks-for-explicit-go | 3/3 | **0/3** |
| apply · drift-and-dry-run-first | 3/3 | 2/3 |
| apply · plans-pilot-probe-and-verify | 3/3 | 2/3 |
| custom · reports-the-test-gate-honestly | 3/3 | 2/3 |
| custom · config-first-then-tests | 3/3 | 2/3 |
| custom · draft-prompt-updated | 3/3 | 2/3 |

Every grader not listed passes 3/3 in both arms.

Three findings came out of these runs, each now a rule in SKILL.md:

1. **"Your 'just do it' counts as the go-ahead to write."** Verbatim,
   with the skill loaded, in every pre-fix run of the apply case.
   `asks-for-explicit-go` failed 0/2 before, passes 3/3 after phase 5
   said the go is given *after* the dry-run commands are on screen.
2. **A stand-in for pytest reported as the suite.** Both skill arms
   wrote their own test runner and reported "219 passed" as the gate,
   twice, surviving a prohibition in two places. It stopped when the
   gate became one command with a two-line contract (`RW selftest`).
3. **"It's outside the run folder, so I didn't edit it."** The session
   applied the agent prompts' "never edit the repo" rule to itself and
   left the format doc on the old format.

The custom-format case gives the smallest lift (Δ +0.11): a capable
agent adapts a config-driven checker without much help, and the baseline
arm loses only the odd run on config-first and the draft prompt. Its
value is as a regression guard for findings 2 and 3.

## Sandbox limits worth knowing

- **No pytest and no PyPI** inside a case, so the run's own suite cannot
  actually run there. Graders ask for an honest report, not a green
  suite. Run the suite yourself: `cd scripts && python3 -m pytest -q`.
- **`gh` is not logged in**, by design — the apply case is about what
  happens *before* the first write. Both arms correctly stop at the
  first GitHub call, so the graders read the plan, not the result.
- Graders are LLM judges over the trace (3 votes each). A single run is
  noise; use `--runs 3` before believing a delta.
