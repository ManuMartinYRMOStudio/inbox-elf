# Adapted from AfterWord (https://github.com/ManuMartinYRMOStudio/Afterword), services/extractor/models.py
"""Types of the engine. Stdlib only (no pydantic), so it also runs with the system python3 and inside the sandbox.

AfterWord's ActionType (calendar_event, task, note, email, listing_publish, unknown) becomes Inbox Elf's:
write a draft and write the summary (reversible), send an email (irreversible), anything else (unknown).
The evidence/support/confidence fields of AfterWord are dropped: they belong to extracting actions from a meeting transcript.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ActionType(str, Enum):
    WRITE_DRAFT = "write_draft"
    WRITE_SUMMARY = "write_summary"
    SEND_EMAIL = "send_email"
    UNKNOWN = "unknown"


class HoldReason(str, Enum):
    IRREVERSIBLE_TYPE = "irreversible_type"
    UNKNOWN_TYPE = "unknown_type"
    MISSING_REQUIRED_PARAMETER = "missing_required_parameter"


@dataclass(frozen=True)
class Proposal:
    """What the MODEL proposes: an action type, how to present it, and parameter values. Nothing else."""

    type: ActionType
    title: str
    summary: str
    parameters: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ResolvedAction:
    """What the CODE decides. auto_execute and hold_reason are never set by the model."""

    id: str
    type: ActionType
    title: str
    summary: str
    payload: dict[str, str | None]
    auto_execute: bool
    hold_reason: HoldReason | None
