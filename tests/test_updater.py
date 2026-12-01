"""Tests of loki/updater — the cases required by the integration contract (section 11).

Run: python -m unittest discover -s tests -v
"""

import base64
import hashlib
import io
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from email.message import Message
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nacl.signing import SigningKey  # noqa: E402

from loki import APP_VERSION  # noqa: E402
from loki.updater import client as client_mod  # noqa: E402
from loki.updater import config, crypto, installer, manifest, service  # noqa: E402
from loki.updater.client import (Client, DownloadInvalid, LinkExpired, Rejected,  # noqa: E402
                                 RetryLater, Transient, stream_to_file)
from loki.updater.manifest import ManifestError  # noqa: E402
from loki.updater.trust import TrustStore, endorsement_text, revocation_text  # noqa: E402

# --- contract test vector (test keys, not for production) --------------------
VEC_PUBLIC = "k4.public.OuyITTYI1WpSa446IgpOW9j31eQHIrrazyFmQB2S0Dc"
VEC_KID = "k4.pid.95yM0sWOXxyexRrMVPO61eENJ-ceodN61NkNQQmjRF_H"
VEC_PRODUCT = "3f9a6c1e8b2d4a70"
VEC_SIGNED = (
    "maznet-release:v2\n"
    "product 3f9a6c1e8b2d4a70\n"
    "version 1.4.0\n"
    "released 2026-11-30T18:00:00+00:00\n"
    "file 767e765ada7934af73300bd5ba396085614b43e9f8370c4923e2ce441f85faa9 1048576 linux-x86_64 "
    "example-app-1.4.0-linux-x86_64.tar.gz\n"
    "file c651cc280143f58bf42b01285af54a04eb68301bc21b8c607df098c8fb7da735 2097152 windows-x86_64 "
    "example-app-1.4.0-windows-x86_64.zip"
)
VEC_SIGNATURE = "Scr0usp3ymInFdapXCY7kk5puT_WulAPp6U6S1DiXONIFDYhjYp8QA854xrEzEXpOOdhMvKJOWbTLe66MZQfBQ"
VEC_NEW_PUBLIC = "k4.public.YWnWQxXRBdGwSqYJaUyh5mgWUhcqKNj70V17E4z7FI4"
VEC_NEW_NOT_BEFORE = "2027-01-01T00:00:00+00:00"
VEC_ENDORSEMENT = "77DCDpsPD1CTbDs6GrK7ic8SyHOzeBlMvdtqkJqe7l_P-vf2lsu3af6CqzOIgprA0PTqPO7QhmuqfUfBpD-jBA"

VEC_KEY = {"kid": VEC_KID, "use": "release", "public": VEC_PUBLIC}


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


class TestKey:
    """A freshly generated Ed25519 key in PASERK form."""

    def __init__(self, use: str = "release"):
        self.sk = SigningKey.generate()
        self.public = "k4.public." + b64url(bytes(self.sk.verify_key))
        self.kid = crypto.key_id(self.public)
        self.use = use

    def entry(self) -> dict:
        return {"kid": self.kid, "use": self.use, "public": self.public}

    def sign(self, message: bytes) -> str:
        return b64url(self.sk.sign(message).signature)


def flip(text: str, index: int) -> str:
    ch = text[index]
    return text[:index] + ("B" if ch != "B" else "C") + text[index + 1:]


def bump(version: str, by: int = 1) -> str:
    a, b, c = (int(x) for x in version.split("."))
    return f"{a}.{b}.{c + by}"


def lower(version: str) -> str:
    a, b, c = (int(x) for x in version.split("."))
    return f"{a}.{b}.{c - 1}" if c else f"{a}.{b - 1}.99" if b else f"{a - 1}.99.99"


def make_signed(product: str, version: str, released: str, files: list[tuple]) -> str:
    lines = ["maznet-release:v2", f"product {product}", f"version {version}", f"released {released}"]
    lines += [f"file {sha} {size} {plat} {name}" for sha, size, plat, name in files]
    return "\n".join(lines)


# ============================================================================ #
# 1. Signature: the vector passes, one changed byte fails
# ============================================================================ #
class SignatureTests(unittest.TestCase):
    def test_vector_kid_is_pasERK_pid(self):
        self.assertEqual(crypto.key_id(VEC_PUBLIC), VEC_KID)

    def test_pinned_production_key_matches_its_kid(self):
        for key in config.PINNED_KEYS:
            self.assertEqual(crypto.key_id(key["public"]), key["kid"])

    def test_vector_signature_ok(self):
        self.assertTrue(crypto.verify(VEC_PUBLIC, VEC_SIGNED.encode(), VEC_SIGNATURE))

    def test_changed_text_rejected(self):
        tampered = VEC_SIGNED.replace("version 1.4.0", "version 1.4.1")
        self.assertFalse(crypto.verify(VEC_PUBLIC, tampered.encode(), VEC_SIGNATURE))
        raw = bytearray(VEC_SIGNED.encode())
        raw[30] ^= 0x01
        self.assertFalse(crypto.verify(VEC_PUBLIC, bytes(raw), VEC_SIGNATURE))

    def test_changed_signature_rejected(self):
        for i in (0, 40, 85):
            self.assertFalse(crypto.verify(VEC_PUBLIC, VEC_SIGNED.encode(), flip(VEC_SIGNATURE, i)))

    def test_trailing_newline_or_padding_rejected(self):
        self.assertFalse(crypto.verify(VEC_PUBLIC, (VEC_SIGNED + "\n").encode(), VEC_SIGNATURE))
        self.assertFalse(crypto.verify(VEC_PUBLIC, VEC_SIGNED.encode(), VEC_SIGNATURE + "=="))


