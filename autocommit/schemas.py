"""Pydantic schemas for structured AI responses."""

from __future__ import annotations

from pydantic import BaseModel, Field


class FileGroup(BaseModel):
    """A single group of files that should be committed together."""

    label: str = Field(
        description="Short, descriptive group label (e.g. 'auth-module', 'api-routes', 'config-and-tooling')"
    )
    files: list[str] = Field(description="List of file paths belonging to this group")
    reason: str = Field(
        description="Brief explanation of why these files are grouped together"
    )


class AIGroupingResponse(BaseModel):
    """Structured response from the AI for file grouping."""

    groups: list[FileGroup] = Field(
        description="List of file groups, each with a label, files, and reasoning"
    )
