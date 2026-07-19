# commitlens 🔍

**Understand every change to your code — especially the ones AI made — powered by your own local LLM.**

commitlens turns any commit, staged change, or raw diff into explanations, academic-style
papers, interactive quizzes, guided code tours, flashcards, and risk reviews. You earn XP,
ranks, and badges as you study your own codebase, so *you* stay part of the changes instead
of rubber-stamping them.

- **Runs on your machine, with your model.** Default model: `gemma-4-31b`. Works with any
  OpenAI-compatible server: Ollama, LM Studio, llama.cpp, vLLM, Jan…
- **Zero dependencies.** One Python file + a folder of prompt templates. Python 3.8+ is the
  only requirement. Copy the folder to any machine (Linux, macOS, Windows, WSL) and it runs.
- **Nothing leaves your computer.** Your diffs go to `localhost` (or whatever server you point it at).

## Quick start

```bash
# 1. Have a server + model running. With Ollama:
ollama pull gemma-4-31b          # use the exact tag your server knows

# 2. Check your setup (do this once per machine)
python3 commitlens.py doctor

# 3. From inside any git repo:
python3 commitlens.py explain    # what did the last commit do?
python3 commitlens.py quiz      # test yourself on it — earn XP
python3 commitlens.py tour      # walk through it hunk by hunk
```

Optional: put it on your PATH so it's just `commitlens` everywhere:

```bash
chmod +x /path/to/commitlens/commitlens.py
ln -s /path/to/commitlens/commitlens.py ~/.local/bin/commitlens
```

## Commands

| Command | What it does |
|---|---|
| `explain [commit]` | Layered plain-English explanation: TL;DR → file-by-file → how it works → watch-outs |
| `eli5 [commit]` | The change explained with one everyday analogy, zero jargon |
| `story [commit]` | The change retold as a short adventure story (functions become characters) — with a "what really happened" key |
| `paper [commit]` | Academic-style paper: abstract, approach, walkthrough, glossary, comprehension questions. Auto-saved to `commitlens-library/papers/` |
| `quiz [commit]` | Interactive multiple-choice/true-false quiz about the change. **+15 XP** per correct answer |
| `tour [commit]` | Guided stop-by-stop walkthrough of every hunk; press `a` at any stop to ask a question. **+8 XP** per stop |
| `explore` | **Live inside the repository as a text-adventure world.** Directories become places, files become inhabitants who tell you their stories. Travel, ask questions, seek quests. Progress persists per-repo |
| `ask "question" [commit]` | Ask anything about a change: *"why was the cache removed?"* |
| `review [commit]` | What a human should double-check: possible bugs, behavior changes, security, missing tests |
| `flashcards [commit]` | Study flashcards distilled from the change, saved to your library |
| `digest --last 20` | Tech-lead-style briefing over a series of commits: themes, notable changes, risk watch |
| `run <skill> [commit]` | Run any custom skill you've written (see below) |
| `profile` | Your XP, rank, streak, and badges |
| `skills` | List all loaded skills and where they come from |
| `doctor` | Verify server, model, git, and config — run this first on every new machine |

**What can `[commit]` be?** Anything git understands: nothing (= `HEAD`), `HEAD~3`, a hash,
a branch, or a range like `main..feature`. Or use:

- `--staged` — what you're about to commit (great *before* accepting an AI's changes)
- `--working` — uncommitted changes in your working tree
- `--diff-file changes.patch` — a raw diff file; `--diff-file -` reads stdin. Works with no git repo at all:

```bash
git diff main..ai-branch | commitlens explain --diff-file -
```

Useful flags on every command: `--audience "a junior Python dev"`, `--note "focus on the auth changes"`,
`--out file.md`, `--model`, `--base-url`, `--max-chars`, `--no-stream`.

Generated content goes to **stdout** and all status/XP chrome goes to **stderr**, so piping is clean:

```bash
commitlens explain HEAD > docs/why-this-change.md
```

## The game 🎮

Studying your codebase earns XP: correct quiz answers (+15), tour stops (+8), finishing a
full tour (+25), perfect quizzes (+20), discovering places in a world (+5), hearing a
file's story (+8), fully mapping a world (+40), and a little for every paper/explanation
you generate (+5).

**Ranks:** Code Tourist → Diff Reader (100) → Hunk Hunter (300) → Patch Scholar (700) →
Refactor Ranger (1200) → Merge Master (2000) → **Diff Sage** (3500)