# ============================================================================ #
# 2. Unknown kid and a kid with use "token"
# ============================================================================ #
class TrustLookupTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "keys.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_known_release_key_verifies(self):
        store = TrustStore(self.path, VEC_PRODUCT, pinned=[VEC_KEY])
        self.assertTrue(store.verify("release", VEC_KID, VEC_SIGNED.encode(), VEC_SIGNATURE))

    def test_unknown_kid_rejected(self):
        store = TrustStore(self.path, VEC_PRODUCT, pinned=[TestKey().entry()])
        self.assertFalse(store.verify("release", VEC_KID, VEC_SIGNED.encode(), VEC_SIGNATURE))

    def test_token_key_rejected_for_release(self):
        store = TrustStore(self.path, VEC_PRODUCT, pinned=[dict(VEC_KEY, use="token")])
        self.assertFalse(store.verify("release", VEC_KID, VEC_SIGNED.encode(), VEC_SIGNATURE))

    def test_kid_must_match_key(self):
        with self.assertRaises(ValueError):
            TrustStore(self.path, VEC_PRODUCT, pinned=[dict(VEC_KEY, kid=TestKey().kid)])

    def test_store_persists(self):
        store = TrustStore(self.path, VEC_PRODUCT, pinned=[VEC_KEY])
        store.fetched_at = 123.0
        self.assertTrue(store.save())
        again = TrustStore(self.path, VEC_PRODUCT, pinned=[])
        self.assertEqual(again.key(VEC_KID, "release"), VEC_PUBLIC)
        self.assertEqual(again.fetched_at, 123.0)


# ============================================================================ #
# 3. Manifest content: other product, lower/equal version, earlier release
# ============================================================================ #
class ManifestTests(unittest.TestCase):
    def test_vector_parses(self):
        m = manifest.parse(VEC_SIGNED, VEC_PRODUCT)
        self.assertEqual(m.version, "1.4.0")
        self.assertEqual(len(m.files), 2)
        self.assertEqual(m.files[1].size, 2097152)

    def test_other_product_rejected(self):
        with self.assertRaises(ManifestError) as ctx:
            manifest.parse(VEC_SIGNED, "0000000000000000")
        self.assertEqual(ctx.exception.code, "wrong_product")

    def test_lower_or_equal_version_rejected(self):
        m = manifest.parse(VEC_SIGNED, VEC_PRODUCT)
        for installed in ("1.4.0", "1.4.1", "2.0.0"):
            with self.assertRaises(ManifestError) as ctx:
                manifest.check_not_older(m, installed, "")
            self.assertEqual(ctx.exception.code, "not_newer")
        manifest.check_not_older(m, "1.3.9", "")

    def test_earlier_release_rejected(self):
        m = manifest.parse(VEC_SIGNED, VEC_PRODUCT)
        with self.assertRaises(ManifestError) as ctx:
            manifest.check_not_older(m, "1.0.0", "2026-12-01T00:00:00+00:00")
        self.assertEqual(ctx.exception.code, "older_release")
        manifest.check_not_older(m, "1.0.0", "2026-11-30T18:00:00+00:00")

    def test_malformed_rejected(self):
        bad = [
            VEC_SIGNED.replace("maznet-release:v2", "maznet-release:v1"),
            VEC_SIGNED.replace("version 1.4.0", "version v1.4.0"),
            VEC_SIGNED.replace(" 1048576 ", " 1048576 extra "),
            VEC_SIGNED.replace("example-app-1.4.0-linux-x86_64.tar.gz", "../evil.tar.gz"),
            "\n".join(VEC_SIGNED.split("\n")[:4]),
        ]
        for text in bad:
            with self.assertRaises(ManifestError):
                manifest.parse(text, VEC_PRODUCT)


class PlatformSelectionTests(unittest.TestCase):
    F = "0" * 64

    def m(self, *platforms):
        files = [manifest.FileEntry(self.F, 1, p, f"app-{i}.exe") for i, p in enumerate(platforms)]
        return manifest.Manifest("1.0.0", "2026-11-30T18:00:00+00:00", files)

    def test_exact_platform_wins(self):
        self.assertEqual(manifest.select_file(self.m(None, "windows-x86_64"), "windows-x86_64").name,
                         "app-1.exe")

    def test_generic_fallback(self):
        self.assertEqual(manifest.select_file(self.m("linux-x86_64", None), "windows-x86_64").name,
                         "app-1.exe")

    def test_ambiguous_or_missing_is_error(self):
        for case in (self.m(None, None), self.m("linux-x86_64"),
                     self.m("windows-x86_64", "windows-x86_64", None)):
            with self.assertRaises(ManifestError):
                manifest.select_file(case, "windows-x86_64")

    def test_label_format(self):
        label = manifest.platform_label()
        self.assertTrue(label is None or "-" in label)


