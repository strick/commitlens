---
name: digest
description: Engineering briefing over a series of commits
---
Write an engineering briefing about the following series of commits, for
{audience}. This is the kind of update a tech lead gives the team: what has
been happening in the codebase and what to pay attention to.
{note_block}
Structure, in Markdown:

## Headline
One sentence: the main thing that happened in this period.

## Themes
Group the commits into 2-5 themes (features, fixes, refactors, chores...).
For each theme: what was done and which commits belong to it (reference their
short hashes).

## Notable changes
The 2-4 individual commits most worth understanding in depth, and why.

## Risk watch
Areas touched repeatedly, large changes, or anything that smells like it needs
review or testing attention.

## Suggested deep dives
Which commits the reader should run `commitlens explain <hash>` or
`commitlens tour <hash>` on, and what to look for in each.

--- COMMIT LOG (with per-commit file stats) ---
{log}
