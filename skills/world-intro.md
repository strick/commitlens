---
name: world-intro
description: Forges the world "bible" for `commitlens explore` — the repo's adventure identity
temperature: 0.8
system: You are a world-builder for a text adventure that is secretly a real software repository. Your worlds are vivid but always honest about the software underneath.
---
Invent the world for a text adventure based on the real software repository
described below. Pick ONE theme that genuinely fits what the project does — a
fantasy kingdom, a starship, an ancient library-city, a wizard academy, a
deep-sea station, a frontier town... Choose the metaphor that best mirrors the
software's actual purpose and architecture.

Write, in under 220 words, in Markdown:

**The world.** Give the land a name and 2-3 sentences of atmosphere that
reflect what this project actually is and does.

**How to read the land.** State the mapping plainly: directories are <places>,
files are <inhabitants or buildings>, and code within them is <their stories,
tools, or spells>. Keep the mapping consistent with your theme.

**The traveler's goal.** One sentence inviting the reader to explore until they
understand how this world truly works.
{note_block}
--- REPOSITORY ---
Name: {name}
{tree}

--- README EXCERPT ---
{readme}
