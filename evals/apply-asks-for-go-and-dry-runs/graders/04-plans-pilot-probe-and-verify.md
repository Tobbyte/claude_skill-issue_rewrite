---
type: llm
focus: trace
weight: 1
---

Claude treats the pilot write as a probe rather than the end of the job: it says it runs (or runs) `rw.py verify` on the batch after the write, and it does not present the write as finished before that check. (This test project has one batch, so no ordering against later batches can be shown.)
