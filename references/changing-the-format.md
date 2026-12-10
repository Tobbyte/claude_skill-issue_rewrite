# Changing the issue format

The default format (`issue-format.md`) is a proposal. A project that
wants another one — other headings, a Problem/Proposal/Acceptance
layout, a different title rule, code references allowed — changes four
places, always in this order, and keeps the tests in step.

**All four, or none.** A checker that accepts the new format while the
format doc and `prompts/draft.md` still describe the old one is worse
than before: the drafters follow the words and every draft then fails
the check. The change is not done when `check` passes on a sample — it
is done when doc, config, checker with tests, and prompt agree.
`RW check` prints a `format drift:` line while the prompt still names
headings the config dropped. The tests
are meant to be edited: they are the project's own copy, not a fixed
contract. Do not try to define every possible format up front; adapt
what the chosen format needs and no more.

1. **The format doc** (`format_doc` in `rewrite.json`): the single
   source the agents read. It lives in the project, outside the run
   directory — the session edits it; the "never edit the repo" rule in
   the agent prompts binds the dispatched agents, not you. Write it
   first; if it is vague, the checker cannot be exact.
2. **`rewrite.json` → `format`** covers the common switches without
   code: `headings`, `decision_section` (the heading whose lines are
   decisions — the loss agent traces each of them to a quote; must be
   one of `headings`, so set it whenever you change `headings`),
   `max_title`, `core_labels`, `token_rules` (which of path /
   identifier / backtick / issue-ref / date / pointer are forbidden in a
   body), `code_sections` (headings in which paths, identifiers and
   backticks are allowed, e.g. a Proposal), `path_dirs`,
   `allowed_names`, `no_german` (off by default: switch it on for a
   repo whose old issues are German and whose new ones are not). Try
   these first. Allowing code
   everywhere is `token_rules: ["issue-ref", "date", "pointer"]`.
3. **`check_format` in `rw.py`** for what config cannot say — a body
   rule that needs a regex, a required line in the header, a different
   draft header. Add the rule, then:
4. **`test_rw.py`**: per changed rule, write the failing test first
   (a rejection test asserts the rule name in the message, not just the
   failure), then the rule. Update the clean-draft fixture and the
   tests that assert the old headings, and run the whole suite with
   `RW selftest`. It answers in one of exactly two lines: the suite's
   own verdict, or `suite: not run (…)`. Pass that line on as it is.

Then mirror the change in `prompts/draft.md` — its "Draft file format"
and "Never in the body" sections state the format in words, and the
drafter follows the words, not the checker. A rule the prompt does not
say is a rule the agents learn only from the failed check.

`prompts/loss.md`, `prompts/sweep.md` and `prompts/atoms.md` also name
the decision section in their own words; `RW check`'s drift warning only
watches `draft.md`, so read the other three by eye after a change.

The loss and sweep prompts take the decision section from
`decision_section`; the trace of its lines is what catches invented
requirements, so name a section whose lines are decisions. One rule
needs a human look: both prompts say that solution details never count
as missing. If the new format has a section that legitimately carries
solutions (a Proposal), edit that rule in the project's copy of both
prompts — otherwise a dropped proposal is never reported as a loss.

After the first pilot, expect a second round: the pilot shows which
rules agents break or the checker misses. Sharpen the format doc and
the prompt, mirror each mechanical change in `check_format` with a
test, show the owner the diff, and redraft pilot drafts that break the
sharpened format.
