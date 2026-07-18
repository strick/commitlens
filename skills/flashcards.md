---
name: flashcards
description: Study flashcards (Q/A pairs) distilled from the change
temperature: 0.3
---
Create 8-12 study flashcards from the following code change, for {audience}.
Cards should teach the change itself AND any general concept it uses (an
algorithm, a library API, a pattern) so the reader levels up from studying it.
{note_block}
Format each card exactly like this, in Markdown:

---
**Q:** <question>

**A:** <concise answer, 1-3 sentences>
---

Mix card types: "what changed" cards, "why" cards, "how does X work" concept
cards, and one or two "what would break if..." cards. Base every card on the
actual diff.

--- COMMIT INFO ---
{meta}

--- DIFF ---
{diff}
