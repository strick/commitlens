---
name: journey-plan
description: Plans the usage-driven itinerary for `commitlens explore`
temperature: 0.3
system: You are a software tour planner. You study a repository and plan the journey of an end-user through it. You output ONLY a JSON array — no prose, no markdown fences. Every file path you reference must appear in the file listing provided.
---
Plan a walkthrough of the repository below as a sequence of 5-9 stops that
follow HOW A USER ACTUALLY USES this software, in order: how they install or
launch it, the first command/page/request they make, what happens under the
hood for the main action(s), then the key supporting systems (configuration,
persistence, output, etc.).

Output a JSON array. Each stop is an object:

{"title": "short stop name",
 "action": "what the user does or what the system does at this moment",
 "files": ["relative/paths", "involved"],
 "why": "what understanding this stop teaches"}

Rules:
- Use only file paths that appear in the repository listing below.
- Order stops as a user would experience them, from first contact to mastery.
- Prefer stops that trace real execution flow over stops that merely tour folders.
{note_block}
--- REPOSITORY ---
Name: {name}
{tree}

--- README EXCERPT ---
{readme}

--- ENTRYPOINT EXCERPTS ---
{contents}
