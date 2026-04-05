"""AI client – talks to a local OpenAI-compatible API (LM Studio, Ollama, LocalAI, etc.)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from openai import OpenAI
from pydantic import BaseModel

if TYPE_CHECKING:
    from autocommit.config import AIConfig

log = logging.getLogger(__name__)


@dataclass
class AIClient:
    """OpenAI-compatible chat client using the ``openai`` library (no API key required)."""

    base_url: str = "http://localhost:1234/v1"
    model: str = "local-model"
    max_tokens: int = 300
    temperature: float = 0.4
    _client: OpenAI = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._client = OpenAI(base_url=self.base_url, api_key="")

    @classmethod
    def from_config(cls, cfg: "AIConfig") -> "AIClient":
        return cls(
            base_url=cfg.base_url,
            model=cfg.model,
            max_tokens=cfg.max_tokens,
            temperature=cfg.temperature,
        )

    # ------------------------------------------------------------------
    # Core chat call
    # ------------------------------------------------------------------
    def chat(self, prompt: str, system: str | None = None) -> str:
        """Send a single-turn chat and return the assistant's reply text."""
        messages: list[dict] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        log.debug("chat  model=%s  base_url=%s", self.model, self.base_url)
        response = self._client.chat.completions.create(
            model=self.model,
            messages=messages,  # type: ignore[arg-type]
            max_tokens=self.max_tokens,
            temperature=self.temperature,
        )
        return response.choices[0].message.content or ""

    def chat_structured(
        self, prompt: str, schema: type[BaseModel], system: str | None = None
    ) -> BaseModel:
        """Send a chat and parse the response into a Pydantic model.

        Uses ``response_format`` when the server supports structured outputs,
        falling back to manual JSON extraction otherwise.
        """
        messages: list[dict] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        log.debug("chat_structured  model=%s  schema=%s", self.model, schema.__name__)

        # Try structured output first (OpenAI-compatible servers that support it)
        try:
            response = self._client.beta.chat.completions.parse(
                model=self.model,
                messages=messages,  # type: ignore[arg-type]
                response_format=schema,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
            )
            parsed = response.choices[0].message.parsed
            if parsed is not None:
                return parsed
        except Exception:
            log.debug(
                "Structured output not supported, falling back to JSON extraction"
            )

        # Fallback: ask for JSON and parse manually
        json_prompt = (
            f"{prompt}\n\n"
            f"Respond with ONLY valid JSON matching this schema:\n"
            f"```json\n{schema.model_json_schema()}\n```"
        )
        raw = self.chat(json_prompt, system=system)
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = "\n".join(cleaned.split("\n")[1:])
        if cleaned.endswith("```"):
            cleaned = "\n".join(cleaned.split("\n")[:-1])
        return schema.model_validate_json(cleaned)

    # ------------------------------------------------------------------
    # High-level helpers
    # ------------------------------------------------------------------
    def generate_commit_message(self, group_label: str, diffs: dict[str, str]) -> str:
        """Ask the AI to produce a conventional-commit message for a group of diffs.

        Parameters
        ----------
        group_label:
            Human-readable label for the group (used as context).
        diffs:
            ``{filepath: diff_text}`` for every file in the group.
        """
        diff_section = "\n\n".join(
            f"### {path}\n```diff\n{diff[:1500]}\n```" for path, diff in diffs.items()
        )

        prompt = (
            "You are a senior developer writing a git commit message. "
            "Based on the diffs below, write a clear, concise conventional-commit message.\n\n"
            "Rules:\n"
            "- Use the Conventional Commits format: `type(scope): description`\n"
            "- Types: feat, fix, refactor, docs, style, test, chore, perf, ci, build\n"
            "- The scope should reflect the component/area of change.\n"
            "- The description line must be ≤72 characters.\n"
            "- Optionally add a blank line and a short body (max 3 lines) for context.\n"
            "- Do NOT include markdown fences or explanations — output ONLY the commit message.\n\n"
            f"Group: {group_label}\n\n"
            f"Diffs:\n{diff_section}"
        )

        return self.chat(prompt).strip().strip("`").strip()
