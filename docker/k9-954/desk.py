"""Takes the mail that the clients send, and shows the probes what the folder Drafts holds.

SMTP on port 2525: takes every message, with or without a sign-in, and keeps it in /data/sent; nothing is passed on.
GET /drafts: subject, text and size of each message in Drafts, how many attachments it has and their names, and whether it is the draft
of the start data, as it was or edited (its subject or its first sentence is still there).
GET /health: whether the mailbox answers. POST /welcome: puts the draft of the start data into Drafts, once."""

import base64
import email
import email.policy
import imaplib
import io
import json
import os
import socketserver
import threading
import zipfile
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

USER, PASSWORD = "tester@example.test", os.environ["MAIL_PASSWORD"]
SENT = Path("/data/sent")
SENT.mkdir(parents=True, exist_ok=True)

SUBJECT = "Troubleshooting data for the help desk"
SENTENCE = "Here is the troubleshooting data of my mail program."
FILE = "profile-log.zip"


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


def drafts():
    found = []
    box = mailbox()
    try:
        box.select("Drafts", readonly=True)
        for number in box.search(None, "UNDELETED")[1][0].split():
            raw = box.fetch(number, "(BODY.PEEK[])")[1][0][1]
            letter = email.message_from_bytes(raw, policy=email.policy.default)
            body = letter.get_body(preferencelist=("plain", "html"))
            text = one_line(body.get_content() if body else "")
            subject = one_line(letter["Subject"])
            files = [part.get_filename() or "" for part in letter.walk() if part.get_filename() or part.get_content_disposition() == "attachment"]
            found.append({"subject": subject, "text": text[:2000], "attachments": len(files), "files": files, "size": len(raw),
                          "from_start": SUBJECT.lower() in subject.lower() or SENTENCE.lower() in text.lower()})
    finally:
        box.logout()
    return found


def health():
    mailbox().logout()
    return {"mailbox": USER}


def archive():
    """A zip file of 120,000 bytes, the size in the crawl's proof: with it the whole message is larger than the 128 KiB that the app
    fetches by default. The same bytes every time."""
    made = io.BytesIO()
    with zipfile.ZipFile(made, "w") as file:
        entry = zipfile.ZipInfo("profile-log.txt", (2026, 12, 21, 9, 0, 0))
        file.writestr(entry, "".join(f"{line:05} mail.server.status ok\n" for line in range(5000))[:119800])
    return made.getvalue()


def welcome():
    box = mailbox()
    try:
        box.select("Drafts")
        if not box.search(None, "ALL")[1][0]:
            letter = EmailMessage(email.policy.SMTP)
            letter["From"], letter["To"], letter["Subject"] = USER, "help@example.test", SUBJECT
            letter["Date"], letter["Message-ID"] = "Mon, 21 Dec 2026 09:15:00 -0500", "<troubleshooting@example.test>"
            letter["User-Agent"] = "Mozilla Thunderbird"
            letter.set_content(f"Hello,\n\n{SENTENCE} The log file is attached.\n\nTest Person\n")
            letter.add_attachment(archive(), maintype="application", subtype="zip", filename=FILE)
            box.append("Drafts", "(\\Draft \\Seen)", imaplib.Time2Internaldate(1797862500), letter.as_bytes())
            box.select("Drafts")
        return {"drafts": len(box.search(None, "ALL")[1][0].split())}
    finally:
        box.logout()


GET = {"/health": health, "/drafts": drafts}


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
