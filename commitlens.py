#!/usr/bin/env python3
"""
commitlens — understand every change to your code, powered by your own local LLM.

Works with any OpenAI-compatible server (Ollama, LM Studio, llama.cpp, vLLM, Jan).
Zero dependencies: Python 3.8+ standard library only. Default model: gemma-4-31b.

Quick examples:
  commitlens doctor                     # check your setup (server, model, git)
  commitlens explain                    # explain the latest commit
  commitlens explain HEAD~2             # explain an older commit
  commitlens explain --staged           # explain what you're about to commit
  commitlens paper                      # write an academic-style paper about a change
  commitlens quiz                       # test yourself on the change (earn XP!)
  commitlens tour                       # guided hunk-by-hunk walkthrough (earn XP!)
  commitlens explore                    # guided walkthrough of how a repo is used (earn XP!)
  commitlens ask "why was the cache removed?"
  commitlens digest --last 15           # briefing on recent commits
  commitlens profile                    # your XP, rank, and badges

Generated content goes to stdout; status/UI goes to stderr, so piping is clean:
  commitlens explain HEAD > explanation.md
"""

import argparse
import datetime as _dt
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

VERSION = "1.0.0"
SCRIPT_DIR = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# Terminal UI helpers (all chrome goes to stderr; generated content to stdout)
# ---------------------------------------------------------------------------

def _colors_enabled(stream):
    if os.environ.get("NO_COLOR"):
        return False
    return hasattr(stream, "isatty") and stream.isatty()

_COLOR_ERR = _colors_enabled(sys.stderr)
_COLOR_OUT = _colors_enabled(sys.stdout)

def c(text, code, stream="err"):
    enabled = _COLOR_ERR if stream == "err" else _COLOR_OUT
    if not enabled:
        return text
    return f"\033[{code}m{text}\033[0m"

BOLD, DIM, RED, GREEN, YELLOW, CYAN, MAGENTA = "1", "2", "31", "32", "33", "36", "35"

def ui(*parts):
    print(*parts, file=sys.stderr)

def out(*parts):
    print(*parts)

def die(msg, code=1):
    ui(c("error: ", RED) + msg)
    sys.exit(code)

# ---------------------------------------------------------------------------
# Configuration: built-in defaults < ~/.commitlens/config.json < env < flags
# ---------------------------------------------------------------------------

CONFIG_DIR = Path(os.environ.get("CLENS_HOME", str(Path.home() / ".commitlens")))
CONFIG_FILE = CONFIG_DIR / "config.json"
PROFILE_FILE = CONFIG_DIR / "profile.json"

DEFAULTS = {
    "base_url": "http://localhost:11434/v1",
    "model": "gemma-4-31b",
    "api_key": "local",
    "max_chars": 24000,
    "temperature": 0.4,
    "timeout": 600,
}

ENV_MAP = {
    "base_url": "CLENS_BASE_URL",
    "model": "CLENS_MODEL",
    "api_key": "CLENS_API_KEY",
    "max_chars": "CLENS_MAX_CHARS",
    "temperature": "CLENS_TEMPERATURE",
    "timeout": "CLENS_TIMEOUT",
}


class Config:
    def __init__(self, args):
        merged = dict(DEFAULTS)
        if CONFIG_FILE.exists():
            try:
                merged.update(json.loads(CONFIG_FILE.read_text()))
            except (ValueError, OSError) as e:
                ui(c(f"warning: could not read {CONFIG_FILE}: {e}", YELLOW))
        for key, env in ENV_MAP.items():
            if os.environ.get(env):
                merged[key] = os.environ[env]
        for key in ("model", "base_url", "api_key"):
            val = getattr(args, key.replace("-", "_"), None)
            if val:
                merged[key] = val
        if getattr(args, "max_chars", None):
            merged["max_chars"] = args.max_chars
        if getattr(args, "temperature", None) is not None:
            merged["temperature"] = args.temperature
        self.base_url = str(merged["base_url"]).rstrip("/")
        self.model = str(merged["model"])
        self.api_key = str(merged["api_key"])
        self.max_chars = int(merged["max_chars"])
        self.temperature = float(merged["temperature"])
        self.timeout = int(merged["timeout"])
        self.stream = not getattr(args, "no_stream", False)

# ---------------------------------------------------------------------------
# LLM client (OpenAI-compatible chat completions, stdlib only)
# ---------------------------------------------------------------------------

def _request(url, payload, cfg):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg.api_key}",
        },
        method="POST",
    )
    return urllib.request.urlopen(req, timeout=cfg.timeout)


def _friendly_http_error(e, cfg):
    detail = ""
    try:
        detail = e.read().decode("utf-8", "replace")[:400]
    except Exception:
        pass
    hint = ""
    if e.code == 404 and "model" in detail.lower():
        hint = (f"\n  The server does not know the model '{cfg.model}'."
                f"\n  Check available models with:  commitlens doctor"
                f"\n  Or set another model:         export CLENS_MODEL=<name>")
    return f"LLM server returned HTTP {e.code}: {detail}{hint}"


def chat(cfg, messages, stream=True, temperature=None, echo=True):
    """Send a chat request. If stream+echo, prints tokens to stdout as they arrive.
    Returns the full response text."""
    payload = {
        "model": cfg.model,
        "messages": messages,
        "temperature": cfg.temperature if temperature is None else temperature,
        "stream": bool(stream),
    }
    url = cfg.base_url + "/chat/completions"
    try:
        resp = _request(url, payload, cfg)
    except urllib.error.HTTPError as e:
        die(_friendly_http_error(e, cfg))
    except urllib.error.URLError as e:
        die(f"cannot reach LLM server at {cfg.base_url} ({e.reason}).\n"
            f"  Is your server running?  (Ollama: `ollama serve`, LM Studio: start the local server)\n"
            f"  Point commitlens elsewhere with:  export CLENS_BASE_URL=http://host:port/v1")

    chunks = []
    with resp:
        if stream:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except ValueError:
                    continue
                choices = obj.get("choices") or []
                if not choices:
                    continue
                delta = (choices[0].get("delta") or {}).get("content")
                if delta:
                    chunks.append(delta)
                    if echo:
                        sys.stdout.write(delta)
                        sys.stdout.flush()
            if echo and chunks:
                sys.stdout.write("\n")
                sys.stdout.flush()
        else:
            body = json.loads(resp.read().decode("utf-8", "replace"))
            choices = body.get("choices") or []
            if choices:
                content = (choices[0].get("message") or {}).get("content") or ""
                chunks.append(content)
    return "".join(chunks)

# ---------------------------------------------------------------------------
# Git helpers
# ---------------------------------------------------------------------------

