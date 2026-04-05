"""Configuration schema and loader for AutoCommit."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

GroupingStrategy = Literal["similarity", "component", "filetype", "directory", "ai"]

WEEKDAY_MAP: dict[str, int] = {
    "mon": 0,
    "tue": 1,
    "wed": 2,
    "thu": 3,
    "fri": 4,
    "sat": 5,
    "sun": 6,
}


@dataclass
class Committer:
    """A git committer identity."""

    name: str
    email: str


@dataclass
class ScheduleConfig:
    """Controls which days commits are created and how they are distributed."""

    # Days of the week on which commits are allowed (e.g. ["mon", "wed", "fri"])
    days: list[str] = field(default_factory=lambda: ["mon", "tue", "wed", "thu", "fri"])
    # Time range within those days (24-h format "HH:MM")
    time_start: str = "09:00"
    time_end: str = "17:00"
    # Optional calendar range (inclusive) for generated commit timestamps (YYYY-MM-DD)
    start_date: str | None = None
    end_date: str | None = None
    # If True, only one commit is scheduled per day total (authors rotate day-to-day).
    # If False, schedule up to one commit per author per day.
    one_author_per_day: bool = False
    # Maximum number of commits to schedule per day.
    # - With one_author_per_day=False: applies per author (default behavior = 1/author/day).
    # - With one_author_per_day=True: applies to the whole day total.
    commits_per_day: int = 1
    # Whether to randomise timestamps within the window for each commit
    randomise_times: bool = True
    # If True, merge commit groups as needed so all changed files fit in the
    # schedulable slots inside the configured date range.
    fit_groups_to_date_range: bool = False

    def weekday_ints(self) -> list[int]:
        """Return sorted ``datetime.weekday()`` ints for the configured days."""
        return sorted(WEEKDAY_MAP[d.lower()[:3]] for d in self.days)


@dataclass
class AIConfig:
    """Settings for the local OpenAI-compatible AI backend."""

    base_url: str = "http://localhost:4141"
    model: str = "gpt-4.1"
    # Optional override for file-grouping tasks. Falls back to ``model`` when unset.
    grouping_model: str | None = None
    # Optional override for commit-message generation. Falls back to ``model`` when unset.
    commit_model: str | None = None
    # Max tokens for the generated message
    max_tokens: int = 300
    temperature: float = 0.4


@dataclass
class AutoCommitConfig:
    """Top-level configuration."""

    ai: AIConfig = field(default_factory=AIConfig)
    # Optional repository path. If omitted, current working directory is used.
    repo_path: str | None = None
    grouping: GroupingStrategy = "component"
    # User description of the project / what the changes are about (used by 'ai' strategy)
    description: str = ""
    # Extra instruction for the AI on how to group files (used by 'ai' strategy)
    grouping_prompt: str = ""
    committers: list[Committer] = field(default_factory=list)
    schedule: ScheduleConfig = field(default_factory=ScheduleConfig)
    # If True, stage + commit immediately; if False, do a dry-run
    dry_run: bool = False
    # Maximum number of files per commit group (0 = unlimited)
    max_files_per_group: int = 0

    # ------------------------------------------------------------------
    # Serialisation helpers
    # ------------------------------------------------------------------
    @staticmethod
    def from_dict(data: dict) -> "AutoCommitConfig":
        """Build a config from a plain dict (e.g. parsed JSON/YAML)."""
        ai_data = data.get("ai", {})
        ai = AIConfig(
            **{k: v for k, v in ai_data.items() if k in AIConfig.__dataclass_fields__}
        )

        sched_data = data.get("schedule", {})
        sched = ScheduleConfig(
            **{
                k: v
                for k, v in sched_data.items()
                if k in ScheduleConfig.__dataclass_fields__
            }
        )

        committers = [Committer(**c) for c in data.get("committers", [])]

        return AutoCommitConfig(
            ai=ai,
            repo_path=data.get("repo_path"),
            grouping=data.get("grouping", "component"),
            description=data.get("description", ""),
            grouping_prompt=data.get("grouping_prompt", ""),
            committers=committers,
            schedule=sched,
            dry_run=data.get("dry_run", False),
            max_files_per_group=data.get("max_files_per_group", 0),
        )

    @staticmethod
    def from_file(path: Path) -> "AutoCommitConfig":
        """Load config from a JSON file."""
        with open(path) as f:
            return AutoCommitConfig.from_dict(json.load(f))

    def to_dict(self) -> dict:
        """Serialise config to a plain dict."""
        import dataclasses

        return dataclasses.asdict(self)
