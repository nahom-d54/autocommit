# AutoCommit — AI-Powered Git Commit Automation

Automatically analyse changed files in a git repo, group them intelligently, generate conventional-commit messages via a **local OpenAI-compatible AI** (LM Studio, Ollama, LocalAI …), and commit with configurable author identities and schedules.

---

## Features

| Feature                         | Description                                                                                            |
| ------------------------------- | ------------------------------------------------------------------------------------------------------ |
| **AI commit messages**          | Uses a local OpenAI-compatible API to write Conventional Commit messages from diffs                    |
| **Smart file grouping**         | 5 strategies: `component` · `similarity` · `ai` (Pydantic structured) · `filetype` · `directory`       |
| **Multiple committers**         | Round-robin across any number of `name:email` identities                                               |
| **Scheduled commits**           | Pick allowed days (e.g. `mon,wed,fri`) and a time window — timestamps are randomised within the window |
| **Dry-run mode**                | Preview the full plan before touching your repo                                                        |
| **Config file + CLI overrides** | JSON config with every option overridable via flags                                                    |

---

## Quick Start

```bash
# 1. Install
pip install -e .

# 2. Start your local AI (e.g. LM Studio on port 1234)

# 3. Run a dry-run to preview
autocommit --dry-run

# 4. Run for real
autocommit
```

---

## Installation

```bash
# Clone & install in editable mode
cd automations
pip install -e .
```

