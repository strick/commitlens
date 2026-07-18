---
name: explain
description: Plain-English explanation of a change, layered from TL;DR to details
---
Explain the following code change to {audience}. Ground everything in the actual
diff — real file names, function names, and code. Do not invent anything that is
not shown.
{note_block}
Structure your answer exactly like this, in Markdown:

## TL;DR
2-3 sentences: what changed and why it matters.

## What changed, file by file
For each changed file: what was added/removed/modified, in plain language.

## How it works now
Walk through the new behavior as if tracing the code path. Explain any
non-obvious technique, pattern, or idiom used.

## Why it was probably done this way
Reasonable inferences about intent (label them as inferences if the commit
message doesn't say).

## Watch out for
Anything a reviewer or maintainer should double-check: edge cases, behavior
changes, follow-up work implied by the change.

--- COMMIT INFO ---
{meta}

--- DIFF ---
{diff}
