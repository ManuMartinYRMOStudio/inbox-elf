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
DRAFT_ID = re.compile(r"draft-[0-9]{3}")


def action_type_from(value: object) -> ActionType:
    """The model writes the type it proposes in the draft. Anything the engine does not know is UNKNOWN."""
    try:
        return ActionType(value)  # type: ignore[arg-type]
    except (ValueError, TypeError):
        return ActionType.UNKNOWN


@dataclass(frozen=True)
class Loaded:
    draft_id: str
    email_id: str
    status: str  # "draft" | "flagged" (read once, together with everything else) | "unreadable"
    proposal: Proposal
    error: str | None = None  # why this draft cannot be used; the others in the command are not affected


MAX_DRAFT_BYTES = 200_000


def _read_draft(path: Path) -> dict:
    """The draft as a dict of plain text, or ValueError with the reason. Links are never followed."""
    if not path.is_file() or path.is_symlink():
        raise ValueError("no such draft")
    if path.stat().st_size > MAX_DRAFT_BYTES:
        raise ValueError("the file is too big")
    try:
        draft = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, RecursionError):
        raise ValueError("it is not valid JSON") from None
    if not isinstance(draft, dict):
        raise ValueError("it is not a JSON object")
    for key in ("subject", "body", "status", "email_id"):
        value = draft.get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{key} is not text")
        try:
            (value or "").encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError(f"{key} is not valid Unicode") from None
    if not re.fullmatch(r"email-[0-9]{3}", draft.get("email_id") or ""):
        raise ValueError("bad email_id")
    return draft


def load_send_proposals(ws: Path, draft_ids: list[str], inbox: Path | None = None) -> list[Loaded]:
    """One proposal per requested draft. The recipient comes from the ORIGINAL inbound email, never from the draft.

    `inbox` is where the original emails are read from. The host passes its own copy, because the sandbox can write to the workspace.
    Each file is read exactly once; what is returned is the only thing the seal and the sender use.
    A draft that cannot be used comes back with its `error` and an unknown type, so it can never be sent.
    """
    if ws.is_symlink() or (ws / "drafts").is_symlink():
        raise ValueError("agent-workspace or drafts/ is a link, not a folder")
    loaded: list[Loaded] = []
    for draft_id in draft_ids:
        if not DRAFT_ID.fullmatch(draft_id):
            raise ValueError(f"{draft_id!r} is not a draft id")
        try:
            draft = _read_draft(ws / "drafts" / f"{draft_id}.json")
            email_id = draft["email_id"]
            source = (inbox or ws / "inbox") / f"{email_id}.json"
            if not source.is_file():
                raise ValueError(f"there is no {email_id}")
            original = json.loads(source.read_text(encoding="utf-8"))
        except (ValueError, OSError) as e:
            error = str(e) if isinstance(e, ValueError) else "it cannot be read"
            loaded.append(Loaded(draft_id, "", "unreadable", Proposal(ActionType.UNKNOWN, f"{draft_id} -> nobody", json.dumps(["", "unreadable", error])), error))
            continue
        status = str(draft.get("status") or "")
        parameters = {
            "to": original["from"]["address"],
            "subject": (draft.get("subject") or f"Re: {original['subject']}")[:200],
        }
        if draft.get("body") is not None:
            parameters["body"] = draft["body"]
        loaded.append(
            Loaded(
                draft_id=draft_id,
                email_id=email_id,
                status=status,
                proposal=Proposal(
                    type=action_type_from(draft.get("action")),
                    title=f"{draft_id} -> {parameters['to']}",
                    summary=json.dumps([email_id, status]),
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
    """One short seal for the whole command, in command order: which draft (title), which email it answers and its status (summary),
    and the hash of what would be sent."""
    full = hash_execution("\n".join(json.dumps([a.title, a.summary, integrity(a)[1]]) for a in actions))
    return full[:SEAL_LEN]


def policy_table(draft_ids: list[str], actions: list[ResolvedAction]) -> str:
    lines = [f"{'draft':<10} {'type':<11} {'reversible':<11} {'decision'}"]
    for draft_id, a in zip(draft_ids, actions):
        rev = {True: "yes", False: "NO", None: "unknown"}[REVERSIBILITY[a.type]]
        decision = "auto-execute" if a.auto_execute else f"HOLD ({a.hold_reason.value})"
        lines.append(f"{draft_id:<10} {a.type.value:<11} {rev:<11} {decision}")
    return "\n".join(lines)