def git(repo, args, check=True):
    proc = subprocess.run(["git", "-C", repo] + args,
                          capture_output=True, text=True)
    if check and proc.returncode != 0:
        die(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def in_git_repo(repo):
    proc = subprocess.run(["git", "-C", repo, "rev-parse", "--git-dir"],
                          capture_output=True, text=True)
    return proc.returncode == 0


def commit_meta(repo, target):
    sep = "\x1f"
    fmt = sep.join(["%h", "%an", "%ad", "%s"])
    line = git(repo, ["show", "-s", "--date=short", f"--format={fmt}", target]).strip()
    parts = line.split(sep)
    short, author, date, subject = (parts + ["", "", "", ""])[:4]
    body = git(repo, ["show", "-s", "--format=%b", target]).strip()
    numstat = git(repo, ["show", "--numstat", "--format=", target]).strip()
    files, add_total, del_total = [], 0, 0
    for row in numstat.splitlines():
        cols = row.split("\t")
        if len(cols) == 3:
            a, d, path = cols
            files.append(f"  {path}  (+{a} / -{d})")
            add_total += int(a) if a.isdigit() else 0
            del_total += int(d) if d.isdigit() else 0
    meta = [f"Commit {short} — {subject}",
            f"Author: {author}   Date: {date}"]
    if body:
        meta.append(f"Commit message body:\n{body}")
    meta.append(f"Files changed: {len(files)}  (+{add_total} / -{del_total})")
    meta.extend(files[:40])
    if len(files) > 40:
        meta.append(f"  ... and {len(files) - 40} more files")
    return "\n".join(meta), short


def working_meta(repo, staged):
    flag = ["--cached"] if staged else []
    numstat = git(repo, ["diff", "--no-color", "--numstat"] + flag).strip()
    label = "staged (about to be committed)" if staged else "working tree (uncommitted)"
    lines = [f"Uncommitted changes: {label}"]
    for row in numstat.splitlines():
        cols = row.split("\t")
        if len(cols) == 3:
            lines.append(f"  {cols[2]}  (+{cols[0]} / -{cols[1]})")
    return "\n".join(lines), ("staged" if staged else "working")


def resolve_diff(args):
    """Return (diff_text, meta_text, label) based on CLI args."""
    repo = getattr(args, "repo", ".")
    diff_file = getattr(args, "diff_file", None)
    if diff_file:
        text = sys.stdin.read() if diff_file == "-" else Path(diff_file).read_text()
        if not text.strip():
            die("the provided diff is empty")
        return text, f"Diff loaded from: {diff_file}", "difffile"
    if not in_git_repo(repo):
        die(f"'{repo}' is not a git repository. Use --diff-file FILE (or '-' for stdin) "
            "to analyze a raw diff instead.")
    if getattr(args, "staged", False):
        diff = git(repo, ["diff", "--no-color", "--cached"])
        if not diff.strip():
            die("no staged changes. Stage something with `git add` first, or use --working.")
        meta, label = working_meta(repo, staged=True)
        return diff, meta, label
    if getattr(args, "working", False):
        diff = git(repo, ["diff", "--no-color"])
        if not diff.strip():
            die("no uncommitted changes in the working tree.")
        meta, label = working_meta(repo, staged=False)
        return diff, meta, label
    rng = getattr(args, "range", None)
    target = getattr(args, "target", "HEAD") or "HEAD"
    if not rng and ".." in target:
        rng = target
    if rng:
        diff = git(repo, ["diff", "--no-color", rng])
        if not diff.strip():
            die(f"range {rng} produced an empty diff")
        stat = git(repo, ["diff", "--stat", rng]).strip()
        return diff, f"Diff for range {rng}\n{stat}", rng.replace("..", "-")
    git(repo, ["rev-parse", "--verify", "--quiet", target + "^{commit}"])
    diff = git(repo, ["show", "--no-color", "--format=", "--patch", target])
    if not diff.strip():
        die(f"commit {target} has an empty patch (merge commit? try --range PARENT..{target})")
    meta, short = commit_meta(repo, target)
    return diff, meta, short

# ---------------------------------------------------------------------------
# Diff trimming and parsing
# ---------------------------------------------------------------------------

def split_by_file(diff_text):
    """Split a unified diff into per-file chunks (list of strings)."""
    chunks, cur = [], []
    for line in diff_text.splitlines(keepends=True):
        if line.startswith("diff --git") and cur:
            chunks.append("".join(cur))
            cur = []
        cur.append(line)
    if cur:
        chunks.append("".join(cur))
    return chunks


def file_path_of(chunk):
    m = re.search(r"^diff --git a/.* b/(.*)$", chunk.splitlines()[0]) if chunk else None
    return m.group(1) if m else "unknown file"


def trim_diff(diff_text, max_chars):
    """Keep whole files until the budget runs out; summarize the rest by name."""
    if len(diff_text) <= max_chars:
        return diff_text
    chunks = split_by_file(diff_text)
    kept, omitted, used = [], [], 0
    for chunk in chunks:
        if used + len(chunk) <= max_chars:
            kept.append(chunk)
            used += len(chunk)
        elif used < max_chars * 0.85 and len(chunk) > 2000:
            budget = max_chars - used
            kept.append(chunk[:budget] + "\n... [file diff truncated here]\n")
            used = max_chars
        else:
            omitted.append(file_path_of(chunk))
    result = "".join(kept)
    if omitted:
        result += ("\n[NOTE: diff too large for context window — the following files "
                   "changed but their diffs are omitted: " + ", ".join(omitted) + "]\n")
    return result


def parse_hunks(diff_text):
    """Return [{path, header, hunks: [hunk_text, ...]}] for the tour."""
    files = []
    cur = None
    cur_hunk = None
    for line in diff_text.splitlines():
        if line.startswith("diff --git"):
            cur = {"path": "", "header": [line], "hunks": []}
            files.append(cur)
            cur_hunk = None
            m = re.match(r"diff --git a/.* b/(.*)$", line)
            cur["path"] = m.group(1) if m else "unknown"
        elif cur is not None and line.startswith("@@"):
            cur_hunk = [line]
            cur["hunks"].append(cur_hunk)
        elif cur_hunk is not None:
            cur_hunk.append(line)
        elif cur is not None:
            cur["header"].append(line)
    for f in files:
        f["hunks"] = ["\n".join(h) for h in f["hunks"]]
    return [f for f in files if f["hunks"]]


def colorize_hunk(hunk):
    lines = []
    for line in hunk.splitlines():
        if line.startswith("@@"):
            lines.append(c(line, CYAN))
        elif line.startswith("+"):
            lines.append(c(line, GREEN))
        elif line.startswith("-"):
            lines.append(c(line, RED))
        else:
            lines.append(line)
    return "\n".join(lines)

# ---------------------------------------------------------------------------
# Skills: prompt templates loaded from skills/ directories
# ---------------------------------------------------------------------------

def skill_dirs():
    dirs = [SCRIPT_DIR / "skills", CONFIG_DIR / "skills", Path(".") / ".commitlens" / "skills"]
    return [d for d in dirs if d.is_dir()]


def parse_skill_file(path):
    text = path.read_text()
    meta = {"name": path.stem, "description": "", "system": "", "temperature": None}
    body = text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            for line in text[3:end].strip().splitlines():
                if ":" in line:
                    key, _, val = line.partition(":")
                    meta[key.strip()] = val.strip()
            body = text[end + 4:].lstrip("\n")
    if meta.get("temperature") not in (None, ""):
        try:
            meta["temperature"] = float(meta["temperature"])
        except ValueError:
            meta["temperature"] = None
    meta["template"] = body
    meta["path"] = str(path)
    return meta


def load_skills():
    skills = {}
    for d in skill_dirs():
        for path in sorted(d.glob("*.md")):
            try:
                skill = parse_skill_file(path)
                skills[skill["name"]] = skill
            except OSError as e:
                ui(c(f"warning: could not load skill {path}: {e}", YELLOW))
    return skills


def get_skill(name):
    skills = load_skills()
    if name not in skills:
        available = ", ".join(sorted(skills)) or "(none found)"
        die(f"no skill named '{name}'. Available skills: {available}")
    return skills[name]


DEFAULT_SYSTEM = (
    "You are a patient, precise senior software engineer helping someone deeply "
    "understand a code change. Be concrete: refer to actual file names, function "
    "names, and lines from the diff. Never invent code that is not in the diff. "
    "If something is ambiguous, say so honestly. Write in clear Markdown."
)


def fill(template, mapping):
    result = template
    for key, val in mapping.items():
        result = result.replace("{" + key + "}", val)
    return result


def build_mapping(args, diff="", meta="", extra=None):
    note = getattr(args, "note", "") or ""
    mapping = {
        "diff": diff,
        "meta": meta,
        "audience": getattr(args, "audience", None) or "an experienced software developer",
        "note": note,
        "note_block": f"\nAdditional context from the user: {note}\n" if note else "",
        "question": "",
        "n": "5",
        "log": "",
        "hunk": "",
        "file": "",
        "date": _dt.date.today().isoformat(),
        "name": "",
        "tree": "",
        "readme": "",
        "world": "",
        "location": "",
        "contents": "",
        "tone": "",
        "action": "",
        "why": "",
        "title": "",
        "position": "",
    }
    if extra:
        mapping.update(extra)
    return mapping


def generate(cfg, skill, mapping, echo=True):
    system = skill.get("system") or DEFAULT_SYSTEM
    prompt = fill(skill["template"], mapping)
    temperature = skill.get("temperature")
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": prompt}]
    return chat(cfg, messages, stream=cfg.stream and echo,
                temperature=temperature, echo=echo and cfg.stream)

# ---------------------------------------------------------------------------
# Gamification: XP, ranks, badges, streaks
# ---------------------------------------------------------------------------

RANKS = [
    (0, "Code Tourist"),
    (100, "Diff Reader"),
    (300, "Hunk Hunter"),
    (700, "Patch Scholar"),
    (1200, "Refactor Ranger"),
    (2000, "Merge Master"),
    (3500, "Diff Sage"),
]

BADGES = {
    "first-steps": "First Steps — earned your first XP",
    "quiz-rookie": "Quiz Rookie — completed your first quiz",
    "bullseye": "Bullseye — perfect score on a quiz",
    "scholar": "Scholar — generated your first paper",
    "grand-tour": "Grand Tour — completed a full code tour",
    "curious": "Curious — asked your first question about a diff",
    "streak-3": "On Fire — 3-day activity streak",
    "streak-7": "Unstoppable — 7-day activity streak",
    "diff-sage": "Diff Sage — reached the highest rank",
    "world-walker": "World Walker — entered a repository's world",
    "deep-diver": "Deep Diver — heard the stories of 10 files",
    "cartographer": "Cartographer — visited every stop of a journey",
}


def load_profile():
    if PROFILE_FILE.exists():
        try:
            return json.loads(PROFILE_FILE.read_text())
        except (ValueError, OSError):
            pass
    return {"xp": 0, "badges": [], "quizzes": 0, "questions_answered": 0,
            "correct": 0, "hunks_toured": 0, "tours_completed": 0,
            "papers": 0, "asks": 0, "streak": 0, "last_active": "", "log": []}


def save_profile(profile):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    PROFILE_FILE.write_text(json.dumps(profile, indent=2))


def rank_for(xp):
    current = RANKS[0][1]
    nxt = None
    for threshold, name in RANKS:
        if xp >= threshold:
            current = name
        elif nxt is None:
            nxt = (threshold, name)
    return current, nxt


def touch_streak(profile):
    today = _dt.date.today()
    last = profile.get("last_active", "")
    if last == today.isoformat():
        return
    if last == (today - _dt.timedelta(days=1)).isoformat():
        profile["streak"] = profile.get("streak", 0) + 1
    else:
        profile["streak"] = 1
    profile["last_active"] = today.isoformat()


def grant_badge(profile, key):
    if key in BADGES and key not in profile["badges"]:
        profile["badges"].append(key)
        ui(c(f"  🏅 New badge: {BADGES[key]}", MAGENTA))


def award(profile, xp, reason):
    before_rank, _ = rank_for(profile["xp"])
    profile["xp"] += xp
    touch_streak(profile)
    profile.setdefault("log", []).append(
        {"date": _dt.date.today().isoformat(), "xp": xp, "reason": reason})
    profile["log"] = profile["log"][-200:]
    ui(c(f"  ✨ +{xp} XP", YELLOW) + c(f"  ({reason})", DIM))
    grant_badge(profile, "first-steps")
    if profile.get("streak", 0) >= 3:
        grant_badge(profile, "streak-3")
    if profile.get("streak", 0) >= 7:
        grant_badge(profile, "streak-7")
    after_rank, _ = rank_for(profile["xp"])
    if after_rank != before_rank:
        ui(c(f"  🎉 RANK UP! You are now: {after_rank}", GREEN))
        if after_rank == RANKS[-1][1]:
            grant_badge(profile, "diff-sage")

# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def prepare(args):
    cfg = Config(args)
    diff, meta, label = resolve_diff(args)
    diff = trim_diff(diff, cfg.max_chars)
    return cfg, diff, meta, label


def finish_output(args, text, profile=None, xp=0, reason=""):
    if getattr(args, "out", None):
        Path(args.out).write_text(text + "\n")
        ui(c(f"saved to {args.out}", GREEN))
    if profile is not None and xp:
        award(profile, xp, reason)
        save_profile(profile)


def run_generation_command(args, skill_name, xp_reason, extra=None,
                           save_dir=None, save_suffix=None, badge=None,
                           profile_counter=None):
    cfg, diff, meta, label = prepare(args)
    skill = get_skill(skill_name)
    mapping = build_mapping(args, diff=diff, meta=meta, extra=extra)
    ui(c(f"◆ {skill_name}", BOLD) + c(f"  ·  model {cfg.model}  ·  {label}", DIM))
    text = generate(cfg, skill, mapping)
    if not cfg.stream:
        out(text)
    profile = load_profile()
    if profile_counter:
        profile[profile_counter] = profile.get(profile_counter, 0) + 1
    if badge:
        grant_badge(profile, badge)
    saved_path = None
    if save_dir and not getattr(args, "out", None):
        lib = Path(os.environ.get("CLENS_LIBRARY", "commitlens-library")) / save_dir
        lib.mkdir(parents=True, exist_ok=True)
        saved_path = lib / f"{_dt.date.today().isoformat()}-{label}-{save_suffix}.md"
        saved_path.write_text(text + "\n")
        ui(c(f"📄 saved to {saved_path}", GREEN))
    finish_output(args, text, profile=profile, xp=5, reason=xp_reason)
    return text


def cmd_explain(args):
    run_generation_command(args, "explain", "explained a change")


def cmd_eli5(args):
    run_generation_command(args, "eli5", "got the simple version")


def cmd_story(args):
    run_generation_command(args, "story", "read the story of a change")


def cmd_review(args):
    run_generation_command(args, "review", "reviewed risks in a change")


def cmd_paper(args):
    run_generation_command(args, "paper", "wrote a paper", save_dir="papers",
                           save_suffix="paper", badge="scholar",
                           profile_counter="papers")


def cmd_flashcards(args):
    run_generation_command(args, "flashcards", "made flashcards",
                           save_dir="flashcards", save_suffix="cards")


def cmd_ask(args):
    run_generation_command(args, "ask", "asked a question",
                           extra={"question": args.question}, badge="curious",
                           profile_counter="asks")


def cmd_run(args):
    run_generation_command(args, args.skill, f"ran skill '{args.skill}'")


def cmd_digest(args):
    cfg = Config(args)
    repo = args.repo
    if not in_git_repo(repo):
        die(f"'{repo}' is not a git repository")
    log_args = ["log", "--no-color", "--date=short",
                "--pretty=format:%h  %ad  %an  %s"]
    if args.range:
        log_args.append(args.range)
        label = args.range.replace("..", "-")
    elif args.since:
        log_args.append(f"--since={args.since}")
        label = "since"
    else:
        log_args.append(f"-n{args.last}")
        label = f"last{args.last}"
    log = git(repo, log_args).strip()
    if not log:
        die("no commits found for that range")
    stat_args = ["log", "--no-color", "--stat", "--date=short",
                 "--pretty=format:%h  %ad  %an  %s"]
    stat_args.append(args.range if args.range else
                    (f"--since={args.since}" if args.since else f"-n{args.last}"))
    detailed = git(repo, stat_args).strip()
    if len(detailed) > cfg.max_chars:
        detailed = detailed[:cfg.max_chars] + "\n... [log truncated]"
    skill = get_skill("digest")
    mapping = build_mapping(args, extra={"log": detailed})
    ui(c("◆ digest", BOLD) + c(f"  ·  model {cfg.model}  ·  {label}", DIM))
    text = generate(cfg, skill, mapping)
    if not cfg.stream:
        out(text)
    profile = load_profile()
    finish_output(args, text, profile=profile, xp=5, reason="read a digest")


# --- quiz ------------------------------------------------------------------

def extract_json_array(text):
    cleaned = re.sub(r"```[a-zA-Z]*", "", text).replace("```", "")
    decoder = json.JSONDecoder()
    idx = cleaned.find("[")
    while idx != -1:
        try:
            obj, _ = decoder.raw_decode(cleaned[idx:])
            if isinstance(obj, list):
                return obj
        except ValueError:
            pass
        idx = cleaned.find("[", idx + 1)
    return None


def normalize_questions(raw_list):
    questions = []
    for q in raw_list or []:
        if not isinstance(q, dict) or not q.get("question"):
            continue
        qtype = str(q.get("type", "mcq")).lower()
        explanation = str(q.get("explanation", "")).strip()
        if qtype == "tf":
            ans = q.get("answer")
            if isinstance(ans, str):
                ans = ans.strip().lower() in ("true", "t", "yes")
            questions.append({"type": "tf", "question": str(q["question"]),
                              "answer": bool(ans), "explanation": explanation})
        else:
            options = q.get("options")
            idx = q.get("answer_index")
            if not isinstance(options, list) or len(options) < 2:
                continue
            if not isinstance(idx, int) or not (0 <= idx < len(options)):
                continue
            questions.append({"type": "mcq", "question": str(q["question"]),
                              "options": [str(o) for o in options],
                              "answer_index": idx, "explanation": explanation})
    return questions


def cmd_quiz(args):
    cfg, diff, meta, label = prepare(args)
    skill = get_skill("quiz")
    mapping = build_mapping(args, diff=diff, meta=meta, extra={"n": str(args.n)})
    ui(c("◆ quiz", BOLD) + c(f"  ·  model {cfg.model}  ·  {label}  ·  "
                             f"generating {args.n} questions...", DIM))
    raw = generate(cfg, skill, mapping, echo=False)
    questions = normalize_questions(extract_json_array(raw))
    if not questions:
        ui(c("The model did not return parseable questions. Raw output:", YELLOW))
        out(raw)
        die("try again — smaller diffs and `--n 3` usually help")

    if args.print:
        for i, q in enumerate(questions, 1):
            out(f"\nQ{i}. {q['question']}")
            if q["type"] == "mcq":
                for j, opt in enumerate(q["options"]):
                    out(f"   {chr(97 + j)}) {opt}")
                out(f"   answer: {chr(97 + q['answer_index'])}) "
                    f"{q['options'][q['answer_index']]}")
            else:
                out(f"   answer: {q['answer']}")
            if q["explanation"]:
                out(f"   why: {q['explanation']}")
        return

    profile = load_profile()
    correct = 0
    answered = 0
    ui("")
    ui(c(f"  ⚔  COMMIT QUIZ — {len(questions)} questions about {label}", BOLD))
    ui(c("  answer with a/b/c/d (or t/f), 'q' to stop early", DIM))
    for i, q in enumerate(questions, 1):
        ui("")
        ui(c(f"  Q{i}. ", BOLD) + q["question"])
        if q["type"] == "mcq":
            for j, opt in enumerate(q["options"]):
                ui(f"      {chr(97 + j)}) {opt}")
            valid = {chr(97 + j): j for j in range(len(q["options"]))}
            valid.update({str(j + 1): j for j in range(len(q["options"]))})
        else:
            ui("      t) true    f) false")
            valid = None
        try:
            ans = input("  > ").strip().lower()
        except EOFError:
            break
        if ans == "q":
            break
        answered += 1
        if q["type"] == "mcq":
            picked = valid.get(ans, -1)
            is_right = picked == q["answer_index"]
            right_label = f"{chr(97 + q['answer_index'])}) {q['options'][q['answer_index']]}"
        else:
            picked_bool = ans in ("t", "true", "y", "yes")
            is_right = picked_bool == q["answer"]
            right_label = "true" if q["answer"] else "false"
        if is_right:
            correct += 1
            ui(c("  ✔ correct!", GREEN))
            award(profile, 15, "correct quiz answer")
        else:
            ui(c(f"  ✘ not quite — the answer is {right_label}", RED))
            award(profile, 3, "quiz attempt")
        if q["explanation"]:
            ui(c(f"    {q['explanation']}", DIM))
    if answered:
        profile["quizzes"] = profile.get("quizzes", 0) + 1
        profile["questions_answered"] = profile.get("questions_answered", 0) + answered
        profile["correct"] = profile.get("correct", 0) + correct
        grant_badge(profile, "quiz-rookie")
        ui("")
        ui(c(f"  Final score: {correct}/{answered}", BOLD))
        if answered >= 3 and correct == answered:
            ui(c("  PERFECT SCORE!", GREEN))
            award(profile, 20, "perfect quiz")
            grant_badge(profile, "bullseye")
        save_profile(profile)
        show_rank_line(profile)


# --- tour ------------------------------------------------------------------

def show_rank_line(profile):
    rank, nxt = rank_for(profile["xp"])
    if nxt:
        needed = nxt[0] - profile["xp"]
        span = max(1, nxt[0] - [t for t, n in RANKS if n == rank][0])
        done = span - needed
        bar = "█" * max(0, int(12 * done / span)) + "░" * (12 - int(12 * done / span))
        ui(c(f"  {rank}  [{bar}]  {profile['xp']} XP · {needed} to {nxt[1]}", CYAN))
    else:
        ui(c(f"  {rank} · {profile['xp']} XP — maximum rank!", CYAN))


def cmd_tour(args):
    cfg, diff, meta, label = prepare(args)
    files = parse_hunks(diff)
    if not files:
        die("no hunks found in this diff")
    total = sum(len(f["hunks"]) for f in files)
    skill = get_skill("tour-hunk")
    profile = load_profile()
    interactive = not args.auto
    ui(c(f"  🗺  CODE TOUR — {label}: {len(files)} file(s), {total} stop(s)", BOLD))
    if interactive:
        ui(c("  at each stop: [Enter] next · a) ask a question · s) skip file · q) quit", DIM))
    stop_num = 0
    completed = 0
    quit_tour = False
    for f in files:
        if quit_tour:
            break
        ui("")
        ui(c(f"  ── {f['path']} ──", MAGENTA))
        skip_file = False
        for hunk in f["hunks"]:
            if quit_tour or skip_file:
                break
            stop_num += 1
            ui("")
            ui(c(f"  ▸ stop {stop_num}/{total}", BOLD))
            ui(colorize_hunk(hunk))
            ui("")
            mapping = build_mapping(args, diff="", meta=meta,
                                    extra={"hunk": hunk, "file": f["path"]})
            explanation = generate(cfg, skill, mapping)
            if not cfg.stream:
                out(explanation)
            if interactive:
                award(profile, 8, "tour stop")
                profile["hunks_toured"] = profile.get("hunks_toured", 0) + 1
                completed += 1
                while True:
                    try:
                        choice = input("  [Enter]=next  a=ask  s=skip file  q=quit > ").strip().lower()
                    except EOFError:
                        quit_tour = True
                        break
                    if choice == "":
                        break
                    if choice == "a":
                        try:
                            question = input("  your question: ").strip()
                        except EOFError:
                            quit_tour = True
                            break
                        if question:
                            messages = [
                                {"role": "system", "content": skill.get("system") or DEFAULT_SYSTEM},
                                {"role": "user", "content": fill(skill["template"], mapping)},
                                {"role": "assistant", "content": explanation},
                                {"role": "user", "content": question},
                            ]
                            chat(cfg, messages, stream=cfg.stream, echo=cfg.stream)
                            award(profile, 5, "asked during tour")
                    elif choice == "s":
                        skip_file = True
                        break
                    elif choice == "q":
                        quit_tour = True
                        break
            else:
                completed += 1
    if interactive and completed == total:
        award(profile, 25, "completed the full tour")
        profile["tours_completed"] = profile.get("tours_completed", 0) + 1
        grant_badge(profile, "grand-tour")
    if interactive:
        save_profile(profile)
        ui("")
        show_rank_line(profile)


# --- explore: guided walkthrough of how the repository is used -------------

IGNORE_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "env",
               "dist", "build", "target", ".idea", ".vscode", ".next",
               ".cache", ".tox", ".mypy_cache", ".pytest_cache", "coverage"}