**Badges** for firsts, perfect scores, full tours, world exploration, and 3/7-day streaks.
See it all with `commitlens profile`. Progress lives in `~/.commitlens/profile.json` and
follows you between projects.

### Explore mode 🗺

`commitlens explore` turns the whole repository into a persistent text-adventure world.
On first entry the model forges a **world bible** — a theme that fits what the project
actually does (a kingdom, a starship, an ancient library...) — and from then on:

```
  📍 /auth
  You stand before the Gatehouse District, where every traveler is questioned...
  Plainly: this directory implements login, sessions, and token validation.

  paths:  1) handlers/ ✦  2) middleware/
  files:  1) login.py ✦  2) tokens.py
  > _
```

- **number** — travel into a subdirectory (✦ = not yet explored)
- **r N** — a file tells you its own story, in character, ending with the plain technical truth
- **a why does tokens.py import hmac?** — ask anything about where you're standing
- **s** — seek a quest: the quest-giver points you at the unexplored code that matters most
- **m** — your map, with everywhere you've been
- **u** / **l** / **x** — up a level / look again / leave

Every narration is grounded in real files, real excerpts, and recent git history of that
directory — the theme is a costume over the truth, never a replacement for it. Your map,
world theme, and progress persist per-repository (`--reroll` forges a fresh theme), so you
can come back and keep exploring where you left off.

## Configuration (multi-machine friendly)

Precedence: built-in defaults → `~/.commitlens/config.json` → environment variables → CLI flags.

| Setting | Env var | Default |
|---|---|---|
| Server base URL | `CLENS_BASE_URL` | `http://localhost:11434/v1` (Ollama) |
| Model | `CLENS_MODEL` | `gemma-4-31b` |
| API key | `CLENS_API_KEY` | `local` (any value works for local servers) |
| Max diff chars sent | `CLENS_MAX_CHARS` | `24000` |
| Temperature | `CLENS_TEMPERATURE` | `0.4` |
| Config/profile dir | `CLENS_HOME` | `~/.commitlens` |
| Library output dir | `CLENS_LIBRARY` | `./commitlens-library` |

Per-machine setup = one file, `~/.commitlens/config.json`:

```json
{ "base_url": "http://192.168.1.50:1234/v1", "model": "gemma-4-31b" }
```

Common base URLs: Ollama `http://localhost:11434/v1` · LM Studio `http://localhost:1234/v1` ·
llama.cpp server `http://localhost:8080/v1` · vLLM `http://localhost:8000/v1`.
If your server reports the model under a different tag (check with `doctor`), set `CLENS_MODEL` to match.

## Write your own skills

A skill is just a Markdown file with a prompt template — no code. Drop it in any of:

1. `skills/` next to `commitlens.py` (ships with the tool, shared everywhere you copy it)
2. `~/.commitlens/skills/` (personal, per-machine)
3. `<repo>/.commitlens/skills/` (per-project, commit it so your team gets it)

Later directories override earlier ones by name. Example — `haiku.md`:

```markdown
---
name: haiku
description: A haiku about the change
temperature: 0.9
---
Write a haiku capturing the essence of this code change:

{diff}
```

Run it with `commitlens run haiku HEAD~1`. Available placeholders: `{diff}`, `{meta}`
(commit info + stats), `{audience}`, `{note_block}`, `{question}` (ask), `{n}` (quiz),
`{log}` (digest), `{hunk}` and `{file}` (tour), `{date}`. Frontmatter keys: `name`,
`description`, `system` (custom system prompt), `temperature`.

## Workflow ideas

```bash
# Before accepting AI-written changes:
commitlens review --staged && commitlens quiz --staged

# Understand what an AI agent did while you were away:
commitlens digest --since "yesterday"
commitlens tour <the-big-commit>

# Build a paper library of your project's evolution:
for c in $(git rev-list -n 5 HEAD); do commitlens paper $c; done

# Git aliases:
git config --global alias.why  '!commitlens explain'
git config --global alias.quiz '!commitlens quiz'
```

## Tips for local models

- Big diffs get trimmed to `--max-chars` (whole files kept first, the rest listed by name).
  If your server has a small context window, lower it: `--max-chars 12000`.
- Quiz JSON parsing is robust, but small models do better with `--n 3`.
- Ask for a different depth with `--audience`: *"a beginner"*, *"a security engineer"*, *"my manager"*.
