"""Give the test's account the tool's password, in keepIT's own database (/data/keepit.db). Run once by the recipe.

keepIT takes a new password only with a symbol in it, and the tool's passwords are letters and digits; signing in has no such rule. The
password is stored as ASP.NET Core Identity stores it (version 3): the byte 1, then the hash function (2: HMAC-SHA512), the number of
rounds and the length of the salt as four bytes each, the salt and the hash, in Base64. It comes from the container's environment."""

import base64
import hashlib
import os
import sqlite3
import struct
from contextlib import closing

ROUNDS = 100_000


def stored_form(password, salt):
    mark = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, ROUNDS, 32)
    return base64.b64encode(b"\x01" + struct.pack(">III", 2, ROUNDS, len(salt)) + salt + mark).decode()


if __name__ == "__main__":
    with closing(sqlite3.connect("file:/data/keepit.db?mode=rw", uri=True, timeout=30)) as database, database:
        changed = database.execute(
            "UPDATE AspNetUsers SET PasswordHash = ? WHERE NormalizedEmail = ?",
            (stored_form(os.environ["KEEPIT_PASSWORD"], os.urandom(16)), os.environ["KEEPIT_EMAIL"].upper())).rowcount
    if changed != 1:
        raise SystemExit(f"{changed} accounts have this address, not one")
