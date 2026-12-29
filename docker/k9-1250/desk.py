"""Takes the mail that the clients send, and shows the probes what the inbox holds.

SMTP on port 2525: takes every message, with or without a sign-in, and keeps it in /data/sent; nothing is passed on.
GET /inbox: of each message in the inbox its sender and subject, whether the server holds it as read and as answered (the IMAP flags
\\Seen and \\Answered), and how many answers to it were sent by SMTP.
GET /health: whether the mailbox answers. POST /welcome: puts the one letter of the start data into the inbox, once."""

import base64
import email
import email.policy
import imaplib
import json
import os
import re
import socketserver
import threading
from email.message import EmailMessage
from email.utils import parseaddr
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

USER, PASSWORD = "tester@example.test", os.environ["MAIL_PASSWORD"]
SENT = Path("/data/sent")
SENT.mkdir(parents=True, exist_ok=True)


class Smtp(socketserver.StreamRequestHandler):
    def say(self, line):
        self.wfile.write(line.encode() + b"\r\n")

    def handle(self):
        self.say("220 mail.example.test ready")
        while line := self.rfile.readline(4096):
            word, _, rest = line.decode("utf-8", "replace").strip().partition(" ")
            word = word.upper()
            if word == "EHLO":
                for answer in ("250-mail.example.test", "250-8BITMIME", "250-SIZE 20000000", "250 AUTH PLAIN LOGIN"):
                    self.say(answer)
            elif word == "AUTH":
                self.sign_in(rest)
            elif word == "DATA":
                self.say("354 go on")
                body = b""
                while (part := self.rfile.readline(1 << 20)) not in (b".\r\n", b".\n", b""):
                    body += part[1:] if part.startswith(b".") else part
                (SENT / f"{len(list(SENT.iterdir())) + 1:04}.eml").write_bytes(body)
                self.say("250 taken")
            elif word == "QUIT":
                self.say("221 bye")
                return
            else:  # HELO, MAIL, RCPT, RSET, NOOP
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
        self.say("235 welcome" if (name.lower(), password) == (USER, PASSWORD) else "535 wrong name or password")


def mailbox():
    box = imaplib.IMAP4("imap", 143, timeout=10)
    box.login(USER, PASSWORD)
    return box


def one_line(text):
    return " ".join(str(text or "").split())


def bare(subject):
    return re.sub(r"^((re|aw)\s*:\s*)+", "", one_line(subject), flags=re.I).lower()


def answers(letter, sent):
    """How many of the sent messages answer this one: they name its id, or go to its sender with its subject after 'Re:'."""
    ident, sender, subject = one_line(letter["Message-ID"]), parseaddr(str(letter["From"]))[1].lower(), one_line(letter["Subject"])
    count = 0
    for item in sent:
        named = ident in one_line(item["In-Reply-To"]) + " " + one_line(item["References"])
        count += named or (sender in str(item["To"] or "").lower() and one_line(item["Subject"]).lower() != subject.lower()
                           and bare(item["Subject"]) == bare(subject))
    return count


def inbox():
    sent = [email.message_from_bytes(path.read_bytes(), policy=email.policy.default) for path in sorted(SENT.iterdir())]
    found = []
    box = mailbox()
    try:
        box.select("INBOX", readonly=True)
        for number in box.search(None, "UNDELETED")[1][0].split():
            head, raw = box.fetch(number, "(FLAGS BODY.PEEK[])")[1][0]
            flags = {flag.decode().lower() for flag in imaplib.ParseFlags(head)}
            letter = email.message_from_bytes(raw, policy=email.policy.default)
            found.append({"from": parseaddr(str(letter["From"]))[1].lower(), "subject": one_line(letter["Subject"]), "read": "\\seen" in flags,
                          "answered": "\\answered" in flags, "answers_sent": answers(letter, sent)})
    finally:
        box.logout()
    return found


def health():
    mailbox().logout()
    return {"mailbox": USER}


def welcome():
    box = mailbox()
    try:
        box.select("INBOX")
        if not box.search(None, "ALL")[1][0]:
            letter = EmailMessage()
            letter["From"], letter["To"], letter["Subject"] = "Mira Holm <mira@example.test>", USER, "Opening hours"
            letter["Date"], letter["Message-ID"] = "Mon, 21 Dec 2026 09:15:00 -0500", "<opening-hours@example.test>"
            letter.set_content("Hello,\n\ncan you send me the address of the page with the opening hours of the harbour museum?\n\nMira\n")
            box.append("INBOX", "", imaplib.Time2Internaldate(1797862500), letter.as_bytes())
            box.select("INBOX")
        return {"inbox": len(box.search(None, "ALL")[1][0].split())}
    finally:
        box.logout()


GET = {"/health": health, "/inbox": inbox}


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

    def do_POST(self):  # noqa: N802
        self.answer({"/welcome": welcome})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    smtp = socketserver.ThreadingTCPServer(("0.0.0.0", 2525), Smtp)
    threading.Thread(target=smtp.serve_forever, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
