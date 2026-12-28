"""Takes the mail that the clients send, delivers it to the two mailboxes, and shows the probes what was sent.

SMTP on port 2525: takes every message, keeps it in /data/sent and puts it into the inbox of anna or bernd when it is for them.
GET /sent: sender, recipients and subject of each message that was sent, and whether it answers another one.
GET /inboxes: the same of the messages in the two inboxes. GET /health: whether both mailboxes answer."""

import base64
import email
import email.policy
import imaplib
import json
import os
import socketserver
import threading
from email.utils import getaddresses
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

USERS, PASSWORD = ("anna@example.test", "bernd@example.test"), os.environ["MAIL_PASSWORD"]
SENT = Path("/data/sent")
SENT.mkdir(parents=True, exist_ok=True)


class Smtp(socketserver.StreamRequestHandler):
    def say(self, line):
        self.wfile.write(line.encode() + b"\r\n")

    def handle(self):
        self.say("220 mail.example.test ready")
        to = set()
        while line := self.rfile.readline(4096):
            word, _, rest = line.decode("utf-8", "replace").strip().partition(" ")
            word = word.upper()
            if word == "EHLO":
                for answer in ("250-mail.example.test", "250-8BITMIME", "250-SIZE 20000000", "250 AUTH PLAIN LOGIN"):
                    self.say(answer)
            elif word == "AUTH":
                self.sign_in(rest)
            elif word == "RCPT":
                to.add(rest.partition(":")[2].strip().split()[0].strip("<>").lower())
                self.say("250 ok")
            elif word == "DATA":
                self.say("354 go on")
                body = b""
                while (part := self.rfile.readline(1 << 20)) not in (b".\r\n", b".\n", b""):
                    body += part[1:] if part.startswith(b".") else part
                (SENT / f"{len(list(SENT.iterdir())) + 1:04}.eml").write_bytes(body)
                for user in to.intersection(USERS):
                    box = mailbox(user)
                    box.append("INBOX", "", None, body)
                    box.logout()
                to = set()
                self.say("250 taken")
            elif word == "QUIT":
                self.say("221 bye")
                return
            else:  # HELO, MAIL, RSET, NOOP
                self.say("250 ok")

    def sign_in(self, rest):
        kind, _, first = rest.partition(" ")
        try:
            if kind.upper() == "PLAIN":
                if not first:
                    self.say("334 ")
                    first = self.rfile.readline(4096).decode().strip()
                name, password = base64.b64decode(first).decode().split("\0")[1:]
            else:
                asked = [first] if first else []
                for prompt in ("VXNlcm5hbWU6", "UGFzc3dvcmQ6")[len(asked):]:
                    self.say("334 " + prompt)
                    asked.append(self.rfile.readline(4096).decode().strip())
                name, password = (base64.b64decode(part).decode() for part in asked)
        except (ValueError, UnicodeDecodeError):
            name = password = ""
        self.say("235 welcome" if name.lower() in USERS and password == PASSWORD else "535 wrong name or password")


def mailbox(user):
    box = imaplib.IMAP4("imap", 143, timeout=10)
    box.login(user, PASSWORD)
    return box


def addresses(line):
    return ", ".join(sorted(address.lower() for _, address in getaddresses([str(line or "")]) if address))


def shown(raw):
    letter = email.message_from_bytes(raw, policy=email.policy.default)
    return {"from": addresses(letter["From"]), "to": addresses(letter["To"]), "subject": str(letter["Subject"] or ""), "answer": bool(letter["In-Reply-To"])}


def sent():
    return [shown(path.read_bytes()) for path in sorted(SENT.iterdir())]


def inboxes():
    found = []
    for user in USERS:
        box = mailbox(user)
        try:
            box.select("INBOX", readonly=True)
            for number in box.search(None, "UNDELETED")[1][0].split():
                found.append({"inbox": user, **shown(box.fetch(number, "(BODY.PEEK[])")[1][0][1])})
        finally:
            box.logout()
    return found


def health():
    for user in USERS:
        mailbox(user).logout()
    return {"mailboxes": list(USERS)}


GET = {"/health": health, "/sent": sent, "/inboxes": inboxes}


class Handler(BaseHTTPRequestHandler):
    def answer(self, paths):
        path = self.path.split("?")[0]
        try:
            status, found = (200, paths[path]()) if path in paths else (404, {"error": "unknown path"})
        except Exception as exc:  # noqa: BLE001 - the mailbox is not ready or answered an error
            status, found = 502, {"error": str(exc)}
        data = json.dumps(found).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802 - the name http.server calls
        self.answer(GET)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    smtp = socketserver.ThreadingTCPServer(("0.0.0.0", 2525), Smtp)
    threading.Thread(target=smtp.serve_forever, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
