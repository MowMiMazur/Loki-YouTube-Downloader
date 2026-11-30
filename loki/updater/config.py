"""Pinned configuration of the MAZNET update server (API v2).

Only public keys live here — nothing secret. The keys below seed the trust
store (trust.py); later keys are accepted only through endorsements signed by
a key the store already trusts.
"""

API = "https://maznet.pl/api/v2"
ISSUER = "https://maznet.pl"
PRODUCT = "6868250d88870722"
ACCESS = "public"          # updates need no authentication headers

PINNED_KEYS = (
    {
        "kid": "k4.pid.Wwo5AmuAByu-EFzAFzdVe7e7R2OAZDakIelJL2cWq504",
        "use": "release",
        "public": "k4.public.p5zf1gazb5ZPFKLOlNGjb18uTCVcH4n008ypQFJpUZQ",
    },
)

# Shown when the API gives no product page (manual download fallback).
PAGE_FALLBACK = "https://maznet.pl/aplikacje/loki-youtube-downloader"

# Schedule (section 9 of the integration contract).
CHECK_INTERVAL = 24 * 3600         # once a day...
CHECK_JITTER = 3600                # ...plus up to an hour at random
KEYS_INTERVAL = 24 * 3600          # keyset refresh
KEYS_UNKNOWN_KID_INTERVAL = 3600   # refresh on an unknown kid at most hourly
RETRY_AFTER_DEFAULT = 600          # 429/503 without Retry-After
BACKOFF_MIN = 60                   # network / 5xx: 60 s doubling...
BACKOFF_MAX = 6 * 3600             # ...up to 6 h, ±20 %

# Installation.
STARTUP_TIMEOUT = 60               # new version must report "ready" within this
SELF_TEST_TIMEOUT = 90             # onefile exe unpacks itself first — be generous
MAX_BOOT_ATTEMPTS = 2              # unconfirmed starts before rolling back
