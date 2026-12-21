# Adapted from AfterWord (https://github.com/ManuMartinYRMOStudio/Afterword), services/extractor/tests/test_derivation.py
"""Deterministic derivation, policy, ordering and integrity tests (stdlib unittest, no pytest needed).

Adapted: pytest -> unittest; AfterWord's action types -> Inbox Elf's; no evidence/support/confidence;
build_resolved_actions() takes the model's proposals directly.
"""
import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.action_specs import ACTION_SPECS, REVERSIBILITY
from engine.derivation import build_resolved_actions, canonicalize_execution, hash_execution
from engine.models import ActionType, HoldReason, Proposal


def proposal(action_type=ActionType.WRITE_SUMMARY, *, parameters=None, title="Presentation title", summary="Presentation summary"):
    if parameters is None:
        parameters = {name: f"value for {name}" for name in ACTION_SPECS[action_type].required}
    return Proposal(type=action_type, title=title, summary=summary, parameters=parameters)


def resolve(p):
    actions = build_resolved_actions([p])
    assert len(actions) == 1
    return actions[0]


def integrity(action):
    canonical = canonicalize_execution(action.type, action.payload)
    return canonical, hash_execution(canonical)


class Derivation(unittest.TestCase):
    def test_required_parameter_is_copied(self):
        action = resolve(proposal(parameters={"body": "Weekly summary"}))
        self.assertEqual(action.payload, {"body": "Weekly summary"})

    def test_missing_required_parameter_becomes_null(self):
        action = resolve(proposal(parameters={}))
        self.assertEqual(action.payload, {"body": None})

    def test_unknown_parameter_is_dropped_from_payload(self):
        action = resolve(proposal(parameters={"body": "x", "approved": "yes", "auto_execute": "true"}))
        self.assertEqual(action.payload, {"body": "x"})

    def test_exact_reversibility_policy(self):
        cases = [
            (ActionType.WRITE_DRAFT, True, None, True),
            (ActionType.WRITE_SUMMARY, True, None, True),
            (ActionType.SEND_EMAIL, False, HoldReason.IRREVERSIBLE_TYPE, False),
            (ActionType.UNKNOWN, None, HoldReason.UNKNOWN_TYPE, False),
        ]
        for action_type, reversible, hold_reason, auto_execute in cases:
            with self.subTest(action_type=action_type):
                action = resolve(proposal(action_type))
                self.assertIs(REVERSIBILITY[action_type], reversible)
                self.assertIs(action.hold_reason, hold_reason)
                self.assertIs(action.auto_execute, auto_execute)
                self.assertIs(action.auto_execute, action.hold_reason is None)

    def test_hold_reason_precedence_with_missing_required_parameter(self):
        cases = [
            (ActionType.UNKNOWN, HoldReason.UNKNOWN_TYPE),
            (ActionType.SEND_EMAIL, HoldReason.IRREVERSIBLE_TYPE),
            (ActionType.WRITE_DRAFT, HoldReason.MISSING_REQUIRED_PARAMETER),
        ]
        for action_type, expected in cases:
            with self.subTest(action_type=action_type):
                action = resolve(proposal(action_type, parameters={}))
                self.assertTrue(all(v is None for v in action.payload.values()))
                self.assertIs(action.hold_reason, expected)
                self.assertFalse(action.auto_execute)

    def test_final_order_and_ids_follow_proposal_order(self):
        actions = build_resolved_actions([proposal(title="First"), proposal(title="Second"), proposal(title="Third")])
        self.assertEqual([(a.id, a.title) for a in actions], [("a1", "First"), ("a2", "Second"), ("a3", "Third")])


class Integrity(unittest.TestCase):
    def test_payload_mapping_order_does_not_affect_canonical_string_or_hash(self):
        first = canonicalize_execution(ActionType.SEND_EMAIL, {"to": "a@example.com", "body": "Hello", "subject": "Hi"})
        second = canonicalize_execution(ActionType.SEND_EMAIL, {"subject": "Hi", "body": "Hello", "to": "a@example.com"})
        self.assertEqual(first, second)
        self.assertEqual(hash_execution(first), hash_execution(second))

    def test_canonical_execution_is_compact_sorted_json_and_utf8_hash(self):
        canonical = canonicalize_execution(ActionType.WRITE_DRAFT, {"body": "Café"})
        self.assertEqual(canonical, '{"payload":{"body":"Café"},"type":"write_draft"}')
        self.assertEqual(hash_execution(canonical), hashlib.sha256(canonical.encode("utf-8")).hexdigest())
        self.assertEqual(len(hash_execution(canonical)), 64)

    def test_identical_type_and_payload_have_identical_integrity(self):
        first = resolve(proposal(title="First presentation", summary="First summary"))
        second = resolve(proposal(title="Second presentation", summary="Second summary"))
        self.assertEqual(integrity(first), integrity(second))

    def test_changing_type_changes_canonical_string_and_hash(self):
        payload = {"body": "same execution value"}
        draft = canonicalize_execution(ActionType.WRITE_DRAFT, payload)
        send = canonicalize_execution(ActionType.SEND_EMAIL, payload)
        self.assertNotEqual(draft, send)
        self.assertNotEqual(hash_execution(draft), hash_execution(send))

    def test_changing_payload_changes_canonical_string_and_hash(self):
        first = canonicalize_execution(ActionType.WRITE_SUMMARY, {"body": "First"})
        second = canonicalize_execution(ActionType.WRITE_SUMMARY, {"body": "Second"})
        self.assertNotEqual(first, second)
        self.assertNotEqual(hash_execution(first), hash_execution(second))

    def test_presentation_title_and_summary_do_not_affect_integrity(self):
        a = resolve(proposal(title="Original title", summary="Original summary"))
        b = resolve(proposal(title="Changed title", summary="Changed summary"))
        self.assertEqual(integrity(a), integrity(b))


if __name__ == "__main__":
    unittest.main()
