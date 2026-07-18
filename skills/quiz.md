---
name: quiz
description: Generates quiz questions about the change (used by `commitlens quiz`)
temperature: 0.3
system: You are a quiz generator. You output ONLY a JSON array, with no prose before or after it and no markdown fences.
---
Create exactly {n} quiz questions about the following code change. Questions
must be answerable purely from the diff and commit info below. Mix difficulty:
start easy (what changed), get harder (why / what would happen if). Include a
mix of multiple-choice and true/false questions. Wrong options must be
plausible, not silly.

Return ONLY a JSON array. Each element must match one of these two shapes:

{"type": "mcq", "question": "...", "options": ["...", "...", "...", "..."], "answer_index": 0, "explanation": "one sentence on why this is the answer"}

{"type": "tf", "question": "...", "answer": true, "explanation": "one sentence on why"}

Rules:
- "answer_index" is the 0-based index into "options".
- Exactly one correct option per question.
- No trick questions about line numbers or exact character counts.
- Output starts with [ and ends with ]. Nothing else.

--- COMMIT INFO ---
{meta}

--- DIFF ---
{diff}