Runtime dependencies are [openai](https://github.com/openai/openai-python) and [pydantic](https://docs.pydantic.dev/) — no API key required for local servers.

---

## Usage

```
autocommit [OPTIONS]
```

### Core Options

| Flag                      | Default     | Description                                                   |
| ------------------------- | ----------- | ------------------------------------------------------------- |
| `-c, --config FILE`       | —           | Path to a JSON config file                                    |
| `--repo-path PATH`        | cwd         | Target git repository path                                    |
| `-g, --grouping STRATEGY` | `component` | `component` · `similarity` · `ai` · `filetype` · `directory`  |
| `--description TEXT`      | —           | Project / change description for the `ai` grouping strategy   |
| `--grouping-prompt TEXT`  | —           | Extra AI instruction for how to group files (`--grouping ai`) |
| `--dry-run`               | off         | Preview the commit plan without writing                       |
| `--max-files-per-group N` | unlimited   | Split large groups into chunks of N                           |
| `-v, --verbose`           | off         | Debug logging                                                 |

```bash
# Run from anywhere and target a specific repo
autocommit --repo-path "C:/Users/nahom/Desktop/my-project" --dry-run
```

### AI Settings

| Flag                  | Default                    | Description                                                     |
| --------------------- | -------------------------- | --------------------------------------------------------------- |
| `--ai-url URL`        | `http://localhost:1234/v1` | OpenAI-compatible base URL                                      |
| `--ai-model NAME`     | `local-model`              | Base model used when role-specific overrides are not provided   |
| `--ai-grouping-model` | falls back to `--ai-model` | Model used for AI grouping (`similarity` / `ai` grouping modes) |
| `--ai-commit-model`   | falls back to `--ai-model` | Model used for commit-message generation                        |
| `--ai-max-tokens N`   | `300`                      | Max response tokens                                             |
| `--ai-temperature F`  | `0.4`                      | Sampling temperature                                            |

```bash
# Use a smaller/cheaper model for grouping and a stronger one for commit messages
autocommit \
  --ai-model gpt-5.2 \
  --ai-grouping-model gpt-4.1-mini \
  --ai-commit-model gpt-5.2
```

### Committers

```bash
# Single committer
autocommit --committer "Alice Dev:alice@example.com"

# Multiple — assigned round-robin to commit groups
autocommit \
  --committer "Alice Dev:alice@example.com" \
  --committer "Bob Eng:bob@example.com" \
  --committer "Carol QA:carol@example.com"
```

### Schedule

| Flag                         | Default               | Description                                                         |
| ---------------------------- | --------------------- | ------------------------------------------------------------------- |
| `--days DAYS`                | `mon,tue,wed,thu,fri` | Comma-separated weekdays                                            |
| `--time-start HH:MM`         | `09:00`               | Start of daily commit window                                        |
| `--time-end HH:MM`           | `17:00`               | End of daily commit window                                          |
| `--start-date DATE`          | now                   | Earliest commit date (inclusive, `YYYY-MM-DD`)                      |
| `--end-date DATE`            | open-ended            | Latest commit date (inclusive, `YYYY-MM-DD`)                        |
| `--one-author-per-day`       | off                   | Force one commit/day total; rotate authors by day                   |
| `--commits-per-day N`        | `1`                   | Max commits/day (per author by default, total with one-author mode) |
| `--no-randomise`             | off                   | Place commits at evenly-spaced times instead of random              |
| `--fit-groups-to-date-range` | off                   | Rebalance groups (merge/split) to fit schedulable date-window slots |

```bash
# Commit only on Mon/Wed/Fri between 10am and 4pm
autocommit --days mon,wed,fri --time-start 10:00 --time-end 16:00

# Bound author/committer dates to a calendar window
autocommit --start-date 2026-01-01 --end-date 2026-03-31

# Default mode with multiple committers: up to one commit per author per day
autocommit --start-date 2026-03-01 --end-date 2026-03-07 \
  --committer "Alice:alice@example.com" \
  --committer "Bob:bob@example.com"

# Alternate mode: exactly one commit per day total, authors rotate by day
autocommit --one-author-per-day \
  --committer "Alice:alice@example.com" \
  --committer "Bob:bob@example.com"

# More natural history: allow multiple commits per author each day
autocommit --commits-per-day 3 \
  --committer "Alice:alice@example.com"

# If the date window is tight, merge groups to fit it instead of skipping overflow groups
autocommit --start-date 2026-03-01 --end-date 2026-03-03 \
  --fit-groups-to-date-range
```

If the configured date window cannot fit all groups, AutoCommit now commits only the
schedulable groups and reports the skipped ones (it does not crash).

With `--fit-groups-to-date-range`, AutoCommit rebalances adjacent groups so every changed
file is still committed within the available date-window capacity:

- If there are too many groups for the configured window, groups are merged.
- If there are too few groups for the available slots, larger groups are split.

---

## Config File

You can store all settings in a JSON file instead of passing flags every time. See [`autocommit.example.json`](autocommit.example.json) for the full schema.

```json
{
  "ai": {
    "base_url": "http://localhost:1234/v1",
    "model": "local-model",
    "grouping_model": null,
    "commit_model": null,
    "max_tokens": 300,
    "temperature": 0.4
  },
  "repo_path": "C:/Users/nahom/Desktop/my-project",
  "grouping": "ai",
  "description": "E-commerce platform with React frontend and FastAPI backend",
  "grouping_prompt": "Prefer small commits grouped by feature slices and migration safety.",
  "committers": [
    { "name": "Alice Developer", "email": "alice@example.com" },
    { "name": "Bob Engineer", "email": "bob@example.com" }
  ],
  "schedule": {
    "days": ["mon", "wed", "fri"],
    "time_start": "09:00",
    "time_end": "17:00",
    "start_date": "2026-01-01",
    "end_date": "2026-03-31",
    "one_author_per_day": false,
    "commits_per_day": 2,
    "randomise_times": true,
    "fit_groups_to_date_range": false
  },
  "dry_run": false,
  "max_files_per_group": 0
}
```

Then run:

```bash
autocommit -c autocommit.json
```

CLI flags override config-file values.

---

## Grouping Strategies

### `component` (default)

Groups files by the first two path segments, treating them as logical components.

```
src/auth/login.py  ─┐
src/auth/utils.py   ┘ → group "src/auth"
src/api/routes.py  ─── → group "src/api"
```

### `similarity`

Sends file previews to the AI and asks it to cluster by semantic similarity and purpose. Best for large mixed changesets.

### `filetype`

Groups by file extension (`.py`, `.ts`, `.css`, etc.).

### `directory`

Groups by the top-level directory only.

### `ai` (Pydantic-structured)

The most intelligent strategy. You provide a `--description` (and optionally `--grouping-prompt`) and the AI receives:

- Your description
- The full folder structure (gitignored files excluded)
- Content previews of each changed file

The AI returns a **Pydantic-validated** response with labelled groups and reasoning. Uses OpenAI structured outputs (`response_format`) when supported, with automatic JSON fallback.

```bash
autocommit --grouping ai --description "E-commerce platform with React frontend and FastAPI backend" --dry-run

# Optional extra guidance to steer grouping style
autocommit --grouping ai \
  --description "E-commerce platform with React frontend and FastAPI backend" \
  --grouping-prompt "Prefer small, reviewable commits by user flow" \
  --dry-run
```

The Pydantic schema enforces:

```python
class FileGroup(BaseModel):
    label: str    # e.g. "auth-module"
    files: list[str]
    reason: str   # why these files belong together

class AIGroupingResponse(BaseModel):
    groups: list[FileGroup]
```

---

## How It Works

1. **Discover** all changed files (staged + unstaged + untracked) via `git`.
2. **Group** them using the chosen strategy.
3. **Generate** a conventional-commit message for each group by sending diffs to the local AI.
4. **Assign** committer identities round-robin from the configured list.
5. **Schedule** commit timestamps across the configured days/time window.

- Default: up to 1 commit per author per day
- With `--commits-per-day N`: up to N commits per author per day
- With `--one-author-per-day`: daily cap becomes total/day (still controlled by `--commits-per-day`)

6. **Execute** `git add` + `git commit` for each group (or print the plan in dry-run mode).

---

## Requirements

- Python ≥ 3.12
- Git
- A local OpenAI-compatible API server (LM Studio, Ollama with `--api`, LocalAI, etc.)
