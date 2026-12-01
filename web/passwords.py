# ============================================================
# SMART CLASSROOM - password hashing (2026-11-24)
#
#   hash_password(password)       a NEW bcrypt hash (cost 12) - used for new accounts and changed passwords
#   verify(stored, password)      True if the password matches the stored value:
#                                   bcrypt ("$2b$...")                  -> bcrypt.checkpw
#                                   older Werkzeug hashes (scrypt / pbkdf2) -> check_password_hash
#                                   plain text (very old databases)    -> constant-time compare (and migrated)
#   needs_rehash(stored)          True for anything that is not bcrypt yet: after a correct login the SAME
#                                 password is stored again as bcrypt (nobody's password changes)
#   migrate_plain_text(conn)      one-time: plain-text values -> bcrypt hashes (the same passwords keep working)
#
# Passwords and hashes are never printed or logged.
# bcrypt only reads the first 72 bytes of a password, so the password is first turned into a SHA-256 digest
# (base64): long passwords are fully used and two different long passwords never give the same hash.
# ============================================================

import base64
import hashlib
import hmac

import bcrypt
from werkzeug.security import check_password_hash

ROUNDS = 12                                    # about 0.2-0.4 s on this laptop: slow for an attacker, fine for a login
WERKZEUG_PREFIXES = ("scrypt:", "pbkdf2:")


def _prepare(password):
    return base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest())


def is_bcrypt(stored):
    return isinstance(stored, str) and stored.startswith(("$2a$", "$2b$", "$2y$"))


def is_hash(stored):
    return is_bcrypt(stored) or (isinstance(stored, str) and stored.startswith(WERKZEUG_PREFIXES))


def hash_password(password):
    return bcrypt.hashpw(_prepare(password), bcrypt.gensalt(ROUNDS)).decode("ascii")


def verify(stored, password):
    if not stored or password is None:
        return False
    if is_bcrypt(stored):
        try:
            return bcrypt.checkpw(_prepare(password), stored.encode("ascii"))
        except ValueError:
            return False
    if stored.startswith(WERKZEUG_PREFIXES):
        return check_password_hash(stored, password)
    return hmac.compare_digest(stored.encode("utf-8"), password.encode("utf-8"))     # legacy plain text


def needs_rehash(stored):
    return not is_bcrypt(stored)


def migrate_plain_text(connection):
    """One-time migration (runs at every start, does nothing when there is nothing to do): any password stored
    as plain text is replaced by its bcrypt hash, so the same password still logs in. Returns how many."""
    rows = connection.execute("SELECT id, password_hash FROM users").fetchall()
    changed = 0
    for row in rows:
        stored = row["password_hash"] if hasattr(row, "keys") else row[1]
        if stored and not is_hash(stored):
            connection.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                               (hash_password(stored), row["id"] if hasattr(row, "keys") else row[0]))
            changed += 1
    if changed:
        print(f"Passwords: {changed} plain-text password(s) were hashed (bcrypt). The same passwords still work.")
    return changed
