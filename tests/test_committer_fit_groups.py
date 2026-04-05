"""Regression tests for commit-group fitting behavior."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from autocommit.committer import _split_groups_to_capacity, plan_and_execute
from autocommit.config import AutoCommitConfig, Committer


class _StubAI:
    """Small AI stub used to keep tests deterministic and offline."""

    def generate_commit_message(self, group_label: str, diffs: dict[str, str]) -> str:
        _ = diffs
        return f"chore({group_label}): test commit"


def _build_even_groups(files: list[str], count: int) -> dict[str, list[str]]:
    """Split *files* into *count* ordered groups with near-even sizes."""
    groups: dict[str, list[str]] = {}
    for idx in range(count):
        start = (idx * len(files)) // count
        end = ((idx + 1) * len(files)) // count
        groups[f"group-{idx + 1}"] = files[start:end]
    return groups


class CommitterFitGroupsTests(unittest.TestCase):
    """Verify date-range fitting can both merge and split commit groups."""

    def test_split_groups_to_capacity_preserves_all_files(self) -> None:
        files = [f"src/file_{i}.py" for i in range(30)]
        initial = {
            "backend": files[:12],
            "frontend": files[12:22],
            "infra": files[22:],
        }

        split = _split_groups_to_capacity(initial, capacity=10)

        self.assertEqual(len(split), 10)
        self.assertEqual(
            [f for group_files in split.values() for f in group_files],
            files,
        )

    def test_plan_uses_available_schedule_capacity_when_fit_enabled(self) -> None:
        """Reproduce user scenario: many changed files but few AI groups.

        With fit enabled and bounded date range, groups should be split so the plan
        can use the available per-author commit capacity.
        """

        files = [f"src/file_{i}.py" for i in range(506)]
        ai_groups = _build_even_groups(files, count=19)

        cfg = AutoCommitConfig(
            repo_path=str(Path(__file__).resolve().parents[1]),
            grouping="ai",
            dry_run=True,
            committers=[
                Committer(name="Matthias", email="matthias22m@gmail.com"),
                Committer(name="Nahom", email="nahom.d54@gmail.com"),
            ],
        )
        cfg.schedule.days = ["mon", "wed", "fri"]
        cfg.schedule.time_start = "09:00"
        cfg.schedule.time_end = "17:00"
        cfg.schedule.start_date = "2026-03-01"
        cfg.schedule.end_date = "2026-04-03"
        cfg.schedule.commits_per_day = 4
        cfg.schedule.fit_groups_to_date_range = True
        cfg.schedule.randomise_times = False

        with (
            patch("autocommit.committer.AIClient.from_config", return_value=_StubAI()),
            patch("autocommit.committer.get_changed_files", return_value=files),
            patch("autocommit.committer.group_files", return_value=ai_groups),
            patch("autocommit.committer.get_file_diff", return_value="diff"),
        ):
            results = plan_and_execute(cfg)

        planned = [r for r in results if r.dry_run]
        skipped = [r for r in results if r.skipped]

        # 2026-03-01..2026-04-03 on Mon/Wed/Fri gives 15 active days.
        # 2 authors * 4 commits/day * 15 days = 120 schedulable commits.
        self.assertEqual(len(planned), 120)
        self.assertEqual(len(skipped), 0)
        self.assertTrue(any("-part" in r.plan.group_label for r in planned))


if __name__ == "__main__":
    unittest.main()