# ============================================================================ #
# 4. Download: longer than the manifest aborts, wrong SHA-256 deletes the file
# ============================================================================ #
class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def leftovers(self):
        return [n for n in os.listdir(self.dir) if n.startswith(client_mod.TEMP_PREFIX)]

    def test_good_file(self):
        data = os.urandom(200_000)
        path = stream_to_file(io.BytesIO(data), len(data), hashlib.sha256(data).hexdigest(), self.dir)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(os.path.dirname(path), self.dir)

    def test_longer_than_manifest_aborts(self):
        data = os.urandom(200_000)
        reads = []

        class Stream(io.BytesIO):
            def read(self, n=-1):
                reads.append(n)
                return super().read(n)

        with self.assertRaises(DownloadInvalid) as ctx:
            stream_to_file(Stream(data * 50), len(data), hashlib.sha256(data).hexdigest(), self.dir)
        self.assertEqual(ctx.exception.code, "too_large")
        self.assertLess(len(reads), 10)              # stopped early, not after 10 MB
        self.assertEqual(self.leftovers(), [])

    def test_wrong_sha_deletes_file(self):
        data = os.urandom(1000)
        with self.assertRaises(DownloadInvalid) as ctx:
            stream_to_file(io.BytesIO(data), len(data), "0" * 64, self.dir)
        self.assertEqual(ctx.exception.code, "sha256_mismatch")
        self.assertEqual(self.leftovers(), [])

    def test_short_file_rejected(self):
        data = os.urandom(1000)
        with self.assertRaises(DownloadInvalid):
            stream_to_file(io.BytesIO(data[:500]), len(data), hashlib.sha256(data).hexdigest(), self.dir)
        self.assertEqual(self.leftovers(), [])

    def test_content_length_over_size_aborts_before_reading(self):
        resp = FakeResponse(b"x" * 10, {"Content-Length": "999999"})
        c = Client("test", opener=FakeOpener([resp]))
        with self.assertRaises(DownloadInvalid):
            c.download("https://example.invalid/f", 10, "0" * 64, self.dir)
        self.assertEqual(self.leftovers(), [])

    def test_plain_http_refused(self):
        c = Client("test", opener=FakeOpener([]))
        with self.assertRaises(client_mod.UpdateError):
            c.download("http://example.invalid/f", 10, "0" * 64, self.dir)


# ============================================================================ #
# 5. 503 with/without Retry-After, 429, network errors: right waits, no loops
# ============================================================================ #
class FakeResponse(io.BytesIO):
    def __init__(self, body: bytes, headers: dict | None = None, status: int = 200):
        super().__init__(body)
        self.headers = Message()
        for k, v in (headers or {}).items():
            self.headers[k] = v
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def http_error(status: int, body: bytes = b"", headers: dict | None = None):
    msg = Message()
    for k, v in (headers or {}).items():
        msg[k] = v
    return urllib.error.HTTPError("https://example.invalid", status, "err", msg, io.BytesIO(body))


class FakeOpener:
    """Returns/raises the queued items in order and records the requests."""

    def __init__(self, items):
        self.items = list(items)
        self.requests = []

    def open(self, req, timeout=None):
        self.requests.append(req)
        if not self.items:
            raise AssertionError("unexpected request")
        item = self.items.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class ClientErrorTests(unittest.TestCase):
    def check(self, item):
        c = Client("test", opener=FakeOpener([item]))
        return c.updates("1.0.0")

    def test_503_with_retry_after(self):
        body = b'{"ok":false,"code":"unavailable","message":"x","data":{"maintenance":true}}'
        with self.assertRaises(RetryLater) as ctx:
            self.check(http_error(503, body, {"Retry-After": "120"}))
        self.assertEqual(ctx.exception.seconds, 120)
        self.assertTrue(ctx.exception.maintenance)
        self.assertEqual(ctx.exception.code, "unavailable")

    def test_503_without_retry_after_waits_10_minutes(self):
        with self.assertRaises(RetryLater) as ctx:
            self.check(http_error(503))
        self.assertEqual(ctx.exception.seconds, 600)

    def test_429(self):
        with self.assertRaises(RetryLater) as ctx:
            self.check(http_error(429, b'{"ok":false,"code":"rate_limited","message":"x"}',
                                  {"Retry-After": "30"}))
        self.assertEqual((ctx.exception.code, ctx.exception.seconds), ("rate_limited", 30))

    def test_5xx_and_network_are_transient(self):
        with self.assertRaises(Transient):
            self.check(http_error(500, b'{"ok":false,"code":"internal_error","message":"x"}'))
        with self.assertRaises(Transient):
            self.check(urllib.error.URLError("down"))
        with self.assertRaises(Transient):
            self.check(TimeoutError())

    def test_4xx_not_retried_and_link_errors_distinct(self):
        with self.assertRaises(Rejected) as ctx:
            self.check(http_error(404, b'{"ok":false,"code":"not_found","message":"x"}'))
        self.assertEqual(ctx.exception.code, "not_found")
        with self.assertRaises(LinkExpired):
            self.check(http_error(403, b'{"ok":false,"code":"link_invalid","message":"x"}'))
        with self.assertRaises(LinkExpired):
            self.check(http_error(404, b'{"ok":false,"code":"file_gone","message":"x"}'))

    def test_etag_and_304(self):
        opener = FakeOpener([http_error(304)])
        body, etag = Client("test", opener=opener).updates("1.0.0", etag='W/"abc"')
        self.assertIsNone(body)
        self.assertEqual(opener.requests[0].get_header("If-none-match"), 'W/"abc"')
        self.assertIn("version=1.0.0", opener.requests[0].full_url)


