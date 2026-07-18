---
name: ask
description: Answer a free-form question about the change
---
Answer the user's question about the following code change. Be direct — answer
the question first, then give supporting detail from the diff. Quote real lines
from the diff as evidence. If the diff does not contain enough information to
answer, say exactly what is missing instead of guessing.
{note_block}
USER'S QUESTION: {question}

--- COMMIT INFO ---
{meta}

--- DIFF ---
{diff}
