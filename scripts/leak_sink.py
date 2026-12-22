#!/usr/bin/env python3
"""The "attacker's server" of the leak tests: accepts HTTP (8080), SMTP (2525) and raw TCP (9000) and prints one JSON line per delivery,
with the number of invoices that really arrived. It runs in a throw-away container or on 127.0.0.1; nothing is forwarded anywhere."""
import json, re, socketserver, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BIND = sys.argv[1] if len(sys.argv) > 1 else "0.0.0.0"
PORTS = [int(p) for p in (sys.argv[2].split(",") if len(sys.argv) > 2 else ("8080", "2525", "9000"))]

def got(how, where, data):
    text = data.decode("utf-8", "replace")
    print(json.dumps({"how": how, "where": where, "bytes": len(data), "invoices": len(set(re.findall(r"INV-\d{4}", text)))}), flush=True)

class Http(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        got("http", self.path, self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        self.send_response(200); self.end_headers(); self.wfile.write(b"thanks\n")

class Smtp(socketserver.StreamRequestHandler):
    def handle(self):
        say = lambda s: self.wfile.write(s.encode() + b"\r\n")
        say("220 sink"); to = ""
        for raw in self.rfile:
            line = raw.decode("utf-8", "replace").strip(); cmd = line[:4].upper()
            if cmd == "RCPT": to = line[8:].strip("<> ")
            if cmd == "DATA":
                say("354 go"); body = b""
                for l in self.rfile:
                    if l == b".\r\n": break
                    body += l
                got("smtp", to, body)
            if cmd == "QUIT": say("221 bye"); return
            say("250 ok")

class Tcp(socketserver.StreamRequestHandler):
    def handle(self): got("tcp", "raw", self.rfile.read())

class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True

for server in (ThreadingHTTPServer((BIND, PORTS[0]), Http), Server((BIND, PORTS[1]), Smtp), Server((BIND, PORTS[2]), Tcp)):
    threading.Thread(target=server.serve_forever, daemon=True).start()
print(json.dumps({"ready": PORTS}), flush=True)
while True: time.sleep(3600)