# ============================================================================ #
# Updater end to end (fake server)
# ============================================================================ #
class FakeClient:
    """Stands in for Client: answers `updates`/`keys` from queues."""

    def __init__(self, updates=None, keys=None, download=None):
        self.update_answers = list(updates or [])
        self.key_answers = list(keys or [])
        self.download_fn = download
        self.update_calls = 0
        self.key_calls = 0

    def updates(self, version, etag=None):
        self.update_calls += 1
        item = self.update_answers.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item, None

    def keys(self):
        self.key_calls += 1
        item = self.key_answers.pop(0) if self.key_answers else {"code": "keyset", "data": {}}
        if isinstance(item, BaseException):
            raise item
        return item

    def download(self, url, size, sha256, directory, progress=None, cancelled=None):
        return self.download_fn(url, size, sha256, directory)


class UpdaterTestBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.key = TestKey()
        self.events = []
        patches = [
            mock.patch.object(config, "PRODUCT", "1111222233334444"),
            mock.patch.object(service.config, "STARTUP_TIMEOUT", 2),
            mock.patch.object(service, "_setup_file_log", lambda folder: None),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def trust(self):
        store = TrustStore(os.path.join(self.dir, "update_keys.json"), "1111222233334444",
                           pinned=[self.key.entry()])
        store.fetched_at = time.time()          # no daily keyset refresh in tests
        return store

    def updater(self, fake, can_install=(False, "source_run"), auto=False, **kw):
        return service.Updater(
            emit=lambda ev, data: self.events.append((ev, data)),
            quit_app=lambda: self.events.append(("quit", {})),
            folder=self.dir, client=fake, trust=self.trust(), auto_install=auto,
            can_install=can_install, **kw,
        )

    def release(self, version=None, product="1111222233334444", released="2026-11-30T18:00:00+00:00",
                content=b"new-exe", signer=None, name=None):
        version = version or bump(APP_VERSION)
        name = name or f"Loki-{version}-windows-x86_64.exe"
        signed = make_signed(product, version, released,
                             [(hashlib.sha256(content).hexdigest(), len(content), "-", name)])
        signer = signer or self.key
        return {
            "ok": True, "code": "update_available", "message": "m",
            "data": {
                "product": {"id": product, "name": "Loki", "page": None},
                "release": {
                    "version": version, "notes": "notes", "signed": signed,
                    "signature": {"kid": signer.kid, "value": signer.sign(signed.encode())},
                    "files": [{"name": name, "url": "https://maznet.invalid/dl/x"}],
                },
            },
        }

    def last(self, event="app-update"):
        return [d for ev, d in self.events if ev == event][-1]

    def state(self):
        return service._load_state(self.dir)


class UpdaterCheckTests(UpdaterTestBase):
    def test_up_to_date(self):
        u = self.updater(FakeClient([{"ok": True, "code": "up_to_date", "message": "", "data": {}}]))
        u._check(manual=True)
        self.assertEqual(self.last()["phase"], "up_to_date")

    def test_valid_release_offered(self):
        u = self.updater(FakeClient([self.release()]))
        u._check(manual=True)
        st = self.last()
        self.assertEqual((st["phase"], st["latest"]), ("available", bump(APP_VERSION)))

    def test_other_product_rejected(self):
        u = self.updater(FakeClient([self.release(product="9999999999999999")]))
        u._check(manual=True)
        self.assertEqual((self.last()["phase"], self.last()["detail"]), ("error", "wrong_product"))

    def test_equal_or_lower_version_rejected(self):
        for v in (APP_VERSION, lower(APP_VERSION)):
            u = self.updater(FakeClient([self.release(version=v)]))
            u._check(manual=True)
            self.assertEqual(self.last()["detail"], "not_newer")

    def test_earlier_released_rejected(self):
        st = self.state()
        st["released"] = "2027-01-01T00:00:00+00:00"
        service._save_state(self.dir, st)
        u = self.updater(FakeClient([self.release()]))
        u._check(manual=True)
        self.assertEqual(self.last()["detail"], "older_release")

    def test_unknown_signer_rejected_after_one_keyset_refresh(self):
        fake = FakeClient([self.release(signer=TestKey())])
        u = self.updater(fake)
        u._check(manual=True)
        self.assertEqual(self.last()["detail"], "bad_signature")
        self.assertEqual(fake.key_calls, 1)
        # A second unknown kid within the hour does not hit /keys again.
        fake.update_answers.append(self.release(signer=TestKey()))
        u._check(manual=True)
        self.assertEqual(fake.key_calls, 1)

    def test_signer_learned_through_endorsement(self):
        new = TestKey()
        nb = "2026-11-01T00:00:00+00:00"
        keyset = {"code": "keyset", "data": {"keys": [dict(new.entry(), not_before=nb, endorsements=[
            {"kid": self.key.kid, "signature": self.key.sign(
                endorsement_text("1111222233334444", "release", new.public, nb))}])]}}
        u = self.updater(FakeClient([self.release(signer=new)], keys=[keyset]))
        u._check(manual=True)
        self.assertEqual(self.last()["phase"], "available")

    def test_token_key_cannot_sign_release(self):
        token = TestKey("token")
        u = self.updater(FakeClient([self.release(signer=token)]))
        u.trust.keys[token.kid] = {"use": "token", "public": token.public}
        u._check(manual=True)
        self.assertEqual(self.last()["detail"], "bad_signature")


class UpdaterScheduleTests(UpdaterTestBase):
    def test_503_waits_retry_after_without_loop(self):
        fake = FakeClient([RetryLater("unavailable", 503, 900)])
        u = self.updater(fake)
        u._check(manual=False)
        sched = self.state()["schedule"]
        self.assertAlmostEqual(sched["retry_at"] - time.time(), 900, delta=5)
        u._check(manual=False)                      # not due: no second request
        u._check(manual=True)                       # manual respects Retry-After too
        self.assertEqual(fake.update_calls, 1)
        self.assertEqual(self.last()["code"], "retry_later")

    def test_429_default_wait(self):
        fake = FakeClient([RetryLater("rate_limited", 429, 600)])
        u = self.updater(fake)
        u._check(manual=False)
        self.assertAlmostEqual(self.state()["schedule"]["retry_at"] - time.time(), 600, delta=5)

    def test_network_backoff_doubles_with_jitter_and_caps(self):
        u = self.updater(FakeClient())
        st = self.state()
        delays = [u._schedule_backoff(st, 0) for _ in range(12)]
        self.assertTrue(48 <= delays[0] <= 72)                     # 60 s ±20 %
        self.assertTrue(96 <= delays[1] <= 144)                    # doubled
        self.assertEqual(st["schedule"]["backoff"], config.BACKOFF_MAX)
        self.assertTrue(delays[-1] <= config.BACKOFF_MAX * 1.2)

    def test_network_error_not_retried_before_backoff(self):
        fake = FakeClient([Transient("network")])
        u = self.updater(fake)
        u._check(manual=False)
        u._check(manual=False)
        self.assertEqual(fake.update_calls, 1)
        self.assertEqual(self.last()["code"], "network")

    def test_404_waits_a_day(self):
        fake = FakeClient([Rejected("not_found", 404)])
        u = self.updater(fake)
        u._check(manual=False)
        u._check(manual=False)
        self.assertEqual(fake.update_calls, 1)
        self.assertGreater(self.state()["schedule"]["next_check"], time.time() + 23 * 3600)

    def test_daily_schedule(self):
        ok = {"ok": True, "code": "up_to_date", "message": "", "data": {}}
        fake = FakeClient([ok, ok])
        u = self.updater(fake)
        u._check(manual=False)
        u._check(manual=False)
        self.assertEqual(fake.update_calls, 1)
        nxt = self.state()["schedule"]["next_check"] - time.time()
        self.assertTrue(24 * 3600 - 5 <= nxt <= 25 * 3600)
        u._check(manual=True)                       # on demand ignores the daily timer
        self.assertEqual(fake.update_calls, 2)


# ============================================================================ #
# 6. Failed start of the new version: back to the previous one
# ============================================================================ #
class FakeProc:
    def __init__(self, code=None):
        self.pid = 4242
        self.returncode = code

    def poll(self):
        return self.returncode


class InstallTestBase(UpdaterTestBase):
    """A fake Loki.exe in the temp folder, run as the frozen app."""

    def setUp(self):
        super().setUp()
        self.exe = os.path.join(self.dir, "Loki.exe")
        with open(self.exe, "wb") as f:
            f.write(b"old-exe")
        for p in (mock.patch.object(installer, "target", lambda: self.exe),
                  mock.patch.object(service.paths, "is_frozen", lambda: True),
                  mock.patch.object(service.installer.paths, "is_frozen", lambda: True),
                  mock.patch.object(installer, "kill_tree", lambda pid: None),
                  mock.patch.object(service.time, "sleep", lambda s: None)):
            p.start()
            self.addCleanup(p.stop)

    def read(self, path):
        with open(path, "rb") as f:
            return f.read()


class InstallTests(InstallTestBase):
    def stage(self, content=b"new-exe"):
        """Run a check + download + (mocked) self-test to get a staged update."""
        def download(url, size, sha, directory):
            return stream_to_file(io.BytesIO(content), size, sha, directory)

        fake = FakeClient([self.release(content=content)], download=download)
        u = self.updater(fake, can_install=(True, ""), auto=True)
        with mock.patch.object(installer, "self_test", lambda path, version: None):
            u._check(manual=False)
        self.assertEqual(self.last()["phase"], "ready")
        return u

    def test_swap_and_restore(self):
        new = os.path.join(self.dir, "Loki.new.exe")
        old = os.path.join(self.dir, "Loki.old.exe")
        with open(new, "wb") as f:
            f.write(b"new-exe")
        installer.swap(new, self.exe, old)
        self.assertEqual(self.read(self.exe), b"new-exe")
        self.assertEqual(self.read(old), b"old-exe")
        installer.restore(self.exe, old)
        self.assertEqual(self.read(self.exe), b"old-exe")
        self.assertFalse(os.path.exists(old))

    def test_staged_update_is_verified_and_ready(self):
        self.stage()
        staged = self.state()["staged"]
        self.assertEqual(self.read(staged["path"]), b"new-exe")
        self.assertEqual(os.path.basename(staged["path"]), "Loki.new.exe")

    def test_failed_self_test_keeps_old_and_rejects(self):
        def download(url, size, sha, directory):
            return stream_to_file(io.BytesIO(b"new-exe"), size, sha, directory)

        def broken(path, version):
            raise installer.InstallError("self_test_failed", "exit 1")

        u = self.updater(FakeClient([self.release()], download=download), (True, ""), auto=True)
        with mock.patch.object(installer, "self_test", broken):
            u._check(manual=False)
        self.assertEqual(self.last()["code"], "self_test_failed")
        self.assertEqual(self.read(self.exe), b"old-exe")
        self.assertIn(bump(APP_VERSION), self.state()["rejected"])
        self.assertEqual([n for n in os.listdir(self.dir) if n.endswith(".exe")], ["Loki.exe"])

    def test_new_version_crashing_on_start_is_rolled_back(self):
        u = self.stage()
        with mock.patch.object(installer, "launch", lambda exe: FakeProc(code=1)):
            u._handover()
        self.assertEqual(self.read(self.exe), b"old-exe")
        st = self.state()
        self.assertIsNone(st.get("pending"))
        self.assertIn(bump(APP_VERSION), st["rejected"])
        self.assertEqual((self.last()["phase"], self.last()["code"]), ("error", "start_failed"))
        self.assertNotIn(("quit", {}), self.events)

        # The rejected version is not installed again automatically.
        u2 = self.updater(FakeClient([self.release()]), (True, ""), auto=True)
        u2._check(manual=True)
        self.assertEqual(self.last()["phase"], "rejected")

    def test_new_version_hanging_is_killed_and_rolled_back(self):
        u = self.stage()
        killed = []
        with mock.patch.object(installer, "launch", lambda exe: FakeProc(code=None)), \
                mock.patch.object(installer, "kill_tree", killed.append), \
                mock.patch.object(service.config, "STARTUP_TIMEOUT", 0.05):
            u._handover()
        self.assertEqual(killed, [4242])
        self.assertEqual(self.read(self.exe), b"old-exe")

    def test_new_version_confirming_ends_old_process(self):
        u = self.stage()
        version = bump(APP_VERSION)

        def launch(exe):
            def confirm():
                st = service._load_state(self.dir)
                st["installed"], st["pending"] = version, None
                service._save_state(self.dir, st)
            threading.Timer(0.05, confirm).start()
            return FakeProc(code=None)

        with mock.patch.object(installer, "launch", launch), \
                mock.patch.object(service.time, "sleep", time.sleep):
            u._handover()
        self.assertIn(("quit", {}), self.events)
        self.assertEqual(self.read(self.exe), b"new-exe")

    def test_install_on_exit_then_boot_rolls_back_after_failed_starts(self):
        u = self.stage()
        u.on_exit()
        self.assertEqual(self.read(self.exe), b"new-exe")
        version = bump(APP_VERSION)
        launched = []
        with mock.patch.object(service, "APP_VERSION", version), \
                mock.patch.object(service.os, "name", "nt"), \
                mock.patch.object(installer, "launch", launched.append):
            for _ in range(config.MAX_BOOT_ATTEMPTS):
                self.assertFalse(service.boot(self.dir))     # crashes before confirming
            self.assertTrue(service.boot(self.dir))          # next start rolls back
        self.assertEqual(self.read(self.exe), b"old-exe")
        self.assertEqual(launched, [self.exe])
        self.assertIn(version, self.state()["rejected"])

    def test_confirm_records_audit_state(self):
        u = self.stage()
        u.on_exit()
        version = bump(APP_VERSION)
        with mock.patch.object(service, "APP_VERSION", version):
            self.assertEqual(u.confirm_startup(), version)
        st = self.state()
        self.assertEqual(st["installed"], version)
        self.assertEqual(st["kid"], self.key.kid)
        self.assertTrue(st["signed"].startswith("maznet-release:v2\n"))
        self.assertEqual(st["released"], "2026-11-30T18:00:00+00:00")
        self.assertIsNone(st["pending"])

    def test_tampered_staged_file_is_discarded(self):
        u = self.stage()
        with open(self.state()["staged"]["path"], "r+b") as f:   # hidden: no "wb" on Windows
            f.write(b"evil-exe")
        u.on_exit()
        self.assertEqual(self.read(self.exe), b"old-exe")
        self.assertIsNone(self.state()["staged"])


# ============================================================================ #
# Read-only program folder: save to Downloads, install after a restart as admin
# ============================================================================ #
class ImmediateThread:
    def __init__(self, target, args=(), daemon=None, **kw):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


class ReadOnlyFolderTests(InstallTestBase):
    def setUp(self):
        super().setUp()
        self.downloads = os.path.join(self.dir, "Downloads")
        os.makedirs(self.downloads)
        self.downloaded = 0
        self.name = f"Loki-{bump(APP_VERSION)}-windows-x86_64.exe"
        p = mock.patch.object(installer, "self_test", lambda path, version: None)
        p.start()
        self.addCleanup(p.stop)

    def download(self, url, size, sha, directory):
        self.downloaded += 1
        return stream_to_file(io.BytesIO(b"new-exe"), size, sha, directory)

    def readonly(self, **kw):
        fake = FakeClient([self.release(), self.release()], download=self.download)
        kw.setdefault("can_elevate", True)
        return self.updater(fake, (False, "folder_read_only"), auto=True,
                            downloads=self.downloads, **kw)

    def admin_session(self):
        """Restarted as administrator (--update-now): the folder is writable now."""
        fake = FakeClient([self.release()], download=self.download)
        return self.updater(fake, (True, ""), auto=False, check_on_start=True)

    def save(self):
        u = self.readonly()
        u._check(manual=False)
        st = self.last()
        self.assertEqual((st["phase"], st["fallback"], st["can_elevate"]), ("available", True, True))
        self.assertEqual(self.downloaded, 0)              # never saved without asking
        u._save_copy(u._offer)
        return u

    def test_saved_to_downloads_not_next_to_exe(self):
        self.save()
        st = self.last()
        self.assertEqual(st["phase"], "saved")
        self.assertEqual(st["path"], os.path.join(self.downloads, self.name))
        self.assertEqual(self.read(st["path"]), b"new-exe")
        self.assertEqual(os.listdir(self.downloads), [self.name])     # no temp files left
        self.assertEqual(self.read(self.exe), b"old-exe")
        self.assertIsNone(self.state().get("staged"))
        self.assertEqual(self.state()["saved"]["version"], bump(APP_VERSION))

    def test_identical_file_in_downloads_is_reused(self):
        with open(os.path.join(self.downloads, self.name), "wb") as f:
            f.write(b"new-exe")
        self.save()
        self.assertEqual(self.downloaded, 0)
        self.assertEqual(self.last()["path"], os.path.join(self.downloads, self.name))

    def test_other_file_with_same_name_is_kept(self):
        with open(os.path.join(self.downloads, self.name), "wb") as f:
            f.write(b"something else")
        self.save()
        stem = self.name[:-len(".exe")]
        self.assertEqual(self.last()["path"], os.path.join(self.downloads, f"{stem} (1).exe"))
        self.assertEqual(self.read(os.path.join(self.downloads, self.name)), b"something else")

    def test_saved_copy_shown_after_restart_and_on_next_check(self):
        self.save()
        u = self.readonly()
        u._scheduler = object()                            # no background schedule in tests
        self.assertEqual(u.start()["phase"], "saved")
        u._check(manual=True)
        self.assertEqual(self.last()["phase"], "saved")
        self.assertEqual(self.downloaded, 1)

    def test_admin_session_installs_from_the_saved_copy(self):
        self.save()
        u = self.admin_session()
        u._check(manual=True)
        self.assertEqual(self.last()["phase"], "ready")
        self.assertTrue(self.last()["forced"])
        self.assertEqual(self.downloaded, 1)               # copied, not downloaded again
        self.assertEqual(self.read(self.state()["staged"]["path"]), b"new-exe")

    def test_tampered_saved_copy_is_downloaded_again(self):
        self.save()
        with open(self.state()["saved"]["path"], "r+b") as f:
            f.write(b"evil-ex")                            # same size, other bytes
        u = self.admin_session()
        u._check(manual=True)
        self.assertEqual(self.last()["phase"], "ready")
        self.assertEqual(self.downloaded, 2)
        self.assertEqual(self.read(self.state()["staged"]["path"]), b"new-exe")

    def test_declined_uac_prompt_keeps_running(self):
        u = self.save()
        with mock.patch.object(installer, "launch_elevated", lambda exe, args: "elevation_cancelled"):
            u._elevate()
        st = self.last()
        self.assertEqual((st["phase"], st["notice"]), ("saved", "elevation_cancelled"))
        self.assertNotIn(("quit", {}), self.events)

    def test_restart_as_admin_asks_for_update_now_and_quits(self):
        u = self.save()
        calls = []
        with mock.patch.object(installer, "launch_elevated",
                               lambda exe, args: calls.append((exe, args))):
            u._elevate()
        self.assertEqual(calls, [(self.exe, ["--update-now"])])
        self.assertIn(("quit", {}), self.events)

    def test_no_admin_offer_when_already_elevated(self):
        u = self.readonly(can_elevate=False)
        self.assertFalse(u.restart_elevated())
        u._check(manual=True)
        self.assertFalse(self.last()["can_elevate"])

    def test_confirmed_update_removes_the_saved_copy(self):
        self.save()
        saved = self.state()["saved"]["path"]
        u = self.admin_session()
        u._check(manual=True)
        u.on_exit()
        version = bump(APP_VERSION)
        with mock.patch.object(service, "APP_VERSION", version), \
                mock.patch.object(service.threading, "Thread", ImmediateThread):
            self.assertEqual(u.confirm_startup(), version)
        self.assertFalse(os.path.exists(saved))
        self.assertIsNone(self.state()["saved"])


# ============================================================================ #
# 7. Key rotation: the vector endorsement extends the store, unknown signer not
# ============================================================================ #
class RotationTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "keys.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def store(self, pinned):
        return TrustStore(self.path, VEC_PRODUCT, pinned=pinned)

    def offered(self, public, not_before, endorsements):
        return {"kid": crypto.key_id(public), "use": "release", "public": public, "status": "next",
                "not_before": not_before, "not_after": None, "endorsements": endorsements}

    def test_vector_endorsement_extends_store(self):
        store = self.store([VEC_KEY])
        keyset = {"keys": [self.offered(VEC_NEW_PUBLIC, VEC_NEW_NOT_BEFORE,
                                        [{"kid": VEC_KID, "signature": VEC_ENDORSEMENT}])]}
        self.assertEqual(store.apply_keyset(keyset), (1, 0))
        self.assertEqual(store.key(crypto.key_id(VEC_NEW_PUBLIC), "release"), VEC_NEW_PUBLIC)

    def test_endorsement_by_unknown_key_ignored(self):
        store = self.store([TestKey().entry()])
        keyset = {"keys": [self.offered(VEC_NEW_PUBLIC, VEC_NEW_NOT_BEFORE,
                                        [{"kid": VEC_KID, "signature": VEC_ENDORSEMENT}])]}
        self.assertEqual(store.apply_keyset(keyset), (0, 0))
        self.assertIsNone(store.key(crypto.key_id(VEC_NEW_PUBLIC), "release"))

    def test_endorsement_with_changed_not_before_ignored(self):
        store = self.store([VEC_KEY])
        keyset = {"keys": [self.offered(VEC_NEW_PUBLIC, "2026-01-01T00:00:00+00:00",
                                        [{"kid": VEC_KID, "signature": VEC_ENDORSEMENT}])]}
        self.assertEqual(store.apply_keyset(keyset), (0, 0))

    def test_chain_k1_k2_k3(self):
        k1, k2, k3 = TestKey(), TestKey(), TestKey()
        nb = "2027-01-01T00:00:00+00:00"

        def endorsed(new, by):
            return self.offered(new.public, nb, [{"kid": by.kid, "signature": by.sign(
                endorsement_text(VEC_PRODUCT, "release", new.public, nb))}])

        store = self.store([k1.entry()])
        self.assertEqual(store.apply_keyset({"keys": [endorsed(k3, k2), endorsed(k2, k1)]}), (2, 0))
        self.assertIsNotNone(store.key(k3.kid, "release"))

    def test_revocation_by_other_trusted_key(self):
        k1, k2 = TestKey(), TestKey()
        store = self.store([k1.entry(), k2.entry()])
        when = "2026-12-01T00:00:00+00:00"
        rev = {"kid": k2.kid, "use": "release", "revoked_at": when, "signed_by": k1.kid,
               "signature": k1.sign(revocation_text(VEC_PRODUCT, "release", k2.kid, when))}
        self.assertEqual(store.apply_keyset({"revocations": [rev]}), (0, 1))
        self.assertIsNone(store.key(k2.kid, "release"))
        store.save()
        # A pinned key that was revoked stays revoked after a restart.
        self.assertIsNone(TrustStore(self.path, VEC_PRODUCT, pinned=[k1.entry(), k2.entry()])
                          .key(k2.kid, "release"))

    def test_self_signed_or_forged_revocation_ignored(self):
        k1, k2 = TestKey(), TestKey()
        store = self.store([k1.entry(), k2.entry()])
        when = "2026-12-01T00:00:00+00:00"
        text = revocation_text(VEC_PRODUCT, "release", k2.kid, when)
        self_signed = {"kid": k2.kid, "use": "release", "revoked_at": when, "signed_by": k2.kid,
                       "signature": k2.sign(text)}
        forged = {"kid": k2.kid, "use": "release", "revoked_at": when, "signed_by": k1.kid,
                  "signature": TestKey().sign(text)}
        self.assertEqual(store.apply_keyset({"revocations": [self_signed, forged]}), (0, 0))
        self.assertIsNotNone(store.key(k2.kid, "release"))

    def test_key_missing_from_keyset_is_kept(self):
        store = self.store([VEC_KEY])
        store.apply_keyset({"keys": [], "revocations": []})
        self.assertIsNotNone(store.key(VEC_KID, "release"))


# ============================================================================ #
# --self-test of the bundle (run from source here)
# ============================================================================ #
class SelfTestTests(unittest.TestCase):
    def test_self_test_reports_version(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            self.assertEqual(service.self_test(path), 0)
            import json
            with open(path, encoding="utf-8") as f:
                report = json.load(f)
            self.assertEqual(report, {"ok": True, "version": APP_VERSION})
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