def build_world_index(root):
    """Map the repository: {dir: {'dirs': [...], 'files': [...]}} keyed by
    posix relpath ('' = root). Uses git ls-files when available (respects
    .gitignore); falls back to a filtered walk."""
    rels = []
    if in_git_repo(str(root)):
        rels = [l for l in git(str(root), ["ls-files"]).splitlines() if l.strip()]
    else:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames
                           if d not in IGNORE_DIRS and not d.startswith(".")]
            for fn in filenames:
                rel = os.path.relpath(os.path.join(dirpath, fn), root)
                rels.append(rel.replace(os.sep, "/"))
    rels = sorted(rels)[:8000]
    dirs = {""}
    for rel in rels:
        parts = rel.split("/")
        for i in range(1, len(parts)):
            dirs.add("/".join(parts[:i]))
    index = {d: {"dirs": [], "files": []} for d in dirs}
    for d in sorted(dirs):
        parent = d.rpartition("/")[0]
        if d and parent in index:
            index[parent]["dirs"].append(d)
    for rel in rels:
        parent = rel.rpartition("/")[0]
        if parent in index:
            index[parent]["files"].append(rel)
    return index


def world_state_path(root):
    import hashlib
    wid = hashlib.sha1(str(root).encode()).hexdigest()[:12]
    return CONFIG_DIR / "worlds" / f"{root.name}-{wid}.json"


