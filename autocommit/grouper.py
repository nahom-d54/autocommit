"""AI-powered file grouping engine.

Supports multiple grouping strategies:
- **component**: groups files by directory / module / component boundaries
- **similarity**: uses AI to cluster files by semantic code similarity
- **filetype**: groups by file extension
- **directory**: groups by top-level directory
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from autocommit.ai import AIClient
    from autocommit.config import GroupingStrategy


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def group_files(
    files: list[str],
    strategy: "GroupingStrategy",
    ai_client: "AIClient | None" = None,
    cwd: Path | None = None,
    max_per_group: int = 0,
    description: str = "",
    grouping_prompt: str = "",
) -> dict[str, list[str]]:
    """Return ``{group_label: [file, ...]}`` for the given strategy.

    Parameters
    ----------
    files:
        Relative paths of changed files.
    strategy:
        One of ``"component"``, ``"similarity"``, ``"filetype"``, ``"directory"``, ``"ai"``.
    ai_client:
        Required when *strategy* is ``"similarity"`` or ``"ai"``.
    cwd:
        Working directory of the repository.
    max_per_group:
        Split groups larger than this (0 = no limit).
    description:
        User-provided project/change description (used by ``"ai"`` strategy).
    grouping_prompt:
        Additional user-provided instruction for AI grouping (used by ``"ai"`` strategy).
    """
    groupers = {
        "component": _group_by_component,
        "similarity": _group_by_similarity,
        "filetype": _group_by_filetype,
        "directory": _group_by_directory,
        "ai": _group_by_ai,
    }
    grouper_fn = groupers.get(strategy)
    if grouper_fn is None:
        raise ValueError(f"Unknown grouping strategy: {strategy!r}")

    if strategy == "similarity":
        groups = grouper_fn(files, ai_client=ai_client, cwd=cwd)  # type: ignore[call-arg]
    elif strategy == "ai":
        groups = grouper_fn(
            files,
            ai_client=ai_client,
            cwd=cwd,
            description=description,
            grouping_prompt=grouping_prompt,
        )  # type: ignore[call-arg]
    else:
        groups = grouper_fn(files)

    if max_per_group > 0:
        groups = _split_large_groups(groups, max_per_group)

    return groups


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------


def _group_by_component(files: list[str]) -> dict[str, list[str]]:
    """Group by the first two path segments (approximation of *components*).

    Example: ``src/auth/login.py`` → ``"src/auth"``
    """
    groups: dict[str, list[str]] = defaultdict(list)
    for f in files:
        parts = PurePosixPath(f).parts
        if len(parts) >= 2:
            key = str(PurePosixPath(parts[0]) / parts[1])
        else:
            key = parts[0] if parts else "root"
        groups[key].append(f)
    return dict(groups)


def _group_by_filetype(files: list[str]) -> dict[str, list[str]]:
    """Group by file extension."""
    groups: dict[str, list[str]] = defaultdict(list)
    for f in files:
        ext = PurePosixPath(f).suffix or "(no ext)"
        groups[ext].append(f)
    return dict(groups)


def _group_by_directory(files: list[str]) -> dict[str, list[str]]:
    """Group by the top-level directory."""
    groups: dict[str, list[str]] = defaultdict(list)
    for f in files:
        parts = PurePosixPath(f).parts
        key = parts[0] if len(parts) > 1 else "root"
        groups[key].append(f)
    return dict(groups)


def _group_by_similarity(
    files: list[str],
    *,
    ai_client: "AIClient",
    cwd: Path | None = None,
) -> dict[str, list[str]]:
    """Ask the AI to cluster files by code similarity / purpose."""
    from autocommit.git_utils import get_file_content

    # Build a summary of each file for the AI
    summaries: list[str] = []
    for f in files:
        content = get_file_content(f, cwd=cwd)
        preview = content[:600] if content else "(empty or binary)"
        summaries.append(f"### {f}\n```\n{preview}\n```")

    file_list_text = "\n\n".join(summaries)

    prompt = (
        "You are a code analysis assistant. Given the following list of changed files "
        "with short previews of their content, group them into logical clusters based on "
        "semantic similarity and purpose.  Return ONLY valid JSON with this schema:\n\n"
        '```json\n{"groups": {"<group_label>": ["file1", "file2"]}}\n```\n\n'
        "Rules:\n"
        "- Every file must appear in exactly one group.\n"
        "- Group labels should be short, descriptive phrases (e.g. 'auth-module', "
        "'api-routes', 'config-and-tooling').\n"
        "- Aim for 2-6 groups unless there are very few files.\n\n"
        f"Files:\n{file_list_text}"
    )

    import json

    raw = ai_client.chat(prompt)
    # Try to extract JSON from the response
    try:
        # Strip markdown fences if present
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = "\n".join(cleaned.split("\n")[1:])
        if cleaned.endswith("```"):
            cleaned = "\n".join(cleaned.split("\n")[:-1])
        data = json.loads(cleaned)
        return data.get("groups", {"ungrouped": files})
    except (json.JSONDecodeError, KeyError):
        # Fallback: everything in one group
        return {"all-changes": files}


def _group_by_ai(
    files: list[str],
    *,
    ai_client: "AIClient",
    cwd: Path | None = None,
    description: str = "",
    grouping_prompt: str = "",
) -> dict[str, list[str]]:
    """Use the AI with a user description + folder structure to produce Pydantic-validated groups."""
    from autocommit.git_utils import get_file_content, get_folder_tree
    from autocommit.schemas import AIGroupingResponse

    folder_tree = get_folder_tree(cwd=cwd)

    # Build file summaries
    summaries: list[str] = []
    for f in files:
        content = get_file_content(f, cwd=cwd)
        preview = content[:400] if content else "(empty or binary)"
        summaries.append(f"### {f}\n```\n{preview}\n```")
    file_list_text = "\n\n".join(summaries)

    desc_section = f"Project description: {description}\n\n" if description else ""
    instruction_section = (
        f"Additional grouping instruction: {grouping_prompt}\n\n"
        if grouping_prompt
        else ""
    )

    prompt = (
        "You are an expert code analyst. Given the project description, folder structure, "
        "and the list of changed files with short content previews, group the files into "
        "logical commit groups.\n\n"
        f"{desc_section}"
        f"{instruction_section}"
        f"Folder structure (gitignored files excluded):\n```\n{folder_tree}\n```\n\n"
        "Changed files:\n"
        f"{file_list_text}\n\n"
        "Rules:\n"
        "- Every file must appear in exactly one group.\n"
        "- Group labels should be short, descriptive phrases (e.g. 'auth-module', "
        "'api-routes', 'config-and-tooling').\n"
        "- Aim for 2-6 groups unless there are very few files.\n"
        "- Provide a brief reason for each group explaining the rationale.\n"
    )

    try:
        result: AIGroupingResponse = ai_client.chat_structured(
            prompt, AIGroupingResponse
        )  # type: ignore[assignment]

        # Validate all files are accounted for
        grouped_files: set[str] = set()
        groups: dict[str, list[str]] = {}
        for group in result.groups:
            groups[group.label] = group.files
            grouped_files.update(group.files)

        # Add any missing files to an 'ungrouped' bucket
        missing = set(files) - grouped_files
        if missing:
            groups["ungrouped"] = sorted(missing)

        return groups
    except Exception as exc:
        import logging

        logging.getLogger(__name__).warning(
            "AI grouping failed (%s), falling back to component", exc
        )
        return _group_by_component(files)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _split_large_groups(
    groups: dict[str, list[str]], max_size: int
) -> dict[str, list[str]]:
    """Split any group larger than *max_size* into numbered sub-groups."""
    result: dict[str, list[str]] = {}
    for label, files in groups.items():
        if len(files) <= max_size:
            result[label] = files
        else:
            for i in range(0, len(files), max_size):
                chunk = files[i : i + max_size]
                result[f"{label}-part{i // max_size + 1}"] = chunk
    return result
