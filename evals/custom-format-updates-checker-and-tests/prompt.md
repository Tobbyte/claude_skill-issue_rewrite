---
tags: [issue-rewrite]
max_turns: 25
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

We do not want the Now / Effect / Done when format. Our issues use three sections: ## Problem, ## Proposal, ## Acceptance criteria. The Proposal may name files and code (our engineers want that), and titles may be up to 90 characters. The run folder ./issue_run is already scaffolded. Adjust it so that rw.py check accepts drafts in our format and rejects ones that are missing a section, and keep its test suite green. A sample draft in our format is at issue_run/batches/B1/drafts/2.md. Input files: 2.md
