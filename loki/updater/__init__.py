"""Self-update from the MAZNET distribution server (API v2, signed releases).

    config     pinned server address, product id and public keys
    crypto     Ed25519 / PASERK helpers
    trust      persistent trust store with key rotation and revocation
    manifest   the signed release manifest and platform file selection
    client     HTTPS client (envelope, Retry-After, streamed download)
    installer  self-test, swap of the running exe, rollback
    service    schedule and orchestration (Updater), boot guard, --self-test
"""

from .service import Updater, boot, self_test

__all__ = ["Updater", "boot", "self_test"]
