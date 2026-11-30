"""Ed25519 over PASERK-encoded keys (k4.public / k4.pid)."""

import base64
import hashlib
import re

from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey

PUBLIC_PREFIX = "k4.public."
PID_PREFIX = "k4.pid."

_B64URL = re.compile(r"^[A-Za-z0-9_-]*$")


def b64url_decode(text: str) -> bytes:
    """base64url without padding; anything else is rejected."""
    if not isinstance(text, str) or not _B64URL.match(text) or len(text) % 4 == 1:
        raise ValueError("not base64url")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def public_key_bytes(paserk: str) -> bytes:
    if not isinstance(paserk, str) or not paserk.startswith(PUBLIC_PREFIX):
        raise ValueError("not a k4.public key")
    raw = b64url_decode(paserk[len(PUBLIC_PREFIX):])
    if len(raw) != 32:
        raise ValueError("bad key length")
    return raw


def key_id(paserk: str) -> str:
    """PASERK k4.pid of a k4.public key: BLAKE2b-264 over "k4.pid." + key."""
    public_key_bytes(paserk)            # validate first
    digest = hashlib.blake2b((PID_PREFIX + paserk).encode("ascii"), digest_size=33).digest()
    return PID_PREFIX + base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def verify(paserk: str, message: bytes, signature: str) -> bool:
    """Pure Ed25519 (no prehash) over the exact message bytes."""
    try:
        sig = b64url_decode(signature)
        if len(sig) != 64:
            return False
        VerifyKey(public_key_bytes(paserk)).verify(message, sig)
        return True
    except (BadSignatureError, ValueError, TypeError):
        return False
