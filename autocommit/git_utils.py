"""Git helper utilities – thin wrapper around subprocess git calls."""

from __future__ import annotations

import subprocess
from pathlib import Path


def run_git(*args: str, cwd: Path | None = None) -> str:
    """Run a git command and return stripped stdout."""
    result = subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        cwd=cwd,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed:\n{result.stderr.strip()}")
    return result.stdout.strip()


def get_changed_files(cwd: Path | None = None) -> list[str]:
    """Return a list of *all* changed files (staged + unstaged + untracked)."""
    # Staged
    staged = run_git("diff", "--cached", "--name-only", cwd=cwd)
    # Unstaged but tracked
    unstaged = run_git("diff", "--name-only", cwd=cwd)
    # Untracked
    untracked = run_git("ls-files", "--others", "--exclude-standard", cwd=cwd)

    files: set[str] = set()
    for block in (staged, unstaged, untracked):
        for line in block.splitlines():
            line = line.strip()
            if line:
                files.add(line)
    return sorted(files)


def get_file_diff(filepath: str, cwd: Path | None = None) -> str:
    """Return the diff for a single file (staged or working-tree)."""
    # Try staged diff first
    diff = ""
    try:
        diff = run_git("diff", "--cached", "--", filepath, cwd=cwd)
    except RuntimeError:
        pass
    if not diff:
        try:
            diff = run_git("diff", "--", filepath, cwd=cwd)
        except RuntimeError:
            pass
    if not diff:
        # Probably an untracked new file – just read its contents
        full = (cwd or Path.cwd()) / filepath
        if full.exists() and full.is_file():
            try:
                diff = f"[new file]\n{full.read_text(errors='replace')[:4000]}"
            except Exception:
                diff = "[new binary file]"
    return diff


def get_file_content(filepath: str, cwd: Path | None = None) -> str:
    """Read up to 4 KB of a file for analysis."""
    full = (cwd or Path.cwd()) / filepath
    if full.exists() and full.is_file():
        try:
            return full.read_text(errors="replace")[:4000]
        except Exception:
            return ""
    return ""


def stage_files(files: list[str], cwd: Path | None = None) -> None:
    """Stage a list of files."""
    if not files:
        return
    run_git("add", "--", *files, cwd=cwd)


def commit(
    message: str,
    author_name: str,
    author_email: str,
    date: str | None = None,
    cwd: Path | None = None,
) -> str:
    """Create a commit with the given author and optional date override.

    ``date`` should be an ISO-8601 string (e.g. ``2026-02-27T10:30:00``).
    When provided, both ``GIT_AUTHOR_DATE`` and ``GIT_COMMITTER_DATE`` are set.
    Returns the commit hash.
    """

    result = subprocess.run(
        [
            "git",
            "-c",
            f"user.name={author_name}",
            "-c",
            f"user.email={author_email}",
            "commit",
            "-m",
            message,
        ],
        capture_output=True,
        text=True,
        cwd=cwd,
        env=_env_with_author(author_name, author_email, date),
    )
    if result.returncode != 0:
        raise RuntimeError(f"git commit failed:\n{result.stderr.strip()}")
    # Extract short hash
    try:
        return run_git("rev-parse", "--short", "HEAD", cwd=cwd)
    except RuntimeError:
        return "unknown"


def _env_with_author(name: str, email: str, date: str | None) -> dict[str, str]:
    """Build an env dict with GIT_AUTHOR / GIT_COMMITTER overrides."""
    import os

    env = os.environ.copy()
    env["GIT_AUTHOR_NAME"] = name
    env["GIT_AUTHOR_EMAIL"] = email
    env["GIT_COMMITTER_NAME"] = name
    env["GIT_COMMITTER_EMAIL"] = email
    if date:
        env["GIT_AUTHOR_DATE"] = date
        env["GIT_COMMITTER_DATE"] = date
    return env


# ---------------------------------------------------------------------------
# Folder-tree & .gitignore helpers
# ---------------------------------------------------------------------------


def get_folder_tree(cwd: Path | None = None, max_depth: int = 4) -> str:
    """Return a text representation of the repo's tracked folder structure.

    Uses ``git ls-files`` so that .gitignored files are automatically excluded.
    Limits tree depth to *max_depth* levels to keep AI prompts compact.
    """
    root = cwd or Path.cwd()
    try:
        raw = run_git("ls-files", cwd=root)
    except RuntimeError:
        return "(unable to list files)"

    # Build a set of directory paths from the file list
    dirs: set[str] = set()
    files_by_dir: dict[str, list[str]] = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.replace("\\", "/").split("/")
        # Register containing directories
        for depth in range(1, min(len(parts), max_depth + 1)):
            d = "/".join(parts[:depth])
            dirs.add(d)
        # File itself (leaf)
        parent = "/".join(parts[:-1]) if len(parts) > 1 else "."
        if len(parts) <= max_depth + 1:
            files_by_dir.setdefault(parent, []).append(parts[-1])

    # Render as an indented tree
    lines: list[str] = [f"{root.name}/"]
    sorted_dirs = sorted(dirs)

    # Flat indented list (simple and reliable)
    seen: set[str] = set()
    for d in sorted_dirs:
        parts = d.split("/")
        if len(parts) > max_depth:
            continue
        indent = "  " * (len(parts) - 1)
        lines.append(f"{indent}{parts[-1]}/")
        seen.add(d)
        # List files in this directory
        for fname in sorted(files_by_dir.get(d, [])):
            lines.append(f"{indent}  {fname}")

    # Root-level files
    for fname in sorted(files_by_dir.get(".", [])):
        lines.append(f"  {fname}")

    return "\n".join(lines)