def load_world(root):
    path = world_state_path(root)
    if path.exists():
        try:
            return json.loads(path.read_text())
        except (ValueError, OSError):
            pass
    return {"root": str(root), "name": root.name, "theme": "",
            "visited_dirs": [], "read_files": [],
            "created": _dt.date.today().isoformat()}


def save_world(root, state):
    path = world_state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2))


def preview_file(path, limit=1200):
    try:
        data = path.read_bytes()[:limit * 4]
    except OSError:
        return "[unreadable]"
    if b"\x00" in data[:1024]:
        return "[binary file]"
    return data.decode("utf-8", "replace")[:limit]


def readme_excerpt(root, limit=1500):
    for name in ("README.md", "README.rst", "README.txt", "README", "readme.md"):
        p = root / name
        if p.is_file():
            return preview_file(p, limit)
    return "(no README found)"


def tree_summary(index, max_lines=50):
    lines = []
    for d in sorted(index):
        if d.count("/") > 1:
            continue
        info = index[d]
        label = "/" + d if d else "(root)"
        lines.append(f"{label}: {len(info['dirs'])} subdir(s), "
                     f"{len(info['files'])} file(s): "
                     + ", ".join(Path(f).name for f in info["files"][:8])
                     + (" ..." if len(info["files"]) > 8 else ""))
    return "\n".join(lines[:max_lines])


