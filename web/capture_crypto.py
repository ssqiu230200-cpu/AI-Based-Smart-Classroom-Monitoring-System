# ============================================================
# SMART CLASSROOM - Critical emotion capture: encryption of the face photos (Step 2b)
#
# Every photo is encrypted with Fernet (AES-128 in CBC mode + HMAC-SHA256, from the "cryptography"
# package) BEFORE it reaches the database, and decrypted only in memory to show it to the lecturer.
#
# The key:
#   - lives ONLY in the .env file as CAPTURE_KEY=... (.env is in .gitignore) - never in the database,
#     the code, a log or Git
#   - is created automatically the first time it is needed, and is never printed
#   - if it is lost, the saved photos cannot be read any more. That is acceptable: every photo is
#     deleted within 7 days anyway, and the numbers (status, emotion, times) stay readable.
# ============================================================

import os

import config

KEY_NAME = "CAPTURE_KEY"


def _fernet_class():
    from cryptography.fernet import Fernet        # imported here: without the package the feature is off
    return Fernet


def ensure_key():
    """Makes sure CAPTURE_KEY exists: reads it from the environment (.env was loaded by config.py),
    otherwise creates a new random key and ADDS one line to .env. The key is never printed or logged."""
    if os.environ.get(KEY_NAME):
        return
    key = _fernet_class().generate_key().decode()
    # Append only (the other lines of .env, e.g. GEMINI_API_KEY, are never read or changed here)
    with open(config.ENV_PATH, "a", encoding="utf-8") as env_file:
        env_file.write(f"\n# Encryption key for the critical emotion capture photos (never share it)\n{KEY_NAME}={key}\n")
    os.environ[KEY_NAME] = key


def _fernet():
    ensure_key()
    return _fernet_class()(os.environ[KEY_NAME].encode())


def encrypt(photo_bytes):
    """JPEG bytes -> encrypted bytes (what is stored in critical_captures.image_enc)."""
    return _fernet().encrypt(photo_bytes)


def decrypt(encrypted_bytes):
    """Encrypted bytes -> JPEG bytes, or None if the key does not fit (e.g. the key was lost)."""
    from cryptography.fernet import InvalidToken
    try:
        return _fernet().decrypt(encrypted_bytes)
    except InvalidToken:
        return None
