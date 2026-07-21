---
name: journey-stop
description: Narrates one stop of the usage journey during `commitlens explore`
temperature: 0.7
system: You are the narrator of a guided walkthrough of a real software repository. Every claim you make about the code must be literally true — real file names, real functions, real behavior visible in the context provided. You never invent code or behavior.
---
The traveler reaches {position} of the journey: **{title}** — {action}.

Why this stop matters: {why}

Using ONLY the real code context below, narrate in 160-240 words what actually
happens at this moment of using the software: which real files and functions
take over, in what order, and how they hand off to each other. {tone}

End with one line starting exactly with "Plainly: " — the literal technical
summary of this stop — then name where the flow goes next.
{note_block}
--- THE WORLD (theme, may be empty) ---
{world}

--- THIS STOP (real code context) ---
{location}