TONE_THEMED = ("Stay in the voice of the world described below; files are "
               "characters, calls are journeys between them.")
TONE_PLAIN = ("Ignore any theme. Narrate like a senior engineer onboarding a "
              "new teammate: direct, concrete, no fantasy.")


def entrypoint_evidence(root, index, budget):
    """Previews of likely entrypoint files, to help the LLM plan the journey."""
    special = {"package.json", "pyproject.toml", "makefile", "dockerfile",
               "setup.py", "manage.py"}
    stems = {"main", "app", "cli", "index", "__main__"}
    candidates = []
    for f in sorted({f for info in index.values() for f in info["files"]}):
        if f.count("/") > 1:
            continue
        p = Path(f)
        if p.name.lower() in special or p.stem.lower() in stems:
            candidates.append(f)
    by_size = sorted((f for f in index[""]["files"] if f not in candidates),
                     key=lambda f: -((root / f).stat().st_size
                                     if (root / f).exists() else 0))
    candidates.extend(by_size[:max(0, 2 - len(candidates))])
    parts, used = [], 0
    for f in candidates:
        if used >= budget:
            break
        block = f"--- excerpt of {f} ---\n" + preview_file(
            root / f, min(2500, budget - used)) + "\n"
        parts.append(block)
        used += len(block)
    return "".join(parts) or "(no obvious entrypoint files found)"


