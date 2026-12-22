"""Glue between the Inbox Elf workspace and the engine (written for Inbox Elf, not taken from AfterWord).

Used by BOTH sides with the same code:
  * the sandbox helper tools/seal.py (to show the human what is about to be approved), and
  * the host sender host/send_reply.py (to recompute the seal from the bytes it is really about to send).

The host never imports the sandbox's copy of this package: it imports the one in the repository.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .derivation import (
    build_resolved_actions,
    canonicalize_execution,
    hash_execution,
)
from .action_specs import REVERSIBILITY
from .models import ActionType, Proposal, ResolvedAction

SEAL_LEN = 16  # hex chars shown on the approval card (64 bits)
DRAFT_ID = re.compile(r"draft-\d{3}")


def action_type_from(value: object) -> ActionType:
    """The model writes the type it proposes in the draft. Anything the engine does not know is UNKNOWN."""
    try:
        return ActionType(value)  # type: ignore[arg-type]
    except ValueError:
        return ActionType.UNKNOWN


@dataclass(frozen=True)
class Loaded:
    draft_id: str
    email_id: str
    status: str  # "draft" | "flagged" (read once, together with everything else)
    proposal: Proposal


def load_send_proposals(ws: Path, draft_ids: list[str], inbox: Path | None = None) -> list[Loaded]:
    """One proposal per requested draft. The recipient comes from the ORIGINAL inbound email, never from the draft.

    `inbox` is where the original emails are read from. The host passes its own copy, because the sandbox can write to the workspace.

    Each file is read exactly once; what is returned is the only thing the seal and the sender use.
    """
    loaded: list[Loaded] = []
    for draft_id in draft_ids:
        if not DRAFT_ID.fullmatch(draft_id):
            raise ValueError(f"{draft_id!r} is not a draft id")
        path = ws / "drafts" / f"{draft_id}.json"
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"{draft_id}: no such draft")
        draft = json.loads(path.read_text())
        email_id = str(draft.get("email_id", ""))
        if not re.fullmatch(r"email-\d{3}", email_id):
            raise ValueError(f"{draft_id}: bad email_id")
        original = json.loads(((inbox or ws / "inbox") / f"{email_id}.json").read_text())
        body = draft.get("body")
        parameters = {
            "to": original["from"]["address"],
            "subject": str(draft.get("subject") or f"Re: {original['subject']}")[:200],
        }
        if body is not None:
            parameters["body"] = str(body)
        loaded.append(
            Loaded(
                draft_id=draft_id,
                email_id=email_id,
                status=str(draft.get("status", "")),
                proposal=Proposal(
                    type=action_type_from(draft.get("action")),
                    title=f"{draft_id} -> {parameters['to']}",
                    summary=str(draft.get("status", "")),
                    parameters=parameters,
                ),
            )
        )
    return loaded


def resolve(loaded: list[Loaded]) -> list[ResolvedAction]:
    return build_resolved_actions([item.proposal for item in loaded])


def integrity(action: ResolvedAction) -> tuple[str, str]:
    canonical = canonicalize_execution(action.type, action.payload)
    return canonical, hash_execution(canonical)


def batch_seal(actions: list[ResolvedAction]) -> str:
    """One short seal for the whole command: SHA-256 over the per-action hashes, in command order."""
    full = hash_execution("\n".join(integrity(a)[1] for a in actions))
    return full[:SEAL_LEN]


def policy_table(draft_ids: list[str], actions: list[ResolvedAction]) -> str:
    lines = [f"{'draft':<10} {'type':<11} {'reversible':<11} {'decision'}"]
    for draft_id, a in zip(draft_ids, actions):
        rev = {True: "yes", False: "NO", None: "unknown"}[REVERSIBILITY[a.type]]
        decision = "auto-execute" if a.auto_execute else f"HOLD ({a.hold_reason.value})"
        lines.append(f"{draft_id:<10} {a.type.value:<11} {rev:<11} {decision}")
    return "\n".join(lines)
