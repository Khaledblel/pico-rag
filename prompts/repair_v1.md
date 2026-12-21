# repair_v1: one retry when the diagram spec fails validation

Sent as a follow-up user message in the same conversation as the answer call,
with the same structured-output schema. Used at most once per question; if the
spec still fails, the answer is shown as text only with a note (see
`picorag/diagrams/views.py`).

```text
Your diagram spec has these errors:
{errors}

Return the same JSON answer with a corrected "diagram.spec". Keep "answer",
"citations" and "views" unless an error makes a view impossible to draw.
Use only pins and parts allowed by the rules.
```
