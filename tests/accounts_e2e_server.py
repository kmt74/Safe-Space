"""Loopback-only API + SMTP inbox for the opt-in account E2E runner.

This helper runs only when explicitly invoked. Its DB and credentials are
provided by scripts/test_accounts_e2e.py; it never sends mail externally.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import json
import os
import socketserver
import threading
import time
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def main():
    import uvicorn
    from alembic import command
    from alembic.config import Config

    from backend.account_mail import deliver_pending
    from backend.seed import seed

    command.upgrade(Config("config/alembic.ini"), "head")
    seed()
    messages = []
    lock = threading.Lock()

    class SMTP(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(b"220 test-inbox\r\n")
            while line := self.rfile.readline():
                cmd = line.upper().split(b" ", 1)[0].strip()
                if cmd in (b"EHLO", b"HELO", b"MAIL", b"RCPT", b"RSET", b"NOOP"):
                    self.wfile.write(b"250 OK\r\n")
                elif cmd == b"DATA":
                    self.wfile.write(b"354 End with dot\r\n")
                    chunks = []
                    while (part := self.rfile.readline()) not in (b".\r\n", b""):
                        chunks.append(part)
                    message = BytesParser(policy=policy.default).parsebytes(b"".join(chunks))
                    with lock:
                        messages.append({"to": message["To"], "body": message.get_content()})
                    self.wfile.write(b"250 accepted\r\n")
                elif cmd == b"QUIT":
                    self.wfile.write(b"221 bye\r\n")
                    break
                else:
                    self.wfile.write(b"500 unknown\r\n")

    class Inbox(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            with lock:
                data = list(messages)
            payload = json.dumps(data if self.path == "/messages" else {"status": "ok"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    smtp = socketserver.ThreadingTCPServer(("127.0.0.1", int(os.environ["SMTP_PORT"])), SMTP)
    inbox = ThreadingHTTPServer(("127.0.0.1", int(os.environ["ACCOUNT_TEST_INBOX_PORT"])), Inbox)
    for server in (smtp, inbox):
        threading.Thread(target=server.serve_forever, daemon=True).start()

    def mail_loop():
        while True:
            deliver_pending()
            time.sleep(0.2)

    threading.Thread(target=mail_loop, daemon=True).start()
    uvicorn.run(
        "backend.api:app",
        host="127.0.0.1",
        port=int(os.environ["ACCOUNT_TEST_API_PORT"]),
        log_level="warning",
    )


if __name__ == "__main__":
    main()
