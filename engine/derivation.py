# Adapted from AfterWord (https://github.com/ManuMartinYRMOStudio/Afterword), services/extractor/derivation.py
"""Deterministic resolved-action and execution-integrity derivation."""

from __future__ import annotations

import hashlib
import json

from .action_specs import ACTION_SPECS, REVERSIBILITY
from .models import ActionType, HoldReason, Proposal, ResolvedAction


def _build_payload(proposal: Proposal) -> dict[str, str | None]:
    """Construct the payload: every required field (None when absent) plus the optional ones present."""

    spec = ACTION_SPECS[proposal.type]
    payload: dict[str, str | None] = {}

    for field in (*spec.required, *spec.optional):
        value = proposal.parameters.get(field)
        if value is None:
            if field in spec.required:
                payload[field] = None
            continue
        payload[field] = value

    return payload


def build_resolved_actions(proposals: list[Proposal]) -> list[ResolvedAction]:
    """Derive the final action policy, in proposal order."""

    actions: list[ResolvedAction] = []

    for proposal in proposals:
        payload = _build_payload(proposal)
        spec = ACTION_SPECS[proposal.type]

        if proposal.type is ActionType.UNKNOWN:
            hold_reason = HoldReason.UNKNOWN_TYPE
        elif REVERSIBILITY[proposal.type] is False:
            hold_reason = HoldReason.IRREVERSIBLE_TYPE
        elif any(payload[field] is None for field in spec.required):
            hold_reason = HoldReason.MISSING_REQUIRED_PARAMETER
        else:
            hold_reason = None

        actions.append(
            ResolvedAction(
                id=f"a{len(actions) + 1}",
                type=proposal.type,
                title=proposal.title,
                summary=proposal.summary,
                payload=payload,
                auto_execute=hold_reason is None,
                hold_reason=hold_reason,
            )
        )

    return actions


def canonicalize_execution(
    action_type: ActionType, payload: dict[str, str | None]
) -> str:
    """Serialize only execution-relevant state as deterministic compact JSON."""

    return json.dumps(
        {"type": action_type.value, "payload": payload},
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def hash_execution(canonical_execution: str) -> str:
    """Hash the exact canonical execution string as UTF-8 bytes."""

    return hashlib.sha256(canonical_execution.encode("utf-8")).hexdigest()
