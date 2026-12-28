"""Reading a sign-in code from the test account's mailbox, on the user's own mail server.

Sites send a code by email when an account signs in from a new device (GitHub's "device
verification") or when it is created. The agent never sees the mailbox or the code: it types
the marker <<email_code>>, and the step executor asks this module for the code (secretvalues.py).

The mailbox is read over IMAP. Where it is, and its account and password, are personal, so
they come from .env (PARITY_MAIL_HOST, PARITY_MAIL_PORT, PARITY_MAIL_SECURITY, PARITY_MAIL_USER,
PARITY_MAIL_PASSWORD, PARITY_MAIL_FOLDER). Which message holds the code is the service's
business and is set in service.toml [mail]. Messages are read with BODY.PEEK, so they stay unread.
"""

from __future__ import annotations

import email
import html
import imaplib
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import Message
from email.utils import parsedate_to_datetime
from typing import Any

from .config import MailConfig
from .errors import ActionError, EnvError

SECURITY_MODES = ("ssl", "starttls", "none")
_LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
_RECENT = 30  # messages looked at per poll, newest first
_POLL_S = 5.0
_CLOCK_SKEW = timedelta(seconds=90)  # a mail server's clock may run a little behind


@dataclass(frozen=True)
class MailboxSettings:
    host: str
    port: int
    security: str
    user: str
    password: str
    folder: str

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> MailboxSettings:
        def get(name: str) -> str:
            return env.get(name, "").strip()

        host, user, password = get("PARITY_MAIL_HOST"), get("PARITY_MAIL_USER"), env.get("PARITY_MAIL_PASSWORD", "")
        missing = [name for name, value in (("PARITY_MAIL_HOST", host), ("PARITY_MAIL_USER", user),
                                            ("PARITY_MAIL_PASSWORD", password)) if not value]
        if missing:
            raise EnvError(f"reading sign-in codes needs the test mailbox in .env: {', '.join(missing)} not set")
        security = get("PARITY_MAIL_SECURITY") or "ssl"
        if security not in SECURITY_MODES:
            raise EnvError(f"PARITY_MAIL_SECURITY must be one of {', '.join(SECURITY_MODES)}")
        if security == "none" and host not in _LOCAL_HOSTS:
            raise EnvError("PARITY_MAIL_SECURITY=none sends the mailbox password unencrypted; "
                           "it is allowed only for a mail server on this machine (127.0.0.1)")
        port_text = get("PARITY_MAIL_PORT") or ("993" if security == "ssl" else "143")
        if not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
            raise EnvError("PARITY_MAIL_PORT must be a port number")
        return cls(host=host, port=int(port_text), security=security, user=user, password=password,
                   folder=get("PARITY_MAIL_FOLDER") or "INBOX")


def message_text(message: Message) -> str:
    """The readable text of a message: its text/plain parts, or its HTML with the tags removed."""
    plain: list[str] = []
    markup: list[str] = []
    for part in message.walk():
        if part.is_multipart() or part.get_content_maintype() != "text":
            continue
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            continue
        text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        (plain if part.get_content_subtype() == "plain" else markup).append(text)
    if plain:
        return "\n".join(plain)
    stripped = re.sub(r"<(script|style)\b.*?</\1>", " ", "\n".join(markup), flags=re.DOTALL | re.IGNORECASE)
    return html.unescape(re.sub(r"<[^>]+>", " ", stripped))


def _sent_at(message: Message) -> datetime | None:
    try:
        sent = parsedate_to_datetime(message.get("Date", ""))
    except (TypeError, ValueError):
        return None
    return sent if sent.tzinfo is not None else sent.replace(tzinfo=UTC)


def find_code(messages: list[Message], mail: MailConfig, since: datetime, used: set[str]) -> tuple[str, str] | None:
    """(code, message id) from the newest matching message sent after `since`, or None.

    A message whose code was already used in this run is skipped, so a second sign-in
    never types the first one's code again.
    """
    pattern = re.compile(mail.code_pattern)
    newest_first = sorted(messages, key=lambda m: _sent_at(m) or datetime.min.replace(tzinfo=UTC), reverse=True)
    for message in newest_first:
        sent = _sent_at(message)
        if sent is None or sent < since - _CLOCK_SKEW:
            continue
        if mail.from_contains.casefold() not in str(message.get("From", "")).casefold():
            continue
        subject = str(message.get("Subject", ""))
        if mail.subject_contains and mail.subject_contains.casefold() not in subject.casefold():
            continue
        key = str(message.get("Message-ID", "")) or f"{sent.isoformat()}|{subject}"
        if key in used:
            continue
        match = pattern.search(subject + "\n" + message_text(message))
        if match:
            return match.group(1), key
    return None


class Mailbox:
    """Waits for a sign-in code to arrive in the test mailbox."""

    def __init__(
        self,
        settings: MailboxSettings,
        mail: MailConfig,
        *,
        connect: Callable[[MailboxSettings], Any] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._mail = mail
        self._connect = connect or _connect
        self._sleep = sleep
        self._clock = clock
        self._used: set[str] = set()

    def wait_for_code(self, since: datetime) -> str:
        deadline = self._clock() + self._mail.wait_s
        while True:
            found = find_code(self._recent(since), self._mail, since, self._used)
            if found is not None:
                code, key = found
                self._used.add(key)
                return code
            if self._clock() >= deadline:
                raise ActionError(
                    f"no message from '{self._mail.from_contains}' with a code arrived in the test mailbox "
                    f"within {self._mail.wait_s} s; if the site offers to send the code again, do that"
                )
            self._sleep(_POLL_S)

    def _recent(self, since: datetime) -> list[Message]:
        settings = self._settings
        try:
            client = self._connect(settings)
            try:
                client.login(settings.user, settings.password)
                status, _ = client.select(settings.folder, readonly=True)
                if status != "OK":
                    raise EnvError(f"the test mailbox has no folder '{settings.folder}'")
                day = (since - timedelta(days=1)).strftime("%d-%b-%Y")
                status, data = client.uid("SEARCH", None, "SINCE", day)
                if status != "OK" or not data or not data[0]:
                    return []
                messages: list[Message] = []
                for uid in data[0].split()[-_RECENT:]:
                    status, parts = client.uid("FETCH", uid, "(BODY.PEEK[])")
                    if status != "OK":
                        continue
                    for part in parts or []:
                        if isinstance(part, tuple) and len(part) == 2 and isinstance(part[1], bytes):
                            messages.append(email.message_from_bytes(part[1]))
                return messages
            finally:
                try:
                    client.logout()
                except (imaplib.IMAP4.error, OSError):
                    pass
        except imaplib.IMAP4.error as exc:
            raise EnvError(f"the test mailbox at {settings.host} refused the request: {exc}") from exc
        except OSError as exc:
            raise EnvError(f"could not reach the test mailbox at {settings.host}:{settings.port}: {exc}") from exc


def _connect(settings: MailboxSettings) -> Any:
    if settings.security == "ssl":
        return imaplib.IMAP4_SSL(settings.host, settings.port, timeout=30)
    client = imaplib.IMAP4(settings.host, settings.port, timeout=30)
    if settings.security == "starttls":
        client.starttls()
    return client