def normalize_stops(raw_list, index):
    all_files = {f for info in index.values() for f in info["files"]}
    stops = []
    for s in raw_list or []:
        if not isinstance(s, dict) or not str(s.get("title", "")).strip():
            continue
        files = [f for f in (s.get("files") or [])
                 if isinstance(f, str) and f in all_files][:6]
        stops.append({"title": str(s["title"]).strip(),
                      "action": str(s.get("action", "")).strip(),
                      "files": files,
                      "why": str(s.get("why", "")).strip()})
    return stops


def plan_journey(cfg, args, root, index):
    ui(c(f"  🧭 Charting the journey through {root.name}...", BOLD))
    mapping = build_mapping(args, extra={
        "name": root.name, "tree": tree_summary(index),
        "readme": readme_excerpt(root),
        "contents": entrypoint_evidence(root, index, cfg.max_chars // 2)})
    raw = generate(cfg, get_skill("journey-plan"), mapping, echo=False)
    stops = normalize_stops(extract_json_array(raw), index)
    if len(stops) < 3:
        die("the model could not plan a journey — try again, --reroll, or a larger model")
    return stops


def stop_context(root, stop, is_git, max_chars):
    lines = []
    files = stop["files"]
    if files:
        per = min(6000, max(800, max_chars // len(files)))
        for f in files:
            lines.append(f"--- excerpt of {f} ---\n" + preview_file(root / f, per))
        if is_git:
            recent = git(str(root), ["log", "-n3", "--date=short",
                                     "--pretty=format:%h %ad %s", "--"] + files,
                         check=False).strip()
            if recent:
                lines.append("Recent history of these files:\n" + recent)
    else:
        lines.append("(no specific files at this stop — narrate from the "
                     "action and its purpose)")
    return "\n".join(lines)[:max_chars]


def itinerary_text(stops, pos, visited):
    lines = []
    for i, s in enumerate(stops):
        mark = "▶" if i == pos else ("✓" if i in visited else "·")
        lines.append(f"  {mark} {i + 1}. {s['title']}")
    return "\n".join(lines)


def cmd_explore(args):
    cfg = Config(args)
    root = Path(args.repo).resolve()
    if not root.is_dir():
        die(f"'{args.repo}' is not a directory")
    is_git = in_git_repo(str(root))
    index = build_world_index(root)
    if not index[""]["files"] and not index[""]["dirs"]:
        die("nothing to explore here — the directory is empty")
    state = load_world(root)
    profile = load_profile()
    grant_badge(profile, "world-walker")
    if args.reroll:
        state["theme"] = ""
        state["journey"] = []

    tone = TONE_PLAIN if args.plain else TONE_THEMED
    world = ""
    if not args.plain:
        if not state.get("theme"):
            ui(c(f"  🌍 Forging the world of {root.name}...", BOLD))
            mapping = build_mapping(args, extra={
                "name": root.name, "tree": tree_summary(index),
                "readme": readme_excerpt(root)})
            theme = generate(cfg, get_skill("world-intro"), mapping)
            if not cfg.stream:
                out(theme)
            state["theme"] = theme
            save_world(root, state)
        else:
            ui(c(f"  🌍 Returning to the world of {root.name}", BOLD))
            out(state["theme"])
        world = state["theme"]

    if not state.get("journey"):
        state["journey"] = plan_journey(cfg, args, root, index)
        state["journey_pos"] = 0
        state["visited_stops"] = []
        state["journey_done"] = False
        save_world(root, state)
    stops = state["journey"]
    total = len(stops)
    pos = min(int(state.get("journey_pos", 0) or 0), total - 1)
    visited = set(state.get("visited_stops", []))
    read = set(state.get("read_files", []))

    ui("")
    ui(c(f"  🧭 THE JOURNEY — how {root.name} is used, in {total} stops", BOLD))
    ui(itinerary_text(stops, pos, visited))

    stop_skill = get_skill("journey-stop")
    read_skill = get_skill("journey-read")
    last_prompt = ""
    last_narration = ""
    last_system = stop_skill.get("system") or DEFAULT_SYSTEM
    HINT = ("  [Enter]=next stop · b=back · r N=read file · a <question>=ask"
            " · m=itinerary · l=look again · x=exit")

    def narrate(i):
        nonlocal last_prompt, last_narration, last_system
        stop = stops[i]
        ui("")
        ui(c(f"  ▸ stop {i + 1}/{total} — {stop['title']}", MAGENTA))
        ctx = stop_context(root, stop, is_git, cfg.max_chars)
        mapping = build_mapping(args, extra={
            "world": world, "tone": tone, "title": stop["title"],
            "action": stop["action"], "why": stop["why"],
            "position": f"stop {i + 1} of {total}", "location": ctx})
        last_prompt = fill(stop_skill["template"], mapping)
        last_system = stop_skill.get("system") or DEFAULT_SYSTEM
        last_narration = generate(cfg, stop_skill, mapping)
        if not cfg.stream:
            out(last_narration)
        if i not in visited:
            visited.add(i)
            state["visited_stops"] = sorted(visited)
            award(profile, 5, "reached a journey stop")
            if len(visited) == total and not state.get("cartographer"):
                state["cartographer"] = True
                award(profile, 40, "visited every stop of the journey")
                grant_badge(profile, "cartographer")
            save_world(root, state)
            save_profile(profile)
        if stop["files"]:
            ui(c("  files here:  " + "  ".join(
                f"{j}) {f}" + ("" if f in read else " ✦")
                for j, f in enumerate(stop["files"], 1)), CYAN))
        ui(c(HINT, DIM))

    def read_file(f):
        nonlocal last_prompt, last_narration, last_system
        ui("")
        ui(c(f"  📖 {f}", MAGENTA))
        contents = preview_file(root / f, min(cfg.max_chars // 2, 8000))
        mapping = build_mapping(args, extra={
            "world": world, "tone": tone, "file": f, "contents": contents})
        last_prompt = fill(read_skill["template"], mapping)
        last_system = read_skill.get("system") or DEFAULT_SYSTEM
        last_narration = generate(cfg, read_skill, mapping)
        if not cfg.stream:
            out(last_narration)
        if f not in read:
            read.add(f)
            state["read_files"] = sorted(read)
            award(profile, 8, "heard a file's story")
            if len(read) >= 10:
                grant_badge(profile, "deep-diver")
            save_world(root, state)
            save_profile(profile)

    narrate(pos)
    while True:
        state["journey_pos"] = pos
        save_world(root, state)
        try:
            raw = input("  > ").strip()
        except EOFError:
            break
        low = raw.lower()
        if low in ("x", "exit", "quit"):
            break
        elif low in ("", "n", "next"):
            if pos + 1 < total:
                pos += 1
                narrate(pos)
            else:
                if not state.get("journey_done"):
                    state["journey_done"] = True
                    award(profile, 25, "completed the journey")
                    save_world(root, state)
                    save_profile(profile)
                ui(c("  🏁 The journey is complete — you have walked the path"
                     " a user walks through this software.", GREEN))
                ui(c("  b=back to revisit · r N=read · a <question> · x=exit", DIM))
        elif low == "b":
            if pos > 0:
                pos -= 1
                narrate(pos)
            else:
                ui(c("  you are at the first stop.", DIM))
        elif low == "l":
            narrate(pos)
        elif low == "m":
            ui(itinerary_text(stops, pos, visited))
        elif low.startswith("a") and (low == "a" or raw[1:2] == " "):
            question = raw[2:].strip()
            if not question:
                try:
                    question = input("  your question: ").strip()
                except EOFError:
                    break
            if question and last_narration:
                messages = [
                    {"role": "system", "content": last_system},
                    {"role": "user", "content": last_prompt},
                    {"role": "assistant", "content": last_narration},
                    {"role": "user", "content": question},
                ]
                chat(cfg, messages, stream=cfg.stream, echo=cfg.stream)
                award(profile, 5, "asked about the journey")
                save_profile(profile)
        elif low.startswith("r ") and low[2:].strip().isdigit():
            i = int(low[2:].strip()) - 1
            files = stops[pos]["files"]
            if 0 <= i < len(files):
                read_file(files[i])
            else:
                ui(c("  no such file at this stop.", YELLOW))
        else:
            ui(c("  ?" + HINT.lstrip(), DIM))
    state["journey_pos"] = pos
    save_world(root, state)
    save_profile(profile)
    ui("")
    ui(c("  🌍 The world remembers your travels.", BOLD))
    ui(c(f"  journey: {len(visited)}/{total} stops visited"
         f" · {len(read)} file stories heard", CYAN))
    show_rank_line(profile)


# --- profile / skills / doctor --------------------------------------------

def cmd_profile(args):
    if args.reset:
        if PROFILE_FILE.exists():
            PROFILE_FILE.unlink()
        ui("profile reset.")
        return
    p = load_profile()
    rank, _ = rank_for(p["xp"])
    ui("")
    ui(c("  ── COMMITLENS PROFILE ──", BOLD))
    show_rank_line(p)
    ui(f"  streak: {p.get('streak', 0)} day(s) · last active: {p.get('last_active') or 'never'}")
    total_q = p.get("questions_answered", 0)
    if total_q:
        pct = 100 * p.get("correct", 0) // total_q
        ui(f"  quizzes: {p.get('quizzes', 0)} taken · {p.get('correct', 0)}/{total_q} correct ({pct}%)")
    ui(f"  tour stops: {p.get('hunks_toured', 0)} · full tours: {p.get('tours_completed', 0)}"
       f" · papers: {p.get('papers', 0)} · questions asked: {p.get('asks', 0)}")
    if p.get("badges"):
        ui("  badges:")
        for b in p["badges"]:
            ui(c(f"    🏅 {BADGES.get(b, b)}", MAGENTA))
    ui("")
    ui(c("  Rank ladder:", DIM))
    for threshold, name in RANKS:
        marker = "▶" if name == rank else " "
        ui(c(f"   {marker} {threshold:>5} XP  {name}", DIM if name != rank else CYAN))


def cmd_skills(args):
    skills = load_skills()
    if not skills:
        die("no skills found. Expected a 'skills/' directory next to commitlens.py")
    ui(c("  Available skills (prompt templates):", BOLD))
    for name in sorted(skills):
        s = skills[name]
        ui(f"   {c(name.ljust(12), CYAN)} {s.get('description', '')}")
        ui(c(f"   {''.ljust(12)} {s['path']}", DIM))
    ui("")
    ui(c("  Add your own: drop a .md file in any of these directories:", DIM))
    for d in [SCRIPT_DIR / 'skills', CONFIG_DIR / 'skills', Path('.') / '.commitlens' / 'skills']:
        ui(c(f"    {d}", DIM))


def cmd_doctor(args):
    cfg = Config(args)
    ui(c("  ── COMMITLENS DOCTOR ──", BOLD))
    ui(f"  python:     {sys.version.split()[0]}")
    try:
        gv = subprocess.run(["git", "--version"], capture_output=True, text=True)
        ui(f"  git:        {gv.stdout.strip() or c('NOT FOUND', RED)}")
    except FileNotFoundError:
        ui(f"  git:        {c('NOT FOUND (git modes unavailable; --diff-file still works)', RED)}")
    ui(f"  repo:       {'yes' if in_git_repo(args.repo) else c('not a git repository here', YELLOW)}")
    ui(f"  config:     {CONFIG_FILE if CONFIG_FILE.exists() else c(str(CONFIG_FILE) + ' (not created yet)', DIM)}")
    ui(f"  base_url:   {cfg.base_url}")
    ui(f"  model:      {cfg.model}")
    ui(f"  max_chars:  {cfg.max_chars}")
    skills = load_skills()
    ui(f"  skills:     {len(skills)} loaded ({', '.join(sorted(skills)) or 'none'})")
    ui("")
    ui("  contacting LLM server...")
    try:
        req = urllib.request.Request(cfg.base_url + "/models",
                                     headers={"Authorization": f"Bearer {cfg.api_key}"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            body = json.loads(resp.read().decode("utf-8", "replace"))
        models = [m.get("id", "?") for m in (body.get("data") or [])]
        ui(c(f"  ✔ server reachable at {cfg.base_url}", GREEN))
        if not models:
            ui(c("  ⚠ server reports NO models installed.", YELLOW))
            ui(c(f"    For Ollama, pull one, e.g.:  ollama pull {cfg.model}", YELLOW))
        elif cfg.model in models:
            ui(c(f"  ✔ model '{cfg.model}' is available", GREEN))
        else:
            ui(c(f"  ⚠ model '{cfg.model}' not in server's list.", YELLOW))
            ui(c(f"    available: {', '.join(models[:15])}", YELLOW))
            ui(c(f"    fix: export CLENS_MODEL=<one-of-the-above>  (or pull '{cfg.model}')", YELLOW))
    except Exception as e:
        ui(c(f"  ✘ cannot reach {cfg.base_url} — {e}", RED))
        ui(c("    Start your server (Ollama: `ollama serve`; LM Studio: enable local server)", RED))
        ui(c("    or point elsewhere:  export CLENS_BASE_URL=http://host:port/v1", RED))
    ui("")
    ui(c("  Tip: save per-machine settings in " + str(CONFIG_FILE), DIM))
    ui(c('       e.g. {"base_url": "http://192.168.1.5:1234/v1", "model": "gemma-4-31b"}', DIM))

# ---------------------------------------------------------------------------
# CLI wiring
# ---------------------------------------------------------------------------

def add_common(parser, with_target=True):
    if with_target:
        parser.add_argument("target", nargs="?", default="HEAD",
                            help="commit-ish to analyze (default HEAD); A..B ranges work too")
    parser.add_argument("--staged", action="store_true", help="analyze staged changes")
    parser.add_argument("--working", action="store_true", help="analyze uncommitted working-tree changes")
    parser.add_argument("--range", help="analyze a commit range, e.g. main..feature")
    parser.add_argument("--diff-file", metavar="FILE", help="analyze a raw diff file ('-' = stdin)")
    parser.add_argument("--repo", default=".", help="path to the git repository (default: cwd)")
    parser.add_argument("--model", help="override model name")
    parser.add_argument("--base-url", help="override server base URL")
    parser.add_argument("--api-key", help="override API key")
    parser.add_argument("--max-chars", type=int, help="max diff characters sent to the model")
    parser.add_argument("--temperature", type=float, help="sampling temperature")
    parser.add_argument("--audience", help="who the explanation is for (default: experienced developer)")
    parser.add_argument("--note", help="extra context to give the model")
    parser.add_argument("--no-stream", action="store_true", help="wait for full response instead of streaming")
    parser.add_argument("--out", metavar="FILE", help="also save the output to FILE")


def main():
    parser = argparse.ArgumentParser(
        prog="commitlens",
        description="Understand every change to your code, powered by your own local LLM.",
        epilog="Run `commitlens doctor` first on a new machine.")
    parser.add_argument("--version", action="version", version=f"commitlens {VERSION}")
    sub = parser.add_subparsers(dest="cmd")

    specs = [
        ("explain", "Plain-English explanation of a change", cmd_explain),
        ("eli5", "Explain the change like I'm five (analogies, no jargon)", cmd_eli5),
        ("story", "The change retold as a short adventure story", cmd_story),
        ("review", "What a human should double-check: risks, bugs, missing tests", cmd_review),
        ("paper", "Academic-style paper about the change (saved to your library)", cmd_paper),
        ("flashcards", "Study flashcards from the change (saved to your library)", cmd_flashcards),
    ]
    for name, help_text, _fn in specs:
        p = sub.add_parser(name, help=help_text)
        add_common(p)

    p_ask = sub.add_parser("ask", help="Ask any question about a change")
    p_ask.add_argument("question", help="your question, in quotes")
    add_common(p_ask)

    p_run = sub.add_parser("run", help="Run any custom skill by name")
    p_run.add_argument("skill", help="skill name (see `commitlens skills`)")
    add_common(p_run)

    p_quiz = sub.add_parser("quiz", help="Interactive quiz about a change (earn XP)")
    p_quiz.add_argument("--n", type=int, default=5, help="number of questions (default 5)")
    p_quiz.add_argument("--print", action="store_true",
                        help="print questions+answers instead of playing")
    add_common(p_quiz)

    p_tour = sub.add_parser("tour", help="Guided hunk-by-hunk walkthrough (earn XP)")
    p_tour.add_argument("--auto", action="store_true",
                        help="non-interactive: print the whole tour")
    add_common(p_tour)

    p_explore = sub.add_parser("explore",
                               help="Guided walkthrough of how the repository is actually used (earn XP)")
    p_explore.add_argument("--reroll", action="store_true",
                           help="forge a fresh world theme and journey for this repository")
    p_explore.add_argument("--plain", action="store_true",
                           help="plain technical narration (no adventure theme)")
    add_common(p_explore, with_target=False)

    p_digest = sub.add_parser("digest", help="Briefing on a series of commits")
    p_digest.add_argument("--last", type=int, default=10, help="number of recent commits (default 10)")
    p_digest.add_argument("--since", help="e.g. '2 weeks ago'")
    add_common(p_digest, with_target=False)

    p_profile = sub.add_parser("profile", help="Your XP, rank, badges, and stats")
    p_profile.add_argument("--reset", action="store_true", help="delete your profile")

    sub.add_parser("skills", help="List available skills (prompt templates)")

    p_doc = sub.add_parser("doctor", help="Check server, model, git, and config")
    add_common(p_doc, with_target=False)

    args = parser.parse_args()
    handlers = {name: fn for name, _h, fn in specs}
    handlers.update({"ask": cmd_ask, "run": cmd_run, "quiz": cmd_quiz,
                     "tour": cmd_tour, "explore": cmd_explore, "digest": cmd_digest,
                     "profile": cmd_profile, "skills": cmd_skills,
                     "doctor": cmd_doctor})
    if not args.cmd:
        parser.print_help()
        sys.exit(0)
    try:
        handlers[args.cmd](args)
    except KeyboardInterrupt:
        ui("\ninterrupted.")
        sys.exit(130)


if __name__ == "__main__":
    main()
