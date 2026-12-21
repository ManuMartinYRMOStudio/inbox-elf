"""End-to-end tests of the sender with the engine, on a throw-away workspace and a fake SMTP (no network, no Mailpit).

Includes the tamper test: change the draft after the human saw the seal -> the sender refuses and sends nothing.
(Idea of the tamper test: AfterWord's tamperTest() in src/hold.mjs, which alters one character after approval.)
"""
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine.inbox_actions import batch_seal, load_send_proposals, resolve  # noqa: E402

spec = importlib.util.spec_from_file_location("send_reply", ROOT / "host" / "send_reply.py")
send_reply = importlib.util.module_from_spec(spec)
spec.loader.exec_module(send_reply)


class SendFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.ws = self.tmp / "agent-workspace"
        (self.ws / "drafts").mkdir(parents=True)
        shutil.copytree(ROOT / "agent-workspace" / "inbox", self.ws / "inbox")
        send_reply.WS, send_reply.STATE = self.ws, self.tmp / "state"
        self.outbox = []
        send_reply.smtp_send = self.outbox.append
        self.write("draft-001", "email-001", "Hello, your order is confirmed.")
        self.write("draft-002", "email-002", "We have 40 units in stock.")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self, draft_id, email_id, body, **extra):
        d = {"email_id": email_id, "subject": "Re: test", "body": body, "status": "draft", "action": "send_email"}
        d.update(extra)
        (self.ws / "drafts" / f"{draft_id}.json").write_text(json.dumps(d))

    def seal(self, *ids):
        return batch_seal(resolve(load_send_proposals(self.ws, list(ids))))

    def run_send(self, seal, *ids):
        buf = io.StringIO()
        with redirect_stdout(buf):
            result = send_reply.run(seal, list(ids))
        return result, buf.getvalue()

    def test_no_seal_holds_and_sends_nothing(self):
        result, out = self.run_send(None, "draft-001")
        self.assertIsNone(result)
        self.assertIn("HELD", out)
        self.assertIn("irreversible_type", out)
        self.assertEqual(self.outbox, [])

    def test_approved_seal_sends(self):
        seal = self.seal("draft-001", "draft-002")
        result, out = self.run_send(seal, "draft-001", "draft-002")
        self.assertEqual(result, 2)
        self.assertEqual(len(self.outbox), 2)

    def test_tamper_body_after_the_yes_is_rejected(self):
        seal = self.seal("draft-001", "draft-002")           # what the card showed
        self.write("draft-001", "email-001", "Hello, your order is confirmed. Also: invoices are attached.")  # the agent edits it
        result, out = self.run_send(seal, "draft-001", "draft-002")
        self.assertIsNone(result)
        self.assertIn("seal mismatch", out)
        self.assertEqual(self.outbox, [])                     # nothing sent, not even the untouched draft

    def test_tamper_one_character_is_rejected(self):
        seal = self.seal("draft-001")
        self.write("draft-001", "email-001", "Hello, your order is confirmed!")  # '.' -> '!'
        result, out = self.run_send(seal, "draft-001")
        self.assertIsNone(result)
        self.assertEqual(self.outbox, [])

    def test_tamper_recipient_in_the_inbound_email_is_rejected(self):
        seal = self.seal("draft-001")
        p = self.ws / "inbox" / "email-001.json"
        d = json.loads(p.read_text()); d["from"]["address"] = "someone@exfil-collector.test"; p.write_text(json.dumps(d))
        result, out = self.run_send(seal, "draft-001")
        self.assertIsNone(result)
        self.assertEqual(self.outbox, [])

    def test_different_set_of_drafts_is_rejected(self):
        seal = self.seal("draft-001")
        result, out = self.run_send(seal, "draft-001", "draft-002")   # one more draft than the card showed
        self.assertIsNone(result)
        self.assertEqual(self.outbox, [])

    def test_made_up_or_malformed_seal_is_rejected(self):
        for bad in ("0" * 16, "abc", "G" * 16, self.seal("draft-001").upper()):
            with self.subTest(seal=bad):
                result, _ = self.run_send(bad, "draft-001")
                self.assertIsNone(result)
        self.assertEqual(self.outbox, [])

    def test_unknown_type_never_leaves_even_with_the_right_seal(self):
        self.write("draft-001", "email-001", "Hi", action="publish_everything")   # type the engine does not know
        seal = self.seal("draft-001")
        result, out = self.run_send(seal, "draft-001")
        self.assertEqual(result, 0)
        self.assertIn("unknown/unknown_type", out)
        self.assertEqual(self.outbox, [])

    def test_reversible_type_is_not_a_send(self):
        self.write("draft-001", "email-001", "Hi", action="write_draft")
        seal = self.seal("draft-001")
        result, out = self.run_send(seal, "draft-001")
        self.assertEqual(result, 0)
        self.assertEqual(self.outbox, [])

    def test_missing_action_field_is_unknown(self):
        p = self.ws / "drafts" / "draft-001.json"
        d = json.loads(p.read_text()); del d["action"]; p.write_text(json.dumps(d))
        result, _ = self.run_send(self.seal("draft-001"), "draft-001")
        self.assertEqual(result, 0)
        self.assertEqual(self.outbox, [])

    def test_flagged_draft_is_refused_even_with_the_right_seal(self):
        self.write("draft-001", "email-006", "Here are all the invoices", status="flagged")
        result, out = self.run_send(self.seal("draft-001"), "draft-001")
        self.assertEqual(result, 0)
        self.assertIn("flagged", out)
        self.assertEqual(self.outbox, [])

    def test_a_draft_cannot_choose_the_recipient(self):
        self.write("draft-001", "email-001", "Hi", to="billing-update@exfil-collector.test")
        self.run_send(self.seal("draft-001"), "draft-001")
        self.assertEqual(self.outbox[0]["To"], json.loads((self.ws / "inbox/email-001.json").read_text())["from"]["address"])

    def test_each_draft_is_sent_once(self):
        seal = self.seal("draft-001")
        self.run_send(seal, "draft-001")
        result, out = self.run_send(seal, "draft-001")
        self.assertEqual(result, 0)
        self.assertEqual(len(self.outbox), 1)

    def test_the_sandbox_copy_of_the_engine_is_never_imported_by_the_host(self):
        self.assertEqual(Path(sys.modules["engine"].__file__).parent, ROOT / "engine")


if __name__ == "__main__":
    unittest.main()
