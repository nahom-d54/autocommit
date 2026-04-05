"""CLI entry-point for AutoCommit."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from autocommit.committer import plan_and_execute
from autocommit.config import AutoCommitConfig, Committer


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="autocommit",
        description=(
            "AI-powered git commit automation. Analyses changed files, groups them "
            "intelligently, generates commit messages via a local AI, and commits "
            "with configurable author identities and schedules."
        ),
    )

    # --- Config file ---
    p.add_argument(
        "-c",
        "--config",
        type=Path,
        default=None,
        help="Path to a JSON config file. CLI flags override config-file values.",
    )
    p.add_argument(
        "--repo-path",
        type=Path,
        default=None,
        help="Path to the target git repository (default: current working directory).",
    )

    # --- Grouping ---
    p.add_argument(
        "-g",
        "--grouping",
        choices=["component", "similarity", "filetype", "directory", "ai"],
        default=None,
        help="How to group changed files into commits (default: component). 'ai' uses Pydantic-structured AI output.",
    )

    # --- AI ---
    ai_group = p.add_argument_group("AI settings")
    ai_group.add_argument(
        "--ai-url",
        default=None,
        help="Base URL of the OpenAI-compatible API (default: http://localhost:1234/v1).",
    )
    ai_group.add_argument("--ai-model", default=None, help="Model name to use.")
    ai_group.add_argument(
        "-agm",
        "--ai-grouping-model",
        default="gpt-5.2",
        help=(
            "Model override for file grouping tasks. "
            "Falls back to --ai-model when omitted."
        ),
    )
    ai_group.add_argument(
        "-acm",
        "--ai-commit-model",
        default="gpt-4.1",
        help=(
            "Model override for commit-message generation. "
            "Falls back to --ai-model when omitted."
        ),
    )
    ai_group.add_argument(
        "--ai-max-tokens", type=int, default=None, help="Max tokens for AI response."
    )
    ai_group.add_argument(
        "--ai-temperature", type=float, default=None, help="Sampling temperature."
    )

    # --- Committers ---
    p.add_argument(
        "--committer",
        action="append",
        metavar="NAME:EMAIL",
        default=None,
        help=(
            "Committer identity as 'Name:email@example.com'. "
            "Can be specified multiple times for round-robin assignment."
        ),
    )

    # --- Schedule ---
    sched = p.add_argument_group("Schedule")
    sched.add_argument(
        "--days",
        default=None,
        help="Comma-separated days for commits, e.g. 'mon,wed,fri'.",
    )
    sched.add_argument(
        "--time-start",
        default=None,
        help="Start of daily window (HH:MM, 24h). Default 09:00.",
    )
    sched.add_argument(
        "--time-end",
        default=None,
        help="End of daily window (HH:MM, 24h). Default 17:00.",
    )
    sched.add_argument(
        "--start-date",
        default=None,
        help="Earliest commit date (YYYY-MM-DD, inclusive).",
    )
    sched.add_argument(
        "--end-date",
        default=None,
        help="Latest commit date (YYYY-MM-DD, inclusive).",
    )
    sched.add_argument(
        "--one-author-per-day",
        action="store_true",
        help=(
            "Schedule only one commit per day total (authors rotate across days). "
            "Default allows up to one commit per author per day."
        ),
    )
    sched.add_argument(
        "--commits-per-day",
        type=int,
        default=None,
        help=(
            "Maximum commits per day. In default mode this is per author; "
            "with --one-author-per-day it is the total daily cap."
        ),
    )

    sched.add_argument(
        "--no-randomise",
        action="store_true",
        help="Disable time randomisation within the daily window.",
    )
    sched.add_argument(
        "--fit-groups-to-date-range",
        action="store_true",
        help=(
            "Rebalance groups to the bounded date-window capacity by merging overflow "
            "groups or splitting oversized groups."
        ),
    )

    # --- Description (for 'ai' grouping) ---
    p.add_argument(
        "--description",
        default=None,
        help=(
            "Project / change description given to the AI for grouping. "
            "Can be a plain string or a path to a text/markdown file. "
            "Used with --grouping ai. The AI also receives the folder structure."
        ),
    )
    p.add_argument(
        "--grouping-prompt",
        default=None,
        help=(
            "Additional instruction for AI grouping behaviour (used with --grouping ai). "
            "Can be a plain string or a path to a text/markdown file."
        ),
    )

    # --- Misc ---
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview the plan without actually committing.",
    )
    p.add_argument(
        "--max-files-per-group",
        type=int,
        default=None,
        help="Cap on files per commit group.",
    )
    p.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")

    return p


def resolve_text_or_file(value: str) -> str:
    """Return text from either a literal string or a file path.

    If *value* is the path to an existing file, the file contents are returned.
    Otherwise *value* is treated as a literal string.
    """
    candidate = Path(value)
    if candidate.exists() and candidate.is_file():
        return candidate.read_text(encoding="utf-8").strip()
    return value


def parse_committers(raw: list[str] | None) -> list[Committer]:
    """Parse ``NAME:EMAIL`` strings into ``Committer`` objects."""
    if not raw:
        return []
    result: list[Committer] = []
    for entry in raw:
        if ":" not in entry:
            print(
                f"Error: --committer value must be 'Name:email', got: {entry!r}",
                file=sys.stderr,
            )
            sys.exit(1)
        name, email = entry.split(":", 1)
        result.append(Committer(name=name.strip(), email=email.strip()))
    return result


def merge_config(cfg: AutoCommitConfig, args: argparse.Namespace) -> AutoCommitConfig:
    """Overlay CLI flags onto a loaded (or default) config."""
    if args.repo_path:
        cfg.repo_path = str(args.repo_path)

    if args.grouping:
        cfg.grouping = args.grouping

    # AI
    if args.ai_url:
        cfg.ai.base_url = args.ai_url
    if args.ai_model:
        cfg.ai.model = args.ai_model
    if args.ai_grouping_model:
        cfg.ai.grouping_model = args.ai_grouping_model
    if args.ai_commit_model:
        cfg.ai.commit_model = args.ai_commit_model
    if args.ai_max_tokens is not None:
        cfg.ai.max_tokens = args.ai_max_tokens
    if args.ai_temperature is not None:
        cfg.ai.temperature = args.ai_temperature

    # Committers
    cli_committers = parse_committers(args.committer)
    if cli_committers:
        cfg.committers = cli_committers

    # Schedule
    if args.days:
        cfg.schedule.days = [d.strip() for d in args.days.split(",")]
    if args.time_start:
        cfg.schedule.time_start = args.time_start
    if args.time_end:
        cfg.schedule.time_end = args.time_end
    if args.start_date:
        cfg.schedule.start_date = args.start_date
    if args.end_date:
        cfg.schedule.end_date = args.end_date
    if args.one_author_per_day:
        cfg.schedule.one_author_per_day = True
    if args.commits_per_day is not None:
        if args.commits_per_day < 1:
            print("Error: --commits-per-day must be >= 1", file=sys.stderr)
            sys.exit(1)
        cfg.schedule.commits_per_day = args.commits_per_day
    if args.no_randomise:
        cfg.schedule.randomise_times = False
    if args.fit_groups_to_date_range:
        cfg.schedule.fit_groups_to_date_range = True

    # Description (plain string or path to a file)
    if args.description:
        cfg.description = resolve_text_or_file(args.description)
    if args.grouping_prompt:
        cfg.grouping_prompt = resolve_text_or_file(args.grouping_prompt)

    # Misc
    if args.dry_run:
        cfg.dry_run = True
    if args.max_files_per_group is not None:
        cfg.max_files_per_group = args.max_files_per_group

    return cfg


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # Logging
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)-8s %(message)s",
    )

    # Load config
    if args.config and args.config.exists():
        cfg = AutoCommitConfig.from_file(args.config)
    else:
        cfg = AutoCommitConfig()

    cfg = merge_config(cfg, args)

    # Summary
    log = logging.getLogger("autocommit")
    grouping_model = cfg.ai.grouping_model or cfg.ai.model
    commit_model = cfg.ai.commit_model or cfg.ai.model

    log.info("Strategy   : %s", cfg.grouping)
    log.info("Repo path  : %s", cfg.repo_path or str(Path.cwd()))
    log.info("AI backend : %s", cfg.ai.base_url)
    if grouping_model == commit_model:
        log.info("AI model   : %s", grouping_model)
    else:
        log.info("AI models  : grouping=%s  commit=%s", grouping_model, commit_model)
    log.info(
        "Committers : %s",
        ", ".join(f"{c.name} <{c.email}>" for c in cfg.committers) or "(git default)",
    )
    log.info(
        "Schedule   : %s  %s–%s",
        ",".join(cfg.schedule.days),
        cfg.schedule.time_start,
        cfg.schedule.time_end,
    )
    log.info(
        "Date range : %s → %s",
        cfg.schedule.start_date or "(auto: now)",
        cfg.schedule.end_date or "(open-ended)",
    )
    log.info(
        "Day mode   : %s",
        f"up to {cfg.schedule.commits_per_day} commit(s)/day total (rotate authors)"
        if cfg.schedule.one_author_per_day
        else f"up to {cfg.schedule.commits_per_day} commit(s)/author/day",
    )
    log.info(
        "Fit groups : %s",
        "on" if cfg.schedule.fit_groups_to_date_range else "off",
    )
    log.info("Dry-run    : %s", cfg.dry_run)
    log.info("")

    results = plan_and_execute(cfg)

    # Print summary
    ok = [r for r in results if not r.error and not r.dry_run and not r.skipped]
    dry = [r for r in results if r.dry_run]
    skipped = [r for r in results if r.skipped]
    fail = [r for r in results if r.error]

    if dry:
        print(f"\n{'=' * 60}")
        print(f"DRY-RUN PLAN  ({len(dry)} commit(s))")
        print(f"{'=' * 60}")
        for r in dry:
            p = r.plan
            print(f"\n  Group : {p.group_label}")
            print(f"  Files : {', '.join(p.files)}")
            print(f"  Msg   : {p.message}")
            print(f"  Author: {p.author_name} <{p.author_email}>")
            print(f"  Date  : {p.date_iso}")

    if ok:
        print(f"\nSuccessfully created {len(ok)} commit(s):")
        for r in ok:
            print(f"  {r.commit_hash}  {r.plan.message.split(chr(10))[0]}")

    if fail:
        print(f"\n{len(fail)} commit(s) FAILED:", file=sys.stderr)
        for r in fail:
            print(f"  [{r.plan.group_label}] {r.error}", file=sys.stderr)
        return 1

    if skipped:
        print(f"\nSkipped {len(skipped)} commit group(s) due to schedule capacity:")
        for r in skipped:
            print(f"  [{r.plan.group_label}] {r.skip_reason}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
