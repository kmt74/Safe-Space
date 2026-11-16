"""Exercise actual smtplib/email serialization against a loopback SMTP sink."""

import socketserver
import threading
from email import policy
from email.parser import BytesParser

from backend import account_mail
from backend.config import settings


def test_smtp_message_uses_configured_origin_fragment_and_no_remote_delivery(monkeypatch):
    messages = []

    class SMTPHandler(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(b"220 local-test-smtp\r\n")
            while line := self.rfile.readline():
                command = line.upper().split(b" ", 1)[0].strip()
                if command in (b"EHLO", b"HELO"):
                    self.wfile.write(b"250 local-test-smtp\r\n")
                elif command in (b"MAIL", b"RCPT", b"RSET", b"NOOP"):
                    self.wfile.write(b"250 OK\r\n")
                elif command == b"DATA":
                    self.wfile.write(b"354 End with dot\r\n")
                    payload = []
                    while (part := self.rfile.readline()) not in (b".\r\n", b""):
                        payload.append(part)
                    messages.append(
                        BytesParser(policy=policy.default).parsebytes(b"".join(payload))
                    )
                    self.wfile.write(b"250 accepted\r\n")
                elif command == b"QUIT":
                    self.wfile.write(b"221 bye\r\n")
                    break
                else:
                    self.wfile.write(b"500 unknown\r\n")

    with socketserver.TCPServer(("127.0.0.1", 0), SMTPHandler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for key, value in dict(
                smtp_host="127.0.0.1",
                smtp_port=server.server_address[1],
                smtp_security="none",
                smtp_username="",
                public_app_url="https://accounts.example.test",
                smtp_from="SafeSpace <noreply@example.test>",
            ).items():
                monkeypatch.setattr(settings, key, value)
            account_mail.send_message("owner@example.test", "verify", "test-token-value")
            account_mail.send_message("owner@example.test", "reset", "different-test-token")
        finally:
            server.shutdown()
            thread.join(timeout=5)
    assert len(messages) == 2
    assert messages[0]["To"] == "owner@example.test"
    assert "Xác minh" in messages[0]["Subject"]
    assert (
        "https://accounts.example.test/#verify-email=test-token-value" in messages[0].get_content()
    )
    assert (
        "https://accounts.example.test/#reset-password=different-test-token"
        in messages[1].get_content()
    )
