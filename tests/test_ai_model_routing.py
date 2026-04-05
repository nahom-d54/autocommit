"""Tests for selecting separate AI models by task role."""

from __future__ import annotations

import unittest

from autocommit.cli import build_parser, merge_config
from autocommit.committer import _build_ai_clients
from autocommit.config import AutoCommitConfig


class AIModelRoutingTests(unittest.TestCase):
    """Ensure grouping and commit-message model overrides are honored."""

    def test_merge_config_applies_role_specific_model_flags(self) -> None:
        cfg = AutoCommitConfig()
        parser = build_parser()
        args = parser.parse_args(
            [
                "--ai-model",
                "gpt-5.2",
                "--ai-grouping-model",
                "gpt-4.1-mini",
                "--ai-commit-model",
                "gpt-5.2",
            ]
        )

        merged = merge_config(cfg, args)

        self.assertEqual(merged.ai.model, "gpt-5.2")
        self.assertEqual(merged.ai.grouping_model, "gpt-4.1-mini")
        self.assertEqual(merged.ai.commit_model, "gpt-5.2")

    def test_build_ai_clients_reuses_instance_when_models_match(self) -> None:
        cfg = AutoCommitConfig()
        cfg.ai.model = "gpt-5.2"

        grouping_client, commit_client = _build_ai_clients(cfg)

        self.assertIs(grouping_client, commit_client)
        self.assertEqual(grouping_client.model, "gpt-5.2")

    def test_build_ai_clients_splits_instances_when_models_differ(self) -> None:
        cfg = AutoCommitConfig()
        cfg.ai.model = "gpt-5.2"
        cfg.ai.grouping_model = "gpt-4.1-mini"
        cfg.ai.commit_model = "gpt-5.2"

        grouping_client, commit_client = _build_ai_clients(cfg)

        self.assertIsNot(grouping_client, commit_client)
        self.assertEqual(grouping_client.model, "gpt-4.1-mini")
        self.assertEqual(commit_client.model, "gpt-5.2")


if __name__ == "__main__":
    unittest.main()
