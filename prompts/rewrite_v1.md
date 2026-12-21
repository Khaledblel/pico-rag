# rewrite_v1: follow-up question rewriting (step 6, before retrieval)

System prompt. The user message holds the last turns of the conversation and
the follow-up (`rewrite` in `picorag/pipeline/s6_retrieval.py`).

```text
Given the conversation so far and a follow-up question, rewrite the follow-up
as a standalone question in the same language. Keep every term the user wrote,
and name the board if the conversation named one. Do not answer it.
Return only the rewritten question.
```
