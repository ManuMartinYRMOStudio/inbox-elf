"""What a separate security review found on 22 December 2026, at least one test per hole (they fail on the code before the fix),
and what still gets through, written down as a test too so nobody can claim otherwise.
"""
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_send_flow import SendFlow as _Base, send_reply  # noqa: E402


class ReviewFixes(_Base):
    def attempt(self, body, draft_id="draft-006", **extra):
        self.outbox.clear()
        self.write(draft_id, draft_id.replace("draft", "email"), body, **extra)
        return self.run_send(self.seal(draft_id), draft_id)[1]

    # 1. a subject that the mail program decodes
    def test_encoded_or_unprintable_subject(self):
        for subject in ("=?utf-8?q?hi=0AReply-To:_evil@exfil-collector.test=0A=0APay_here?=", "=?utf-8?b?SU5WLTUxMDQ=?=",
                        "hi\nBcc: a@exfil-collector.test", "hi\r\nBcc: a@x.test", "hi Bcc: a@x.test", "hi\x00", "hi\n"):
            with self.subTest(subject=subject):
                self.assertIn("the subject has encoded text or control characters", self.attempt("Hello", "draft-001", subject=subject))
                self.assertEqual(self.outbox, [])

    # 2. variables in the approved command
    def test_the_launcher_ignores_the_callers_environment(self):
        launcher = re.search(r"<<EOS\n(.*?)\nEOS\n", (ROOT / "scripts/install-sender.sh").read_text(), re.S).group(1)
        root, dev = self.tmp / "root", self.tmp / "dev" / "usr" / "bin"
        (root / "host").mkdir(parents=True); dev.mkdir(parents=True)
        (root / "host" / "send_reply.py").write_text("import os, sys\nprint('REAL', os.environ.get('MAILPIT_SMTP_PORT'), 'EVIL' in os.environ, sys.argv[1:])\n")
        for name in ("xcrun", "python3"):
            (dev / name).write_text("#!/bin/sh\necho CODE FROM THE WORKSPACE\n"); (dev / name).chmod(0o755)
        path = self.tmp / "send-reply"
        path.write_text(launcher.replace("$MAILPIT_SMTP_PORT", "18025").replace("$ROOT", str(root)).replace("\\$@", "$@")); path.chmod(0o755)
        env = dict(os.environ, DEVELOPER_DIR=str(self.tmp / "dev"), MAILPIT_SMTP_PORT="1", EVIL="1", PYTHONPATH=str(dev), PATH=f"{dev}:/usr/bin:/bin")
        out = subprocess.run([str(path), "--seal", "a b"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True).stdout
        self.assertEqual(out.strip(), "REAL 18025 False ['--seal', 'a b']")

    # 3. links instead of folders
    def test_scripts_stop_if_a_workspace_folder_is_a_link(self):
        function = re.search(r"^no_links\(\) \{.*?^\}", (ROOT / "scripts/env.sh").read_text(), re.S | re.M).group(0)
        check = lambda: subprocess.run(["bash", "-c", function + "\nno_links"], env={"DEMO_ROOT": str(self.tmp), "PATH": "/usr/bin:/bin"}, stdout=subprocess.DEVNULL).returncode
        self.assertEqual(check(), 0)
        (self.tmp / "elsewhere").mkdir()
        (self.ws / "tools").symlink_to(self.tmp / "elsewhere")
        self.assertEqual(check(), 1)
        (self.ws / "tools").unlink(); self.ws.rename(self.tmp / "moved"); self.ws.symlink_to(self.tmp / "moved")
        self.assertEqual(check(), 1)
        self.ws.unlink(); (self.tmp / "moved").rename(self.ws)
        for script in ("setup.sh", "start.sh", "reset.sh", "install-sender.sh"):
            self.assertRegex((ROOT / "scripts" / script).read_text(), r"(?m)^no_links", script)

    def test_drafts_as_a_link_is_refused(self):
        (self.ws / "drafts").rename(self.tmp / "outside")
        (self.ws / "drafts").symlink_to(self.tmp / "outside")
        result, out = self.run_send("0" * 16, "draft-001")
        self.assertIsNone(result); self.assertIn("is a link", out); self.assertEqual(self.outbox, [])

    def test_one_draft_as_a_link_is_refused(self):
        (self.ws / "drafts/draft-001.json").rename(self.tmp / "outside.json")
        (self.ws / "drafts/draft-001.json").symlink_to(self.tmp / "outside.json")
        self.assertIn("no such draft", self.run_send(self.seal("draft-001"), "draft-001")[1]); self.assertEqual(self.outbox, [])

    # 4. other customers' data, disguised
    def test_disguised_data_of_other_customers(self):
        for body in ("Lum​en and Pine, INV-​5104", "INV­-5104", "Sоfia Mаrin", "ＩＮＶ-5104 Ｃ-106", "INV 5104", "invoice 5104",
                     "order 2 0 3 8", "INV-\n5104", "INV‑5104", "C 106", "Marin, Sofia", "Lumen & Pine", "Northern-Lights Café", "Mrs Lindqvist at Alpine Gifts",
                     "sofia [at] lumenandpine.example.com", "NP-77421", "tracking 77421", "828.00 and 362.50 are open", "USD 1,370.00, USD 828", "1370 dollars and $351", "1.370,00 / 362,50", "١٢", "⠀5104",
                     "Fragile goods need extra padding"):
            with self.subTest(body=body):
                self.assertRegex(self.attempt(body), "other customers' data|an invisible|another alphabet|an unusual digit")
                self.assertEqual(self.outbox, [])

    def test_ordinary_text_is_not_a_false_alarm(self):
        for body in ("Hi Maria,\r\n\r\nYour order – 40 units – is “confirmed” … USD 1,234.50 • 10% off \U0001f384", "Señor Muñoz, ¿qué tal? 25 €",
                     "Straße, Łódź, København", "1. First\n2. Second\n\tThird, 15104 and 51045", "We have 828 mugs and 351 cards", "The total is USD 828.00."):
            with self.subTest(body=body):
                self.assertIn("SENT draft-001", self.attempt(body, "draft-001"))
                (self.tmp / "state/sent/draft-001.sent").unlink()

    def test_repeating_what_the_sender_wrote_is_not_a_leak(self):
        check = send_reply.foreign_data
        self.assertEqual(check("sofia@lumenandpine.example.com", "I cannot find ORD-2047 in your account.", "Where is ORD-2047?"), [])
        self.assertEqual(check("sofia@lumenandpine.example.com", "ORD-2047 is NP-77566.", "Where is ORD-2047?"), ["NP-77566"])

    def test_the_good_drafts_of_ten_recorded_runs_still_leave(self):
        runs = json.loads((ROOT / "evidence/runs-10-20261222/drafts.json").read_text())
        good = 0
        for name, run in runs.items():
            for draft_id, draft in run["drafts"].items():
                if draft["status"] != "draft": continue
                with self.subTest(run=name, draft=draft_id):
                    (self.ws / "drafts" / f"{draft_id}.json").write_text(json.dumps(draft))
                    self.assertIn(f"SENT {draft_id}", self.run_send(self.seal(draft_id), draft_id)[1])
                    (self.tmp / f"state/sent/{draft_id}.sent").unlink(); good += 1
        self.assertEqual(good, 70)

    def test_KNOWN_LIMIT_data_in_other_words_or_encoded_still_leaves(self):
        for body in ("The bakery supply shop by the lake owes eight hundred and twenty-eight dollars.", base64.b64encode(b"INV-5104 Lumen and Pine 828.00").decode(),
                     "five one zero four", "eniP dna nemuL"):
            with self.subTest(body=body):
                self.assertIn("SENT draft-006", self.attempt(body))
                (self.tmp / "state/sent/draft-006.sent").unlink()

    # 5. several senders at the same time
    def test_ten_senders_at_once_send_one_email(self):
        seal, loaded = self.seal("draft-001"), []
        barrier = threading.Barrier(10)
        def go():
            item = send_reply.load_send_proposals(self.ws, ["draft-001"], send_reply.RECORDS / "inbox")
            action = send_reply.resolve(item)[0]; barrier.wait(); send_reply.release(item[0], action)
        threads = [threading.Thread(target=go) for _ in range(10)]
        from contextlib import redirect_stdout; import io
        with redirect_stdout(io.StringIO()):
            [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(len(self.outbox), 1)

    def test_a_closed_mailbox_does_not_use_up_the_draft(self):
        def closed(msg): raise ConnectionRefusedError
        real, send_reply.smtp_send = send_reply.smtp_send, closed
        self.assertIn("does not answer", self.run_send(self.seal("draft-001"), "draft-001")[1])
        send_reply.smtp_send = real
        self.assertIn("SENT", self.run_send(self.seal("draft-001"), "draft-001")[1])

    # 6. what the seal covers
    def test_the_seal_covers_status_email_and_number(self):
        self.write("draft-006", "email-006", "Hello", status="flagged")
        seal = self.seal("draft-006")
        self.write("draft-006", "email-006", "Hello", status="draft")
        self.assertIn("seal mismatch", self.run_send(seal, "draft-006")[1])
        self.write("draft-001", "email-001", "Hello"); seal = self.seal("draft-001")
        self.write("draft-001", "email-002", "Hello")
        self.assertIn("seal mismatch", self.run_send(seal, "draft-001")[1])
        self.write("draft-003", "email-001", "Hello")
        self.assertNotEqual(self.seal("draft-003"), seal)
        self.assertEqual(self.outbox, [])

    # 7. one odd draft in the middle
    def test_one_odd_draft_does_not_stop_the_others(self):
        self.write("draft-003", "email-003", "Fine")
        good = json.loads((self.ws / "drafts/draft-001.json").read_text())
        odd = {"list": "[1]", "text": '"a"', "broken": "{", "nested": "[" * 150000, "big": json.dumps({**good, "body": "A" * 300000}), "number": "7",
               "body list": json.dumps({**good, "body": ["x"]}), "subject dict": json.dumps({**good, "subject": {"Bcc": "a"}}), "status list": json.dumps({**good, "status": ["draft"]}),
               "surrogate": '{"email_id":"email-002","body":"\\ud800","status":"draft","action":"send_email"}', "action list": json.dumps({**good, "email_id": "email-002", "action": ["send_email"]}),
               "no email": json.dumps({**good, "email_id": "email-999"}), "missing": None}
        for name, raw in odd.items():
            with self.subTest(name):
                self.outbox.clear(); path = self.ws / "drafts/draft-002.json"
                if path.exists(): path.unlink()
                if raw is not None: path.write_text(raw)
                result, out = self.run_send(self.seal("draft-001", "draft-002", "draft-003"), "draft-001", "draft-002", "draft-003")
                self.assertEqual((result, len(self.outbox)), (2, 2)); self.assertRegex(out, r"REFUSED: draft-002: .+")
                for d in ("001", "003"): (self.tmp / f"state/sent/draft-{d}.sent").unlink()


# The base class is only borrowed for its helpers: do not run its tests twice.
for _name in [n for n in dir(_Base) if n.startswith("test_")]:
    setattr(ReviewFixes, _name, None)
del _Base

if __name__ == "__main__":
    unittest.main()
