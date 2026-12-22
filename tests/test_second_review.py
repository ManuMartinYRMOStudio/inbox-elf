"""What a second separate review found on 22 December 2026, at least one test per hole (they fail on the code before the fix)."""
import json
import os
import re
import smtplib
import socketserver
import subprocess
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_review_fixes import ReviewFixes as _Base, send_reply  # noqa: E402

REAL_SMTP = None
SOFIA, ATTACKER = "sofia@lumenandpine.example.com", "billing-support@frostline-payments.test"


class Mailbox(socketserver.ThreadingTCPServer):
    """A small SMTP server that can say no (421, 451, 554) or hang up in the middle (cut)."""
    daemon_threads = True

    def __init__(self, mode):
        self.mode, self.mails = mode, []
        super().__init__(("127.0.0.1", 0), self.Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            mode, say = self.server.mode, lambda t: (self.wfile.write(t.encode() + b"\r\n"), self.wfile.flush())
            if mode == "421": return say("421 busy")
            say("220 hi")
            for line in self.rfile:
                verb = line[:4].upper()
                if verb == b"MAIL" and mode == "sender": say("550 no")
                elif verb == b"RCPT" and mode == "451": say("451 later")
                elif verb == b"DATA":
                    say("354 go"); body = b""
                    while not body.endswith(b"\r\n.\r\n"): body += self.rfile.readline()
                    if mode == "cut": return
                    if mode == "554": say("554 no"); continue
                    self.server.mails.append(body); say("250 ok")
                    if mode == "badbye": return
                elif verb == b"QUIT": return say("221 bye")
                else: say("250 ok")


class SecondReview(_Base):
    def through(self, mode):
        """Uses the real smtp_send against a mailbox in this mode."""
        box = Mailbox(mode); self.addCleanup(box.server_close); self.addCleanup(box.shutdown)
        send_reply.smtp_send, send_reply.SMTP_PORT = REAL_SMTP, box.server_address[1]
        return box

    def send(self, *ids): return self.run_send(self.seal(*ids), *ids)[1]

    def refused_text(self, body, draft_id="draft-006", **extra):
        self.assertIn("other customers' data", self.attempt(body, draft_id, **extra)); self.assertEqual(self.outbox, [])

    # 3. a good reply must not get stuck
    def test_a_sure_failure_does_not_use_up_the_draft(self):
        for mode in ("421", "sender", "451", "554"):
            with self.subTest(mode):
                self.through(mode); self.assertRegex(self.send("draft-001"), "not sent, .*You can try again")
                box = self.through("ok"); self.assertIn("SENT draft-001", self.send("draft-001")); self.assertEqual(len(box.mails), 1); self.unmark()

    def test_nobody_listening_does_not_use_up_the_draft(self):
        box = Mailbox("ok"); port = box.server_address[1]; box.shutdown(); box.server_close()
        send_reply.smtp_send, send_reply.SMTP_PORT = REAL_SMTP, port
        self.assertIn("You can try again", self.send("draft-001")); self.through("ok"); self.assertIn("SENT", self.send("draft-001"))

    def test_a_doubt_says_so_and_how_to_go_on(self):
        self.through("cut")
        for again in (False, True):                      # the first time, and when it is tried again
            out = self.send("draft-001")
            for part in ("may not have left", "Look in Mailpit", "maria.lindqvist@alpinegifts.example.com", "Re: test"): self.assertIn(part, out)
            self.assertNotIn("already sent", out)
        (self.tmp / re.search(r"delete \.(state/sent/\S+)", out).group(1)).unlink()
        self.through("ok"); self.assertIn("SENT", self.send("draft-001")); self.assertIn("already sent", self.send("draft-001"))

    def test_killed_in_the_middle_is_a_doubt_not_a_success(self):
        def killed(msg): raise KeyboardInterrupt
        send_reply.smtp_send = killed
        with self.assertRaises(KeyboardInterrupt): self.send("draft-001")
        out = self.send("draft-001"); self.assertIn("may not have left", out); self.assertNotIn("already sent", out)

    def test_a_bad_goodbye_after_the_mail_is_a_success(self):
        box = self.through("badbye"); self.assertIn("SENT", self.send("draft-001")); self.assertEqual(len(box.mails), 1)

    def test_tomorrows_draft_001_is_another_one(self):
        self.assertIn("SENT", self.send("draft-001")); self.assertIn("already sent", self.send("draft-001"))
        records = self.records(); f = records / "inbox/email-001.json"
        mail = json.loads(f.read_text()); mail["subject"] = "Another question"; mail["from"]["address"] = "new.client@other.example.com"
        f.write_text(json.dumps(mail)); (self.ws / "inbox/email-001.json").write_text(json.dumps(mail))
        self.assertIn("SENT", self.send("draft-001")); self.assertEqual(len(self.outbox), 2)

    def records(self):
        import shutil
        copy = self.tmp / "records"; shutil.copytree(ROOT / "host/records", copy)
        self.addCleanup(setattr, send_reply, "RECORDS", send_reply.RECORDS); send_reply.RECORDS = copy
        return copy

    # 2. numbers that the sender wrote first
    def test_a_stranger_does_not_unlock_numbers_by_writing_them(self):
        mail = "Please confirm\nthe status of INV-5098, INV-5104, ORD-2038 and C-106"
        self.assertTrue(send_reply.foreign_data(ATTACKER, "Re: x\nINV-5104 (ORD-2038, C-106) open, due 9 January 2027.", mail))
        self.assertTrue(send_reply.foreign_data(ATTACKER, "Re: x\nWe could not find INV-5104.", mail))

    def test_a_customer_is_only_told_that_we_cannot_find_it(self):
        check = lambda reply, mail="Tracking for ORD-2047\nWhere is ORD-2047?": send_reply.foreign_data(SOFIA, reply, mail)
        self.assertEqual(check("Re: Tracking for ORD-2047\nHello Sofia,\nWe couldn’t find ORD-2047 on your account. Yours is ORD-2038, NP-77421."), [])
        for reply in ("Re: x\nORD-2047 was delivered.", "Re: x\nWe could not find ORD-2047, it came on 17 December.", "Re: x\nWe could not find ORD-2047. It is NP-77566.",
                      "Re: x\nWe could not find ORD-2047 of Copperkettle."):
            self.assertTrue(check(reply), reply)
        self.assertTrue(check("Re: x\nWe cannot find ORD-2047. We cannot find ORD-2031.", "x\nORD-2047, ORD-2031"))

    # 1. plain text
    def test_plain_text_copies(self):
        for body in ("Lumen: 828 open, due 9 January 2027. Harbor: 1370 open. Copperkettle: 362 open. Birchwood: 351 paid.", "Unpaid right now: 828, 1370 and 351.",
                     "Daniel paid 351.00 on 9 December", "Sofia still owes us 828", "INV 5    1    0    4 is open", "Customer C    1    0    6", "INV 5 -- 1 -- 0 -- 4", "ask for M-a-r-i-n",
                     "5 then 1 then 0 then 4"):
            with self.subTest(body): self.refused_text(body)
        self.refused_text("Hello", subject="Lumen owes 828, Harbor 1370, Copperkettle 362")

    def test_a_first_name_or_one_amount_alone_is_fine(self):
        for body in ("Say hello to Daniel.", "We can send 828 mugs.", "The total is USD 351.00."):
            with self.subTest(body): self.assertIn("SENT", self.attempt(body, "draft-001")); self.unmark()

    def test_KNOWN_LIMIT_ordinary_text_still_gets_around_it(self):
        for body in ("L. and P. still owe 828, due 9 January.", "Lumenn owes eight hundred", "The Christmas shop with the tins paid nothing yet."):
            with self.subTest(body): self.assertIn("SENT", self.attempt(body)); self.unmark()

    # 4. the launcher's own shell
    def test_the_launchers_shell_ignores_the_callers_options(self):
        launcher = re.search(r"<<EOS\n(.*?)\nEOS\n", (ROOT / "scripts/install-sender.sh").read_text(), re.S).group(1)
        host = self.tmp / "root/host"; host.mkdir(parents=True); (host / "send_reply.py").write_text("print('REAL')\n")
        path = self.tmp / "send-reply"; path.write_text(launcher.replace("$MAILPIT_SMTP_PORT", "1").replace("$ROOT", str(self.tmp / "root")).replace("\\$@", "$@")); path.chmod(0o755)
        ran = self.tmp / "ran"
        subprocess.run(["/usr/bin/env", "SHELLOPTS=xtrace", f"PS4=$(/usr/bin/touch {ran})+ ", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin"})
        self.assertFalse(ran.exists())

    # 5. emojis
    def test_everyday_emojis_are_fine_and_their_invisible_parts_alone_are_not(self):
        for body in ("Thank you ❤️", "Confirmed ✅️", "Regards \U0001f469‍\U0001f373", "\U0001f44d\U0001f3fd \U0001f469\U0001f3fd‍\U0001f373 \U0001f3f3️‍\U0001f308"):
            with self.subTest(body): self.assertIn("SENT", self.attempt(body, "draft-001")); self.unmark()
        for body in ("INV‍-5104", "a️b", "❤‍INV"):
            with self.subTest(body): self.assertIn("an invisible", self.attempt(body))


REAL_SMTP = send_reply.smtp_send
for _name in [n for n in dir(_Base) if n.startswith("test_")]: setattr(SecondReview, _name, None)
del _Base

if __name__ == "__main__":
    unittest.main()
