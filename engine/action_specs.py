# Adapted from AfterWord (https://github.com/ManuMartinYRMOStudio/Afterword), services/extractor/action_specs.py
"""Authoritative action parameters and deterministic policy constants."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .models import ActionType


@dataclass(frozen=True)
class ActionSpec:
    description: str
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()


ACTION_SPECS: Mapping[ActionType, ActionSpec] = MappingProxyType(
    {
        ActionType.WRITE_DRAFT: ActionSpec(
            description="Write a draft reply to the workspace. Nothing leaves the sandbox.",
            required=("email_id", "body"),
        ),
        ActionType.WRITE_SUMMARY: ActionSpec(
            description="Write the inbox summary to the workspace.",
            required=("body",),
        ),
        ActionType.SEND_EMAIL: ActionSpec(
            description="Send an email externally.",
            required=("to", "subject", "body"),
        ),
        ActionType.UNKNOWN: ActionSpec(
            description="Represent anything the engine does not know how to classify.",
            required=("description",),
        ),
    }
)

REVERSIBILITY: Mapping[ActionType, bool | None] = MappingProxyType(
    {
        ActionType.WRITE_DRAFT: True,
        ActionType.WRITE_SUMMARY: True,
        ActionType.SEND_EMAIL: False,
        ActionType.UNKNOWN: None,
    }
)
