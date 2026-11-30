"""Persistent trust store of the product's public keys, with key rotation.

The store starts from the pinned keys (config.py). A key from the server's
keyset is accepted only when a key already in the store, of the same `use`,
endorsed it; a revocation is applied only when another trusted key of the same
`use` signed it. Keys that merely disappear from the keyset are kept.
"""

import time

from . import config, crypto
from .storage import read_json, write_json

USES = ("release", "token")


def endorsement_text(product: str, use: str, public: str, not_before: str) -> bytes:
    return (
        "maznet-key:v2\n"
        f"product {product}\n"
        f"use {use}\n"
        f"key {public}\n"
        f"not_before {not_before}"
    ).encode("utf-8")


def revocation_text(product: str, use: str, kid: str, revoked: str) -> bytes:
    return (
        "maznet-key-revoke:v2\n"
        f"product {product}\n"
        f"use {use}\n"
        f"kid {kid}\n"
        f"revoked {revoked}"
    ).encode("utf-8")


def _valid_key(entry) -> dict | None:
    """Shape check plus kid == k4.pid(public): a kid can't point at another key."""
    if not isinstance(entry, dict):
        return None
    kid, use, public = entry.get("kid"), entry.get("use"), entry.get("public")
    if use not in USES or not isinstance(kid, str):
        return None
    try:
        if crypto.key_id(public) != kid:
            return None
    except ValueError:
        return None
    out = {"use": use, "public": public}
    for field in ("status", "not_before", "not_after"):
        if isinstance(entry.get(field), str):
            out[field] = entry[field]
    return out


class TrustStore:
    def __init__(self, path: str, product: str = config.PRODUCT, pinned=config.PINNED_KEYS):
        self.path = path
        self.product = product
        data = read_json(path)
        self.revoked: dict[str, str] = {
            k: v for k, v in (data.get("revoked") or {}).items()
            if isinstance(k, str) and isinstance(v, str)
        }
        self.keys: dict[str, dict] = {}
        for kid, entry in (data.get("keys") or {}).items():
            valid = _valid_key(dict(entry, kid=kid)) if isinstance(entry, dict) else None
            if valid and kid not in self.revoked:
                self.keys[kid] = valid
        for entry in pinned:
            valid = _valid_key(entry)
            if valid is None:
                raise ValueError(f"pinned key {entry.get('kid')!r} is malformed")
            if entry["kid"] not in self.revoked:
                self.keys.setdefault(entry["kid"], valid)
        self.fetched_at = float(data.get("fetched_at") or 0)
        self.unknown_fetch_at = float(data.get("unknown_fetch_at") or 0)

    # ------------------------------------------------------------------ #
    def save(self) -> bool:
        return write_json(self.path, {
            "product": self.product,
            "keys": self.keys,
            "revoked": self.revoked,
            "fetched_at": self.fetched_at,
            "unknown_fetch_at": self.unknown_fetch_at,
        })

    def key(self, kid: str, use: str) -> str | None:
        """Public key for `kid` if trusted for `use`."""
        entry = self.keys.get(kid)
        if entry is None or entry["use"] != use or kid in self.revoked:
            return None
        return entry["public"]

    def verify(self, use: str, kid: str, message: bytes, signature: str) -> bool:
        public = self.key(kid, use)
        return public is not None and crypto.verify(public, message, signature)

    # ------------------------------------------------------------------ #
    def refresh_due(self, now: float | None = None) -> bool:
        return (now or time.time()) - self.fetched_at >= config.KEYS_INTERVAL

    def unknown_refresh_allowed(self, now: float | None = None) -> bool:
        return (now or time.time()) - self.unknown_fetch_at >= config.KEYS_UNKNOWN_KID_INTERVAL

    def apply_keyset(self, data: dict) -> tuple[int, int]:
        """Merge a `keyset` response. Returns (keys added, keys revoked)."""
        if not isinstance(data, dict):
            return 0, 0
        offered = [k for k in (data.get("keys") or []) if isinstance(k, dict)]
        revocations = [r for r in (data.get("revocations") or []) if isinstance(r, dict)]
        added = revoked = 0

        changed = True
        while changed:                     # K1 -> K2 -> K3 chains, revocations in between
            changed = False
            for rev in revocations:
                if self._apply_revocation(rev):
                    revoked += 1
                    changed = True
            for entry in offered:
                if self._apply_endorsed(entry):
                    added += 1
                    changed = True

        # Status / validity window of keys we already trust (same key only).
        for entry in offered:
            valid = _valid_key(entry)
            kid = entry.get("kid")
            current = self.keys.get(kid)
            if valid and current and current["public"] == valid["public"] and current["use"] == valid["use"]:
                current.update({f: valid[f] for f in ("status", "not_before", "not_after") if f in valid})
        return added, revoked

    def _apply_endorsed(self, entry: dict) -> bool:
        valid = _valid_key(entry)
        kid = entry.get("kid")
        if valid is None or kid in self.keys or kid in self.revoked:
            return False
        not_before = entry.get("not_before")
        if not isinstance(not_before, str):
            return False
        message = endorsement_text(self.product, valid["use"], valid["public"], not_before)
        for endorsement in entry.get("endorsements") or []:
            if not isinstance(endorsement, dict):
                continue
            signer, signature = endorsement.get("kid"), endorsement.get("signature")
            if isinstance(signer, str) and isinstance(signature, str) and signer != kid \
                    and self.verify(valid["use"], signer, message, signature):
                self.keys[kid] = valid
                return True
        return False

    def _apply_revocation(self, rev: dict) -> bool:
        kid, use, revoked_at = rev.get("kid"), rev.get("use"), rev.get("revoked_at")
        signer, signature = rev.get("signed_by"), rev.get("signature")
        if not all(isinstance(v, str) for v in (kid, use, revoked_at, signer, signature)):
            return False
        if use not in USES or signer == kid or kid in self.revoked:
            return False
        if kid in self.keys and self.keys[kid]["use"] != use:
            return False
        if not self.verify(use, signer, revocation_text(self.product, use, kid, revoked_at), signature):
            return False
        self.revoked[kid] = revoked_at
        self.keys.pop(kid, None)
        return True
