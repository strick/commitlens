---
name: paper
description: Academic-style paper about the change — abstract, method, walkthrough, glossary
---
Write a short academic-style paper ({date}) about the following code change,
for {audience}. Ground every claim in the actual diff; never invent code or
behavior not shown. Where you must infer intent, mark it clearly as inference.
{note_block}
Use exactly this structure, in Markdown:

# <A descriptive title for the change>

## Abstract
4-6 sentences: the problem, the approach, what changed, and the impact.

## 1. Background and motivation
What state the code appears to have been in before, and what problem or need
this change addresses.

## 2. The approach
The design of the change: what strategy the author took and what the
alternatives might have been.

## 3. Detailed walkthrough
Subsection per changed file. Explain the modifications precisely, quoting
short representative fragments from the diff where helpful.

## 4. Implications, risks, and future work
Behavior changes, edge cases, performance/security implications, and what
follow-up work this change suggests.

## 5. Glossary
Every technical term, pattern, or library-specific concept that appears in the
change, each defined in one sentence.

## 6. Comprehension questions
5 questions (with answers underneath, marked with "Answer:") that test whether
a reader truly understood this change.

--- COMMIT INFO ---
{meta}

--- DIFF ---
{diff}
