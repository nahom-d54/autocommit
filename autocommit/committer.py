"""Orchestrator – ties together grouping, AI, scheduling, and git operations."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from autocommit.config import AIConfig, AutoCommitConfig, Committer

from autocommit.ai import AIClient
from autocommit.git_utils import (
    commit,
    get_changed_files,
    get_file_diff,
    stage_files,
)
from autocommit.grouper import group_files
from autocommit.scheduler import generate_commit_dates

log = logging.getLogger(__name__)


@dataclass
class CommitPlan:
    """A single planned commit."""

    group_label: str
    files: list[str]
    message: str = ""
    author_name: str = ""
    author_email: str = ""
    date_iso: str = ""


@dataclass
class CommitResult:
    """Result of executing a planned commit."""

    plan: CommitPlan
    commit_hash: str = ""
    error: str = ""
    dry_run: bool = False
    skipped: bool = False
    skip_reason: str = ""


def plan_and_execute(cfg: "AutoCommitConfig") -> list[CommitResult]:
    """Main entry-point.

    1. Discover changed files.
    2. Group them according to the chosen strategy.
    3. Generate AI commit messages for each group.
    4. Assign committer identities and dates.
    5. Execute (or dry-run) each commit.
    """
    cwd = Path(cfg.repo_path).expanduser().resolve() if cfg.repo_path else Path.cwd()
    if not cwd.exists() or not cwd.is_dir():
        raise ValueError(f"Repository path does not exist or is not a directory: {cwd}")

    grouping_ai, commit_message_ai = _build_ai_clients(cfg)

    # ---- Step 1: discover files ----
    files = get_changed_files(cwd=cwd)
    if not files:
        log.info("No changed files found – nothing to do.")
        return []

    log.info("Found %d changed file(s).", len(files))

    # ---- Step 2: group ----
    groups = group_files(
        files,
        strategy=cfg.grouping,
        ai_client=grouping_ai,
        cwd=cwd,
        max_per_group=cfg.max_files_per_group,
        description=cfg.description,
        grouping_prompt=cfg.grouping_prompt,
    )
    log.info("Grouped into %d commit(s).", len(groups))

    committers = cfg.committers or _default_committers()

    if cfg.schedule.fit_groups_to_date_range and groups:
        if cfg.schedule.end_date:
            initial_group_count = len(groups)
            schedulable_slots = len(
                generate_commit_dates(
                    len(files),
                    cfg.schedule,
                    num_authors=len(committers),
                )
            )
            target_group_count = min(len(files), schedulable_slots)

            if target_group_count <= 0:
                groups = {}
                log.warning(
                    "Date-range fit enabled but no schedulable slots were found in the configured range."
                )
            elif target_group_count < initial_group_count:
                groups = _merge_groups_to_capacity(groups, target_group_count)
                log.info(
                    "Date-range fit enabled: merged commit groups from %d to %d to match schedule capacity.",
                    initial_group_count,
                    len(groups),
                )
            elif target_group_count > initial_group_count:
                groups = _split_groups_to_capacity(groups, target_group_count)
                log.info(
                    "Date-range fit enabled: split commit groups from %d to %d to better use schedule capacity.",
                    initial_group_count,
                    len(groups),
                )
        else:
            log.debug(
                "Date-range fit enabled without schedule.end_date; skipping fit because capacity is unbounded."
            )

    # ---- Step 3: generate messages ----
    plans: list[CommitPlan] = []
    for label, group_files_list in groups.items():
        diffs = {f: get_file_diff(f, cwd=cwd) for f in group_files_list}
        msg = commit_message_ai.generate_commit_message(label, diffs)
        plans.append(CommitPlan(group_label=label, files=group_files_list, message=msg))
        log.info(
            "[%s] %s  (%d files)", label, msg.split("\n")[0], len(group_files_list)
        )

    # ---- Step 4: assign committers ----
    for i, plan in enumerate(plans):
        c = committers[i % len(committers)]
        plan.author_name = c.name
        plan.author_email = c.email

    # ---- Step 5: assign dates ----
    dates = generate_commit_dates(
        len(plans),
        cfg.schedule,
        num_authors=len(committers),
    )
    schedulable_count = min(len(plans), len(dates))
    executable_plans = plans[:schedulable_count]
    skipped_plans = plans[schedulable_count:]

    for plan, dt in zip(executable_plans, dates):
        plan.date_iso = dt.isoformat()

    if skipped_plans:
        log.warning(
            "Scheduling capacity reached: executing %d commit(s), skipping %d commit group(s).",
            len(executable_plans),
            len(skipped_plans),
        )

    # ---- Step 6: execute ----
    results: list[CommitResult] = []
    for plan in executable_plans:
        if cfg.dry_run:
            log.info(
                "[DRY-RUN] Would commit %d files as %s <%s> at %s",
                len(plan.files),
                plan.author_name,
                plan.author_email,
                plan.date_iso,
            )
            log.info("[DRY-RUN] Message: %s", plan.message)
            results.append(CommitResult(plan=plan, dry_run=True))
        else:
            try:
                # Reset index first so we only stage this group's files
                stage_files(plan.files, cwd=cwd)
                h = commit(
                    message=plan.message,
                    author_name=plan.author_name,
                    author_email=plan.author_email,
                    date=plan.date_iso,
                    cwd=cwd,
                )
                results.append(CommitResult(plan=plan, commit_hash=h))
                log.info("Committed %s (%s)", h, plan.message.split("\n")[0])
            except Exception as exc:
                log.error("Commit failed for group %s: %s", plan.group_label, exc)
                results.append(CommitResult(plan=plan, error=str(exc)))

    for plan in skipped_plans:
        reason = "Skipped: outside scheduling capacity for configured date range / author mode"
        log.warning("[%s] %s", plan.group_label, reason)
        results.append(CommitResult(plan=plan, skipped=True, skip_reason=reason))

    return results


def _build_ai_clients(cfg: "AutoCommitConfig") -> tuple[AIClient, AIClient]:
    """Build effective AI clients for grouping and commit-message generation.

    The role-specific models fall back to ``cfg.ai.model`` when not explicitly set.
    If both resolve to the same model, the same client instance is reused.
    """
    grouping_model = cfg.ai.grouping_model or cfg.ai.model
    commit_model = cfg.ai.commit_model or cfg.ai.model

    if grouping_model == commit_model:
        client = _new_ai_client(cfg.ai, model=grouping_model)
        return client, client

    grouping_client = _new_ai_client(cfg.ai, model=grouping_model)
    commit_client = _new_ai_client(cfg.ai, model=commit_model)
    return grouping_client, commit_client


def _new_ai_client(ai_cfg: "AIConfig", *, model: str) -> AIClient:
    """Create an ``AIClient`` for a specific model using shared backend settings."""
    return AIClient(
        base_url=ai_cfg.base_url,
        model=model,
        max_tokens=ai_cfg.max_tokens,
        temperature=ai_cfg.temperature,
    )


def _default_committers() -> list["Committer"]:
    """Fallback committer pulled from git config."""
    from autocommit.config import Committer
    from autocommit.git_utils import run_git

    try:
        name = run_git("config", "user.name")
        email = run_git("config", "user.email")
    except RuntimeError:
        name = "AutoCommit"
        email = "autocommit@localhost"
    return [Committer(name=name, email=email)]


def _merge_groups_to_capacity(
    groups: dict[str, list[str]],
    capacity: int,
) -> dict[str, list[str]]:
    """Merge adjacent groups to produce at most ``capacity`` groups.

    This keeps the original group order stable and ensures every changed file
    still appears exactly once in the resulting merged groups.
    """
    if capacity <= 0 or not groups:
        return groups
    if len(groups) <= capacity:
        return groups

    items = list(groups.items())
    total = len(items)
    merged: dict[str, list[str]] = {}

    for idx in range(capacity):
        start = (idx * total) // capacity
        end = ((idx + 1) * total) // capacity
        chunk = items[start:end]
        if not chunk:
            continue

        labels = [label for label, _ in chunk]
        files: list[str] = []
        for _, group_files_list in chunk:
            files.extend(group_files_list)

        if len(chunk) == 1:
            merged_label = labels[0]
        else:
            merged_label = f"{labels[0]}+{len(chunk) - 1}-more"

        merged[merged_label] = files

    return merged


def _split_groups_to_capacity(
    groups: dict[str, list[str]],
    capacity: int,
) -> dict[str, list[str]]:
    """Split groups to produce up to ``capacity`` groups.

    Splitting is stable (preserves original group and file order) and ensures each
    file appears exactly once in the resulting groups.
    """
    if capacity <= 0 or not groups:
        return groups

    items = list(groups.items())
    total_files = sum(len(group_files_list) for _, group_files_list in items)
    target = min(capacity, total_files)

    if len(items) >= target:
        return groups

    part_counts = [1] * len(items)
    extra_parts_needed = target - len(items)

    while extra_parts_needed > 0:
        progressed = False
        for idx, (_, group_files_list) in enumerate(items):
            if extra_parts_needed <= 0:
                break
            if len(group_files_list) > part_counts[idx]:
                part_counts[idx] += 1
                extra_parts_needed -= 1
                progressed = True
        if not progressed:
            break

    split_groups: dict[str, list[str]] = {}
    for (label, group_files_list), part_count in zip(items, part_counts):
        if part_count <= 1:
            split_groups[label] = group_files_list
            continue

        for part_idx in range(part_count):
            start = (part_idx * len(group_files_list)) // part_count
            end = ((part_idx + 1) * len(group_files_list)) // part_count
            chunk = group_files_list[start:end]
            if not chunk:
                continue
            split_groups[f"{label}-part{part_idx + 1}"] = chunk

    return split_groups
