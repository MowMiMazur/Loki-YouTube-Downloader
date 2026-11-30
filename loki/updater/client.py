"""HTTPS client for the update API: envelope {ok, code, message, data}.

TLS is always verified (system trust store) and redirects to anything but
https are refused. Responses are read by `code`, never by `message`.
"""

import email.utils
import hashlib
import http.client
import json
import os
import ssl
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

from . import config

_JSON_LIMIT = 2 * 1024 * 1024
_CHUNK = 64 * 1024
TEMP_PREFIX = ".loki-update-"


class UpdateError(Exception):
    """Base. `code` is the API code (or a local one), `status` the HTTP status."""

    def __init__(self, code: str, status: int = 0, detail: str = ""):
        super().__init__(f"{code} (HTTP {status})" + (f": {detail}" if detail else ""))
        self.code = code
        self.status = status


class RetryLater(UpdateError):
    """429 / 503: wait at least `seconds` (Retry-After)."""

    def __init__(self, code: str, status: int, seconds: int, maintenance: bool = False):
        super().__init__(code, status, f"retry after {seconds}s")
        self.seconds = seconds
        self.maintenance = maintenance


class Transient(UpdateError):
    """Network error or 5xx: exponential backoff."""


class Rejected(UpdateError):
    """4xx that must not be retried automatically (400, 403, 404, 409, ...)."""


class LinkExpired(UpdateError):
    """403 link_invalid / 404 file_gone: ask `updates` again for a fresh URL."""


class DownloadInvalid(UpdateError):
    """Size or SHA-256 differ from the signed manifest. The file is deleted."""


class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme.lower() != "https":
            raise urllib.error.HTTPError(newurl, code, "redirect to non-https refused", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _require_https(url: str) -> None:
    if urllib.parse.urlsplit(url).scheme.lower() != "https":
        raise UpdateError("insecure_url")


def retry_after_seconds(value: str | None, default: int = config.RETRY_AFTER_DEFAULT) -> int:
    """Retry-After as delta-seconds or an HTTP date; missing/garbage -> default."""
    if not value:
        return default
    value = value.strip()
    if value.isdigit():
        return max(1, int(value))
    try:
        when = email.utils.parsedate_to_datetime(value)
        return max(1, int(when.timestamp() - time.time()))
    except (TypeError, ValueError, OverflowError):
        return default


class Client:
    def __init__(self, user_agent: str, api: str = config.API, product: str = config.PRODUCT,
                 opener: urllib.request.OpenerDirector | None = None, timeout: int = 20):
        _require_https(api)
        self.api = api.rstrip("/")
        self.product = product
        self.user_agent = user_agent
        self.timeout = timeout
        self.opener = opener or urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ssl.create_default_context()),
            _HttpsOnlyRedirect(),
        )

    # ------------------------------------------------------------------ #
    def _open(self, url: str, headers: dict | None = None, timeout: int | None = None):
        _require_https(url)
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent, **(headers or {})})
        try:
            return self.opener.open(req, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                raise
            raise self._http_error(exc) from None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise Transient("network", 0, type(exc).__name__) from None

    @staticmethod
    def _http_error(exc: urllib.error.HTTPError) -> UpdateError:
        body: dict = {}
        try:
            body = json.loads(exc.read(_JSON_LIMIT).decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001 — body is optional
            pass
        if not isinstance(body, dict):
            body = {}
        code = body.get("code") if isinstance(body.get("code"), str) else f"http_{exc.code}"
        status = exc.code
        if status in (429, 503):
            data = body.get("data") if isinstance(body.get("data"), dict) else {}
            return RetryLater(code, status, retry_after_seconds(exc.headers.get("Retry-After")),
                              maintenance=bool(data.get("maintenance")))
        if status >= 500:
            return Transient(code, status)
        if code in ("link_invalid", "file_gone"):
            return LinkExpired(code, status)
        return Rejected(code, status)

    def _json(self, url: str, etag: str | None = None) -> tuple[dict | None, str | None]:
        """(envelope, etag); envelope is None on 304 Not Modified."""
        headers = {"Accept": "application/json"}
        if etag:
            headers["If-None-Match"] = etag
        try:
            with self._open(url, headers) as resp:
                raw = resp.read(_JSON_LIMIT + 1)
                new_etag = resp.headers.get("ETag")
        except urllib.error.HTTPError:          # only 304 gets here
            return None, etag
        except (OSError, http.client.HTTPException) as exc:
            raise Transient("network", 0, type(exc).__name__) from None
        if len(raw) > _JSON_LIMIT:
            raise Transient("response_too_large", 200)
        try:
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            raise Transient("bad_json", 200) from None
        if not isinstance(body, dict) or not isinstance(body.get("code"), str):
            raise Transient("bad_envelope", 200)
        return body, new_etag

    # ------------------------------------------------------------------ #
    def updates(self, version: str | None, etag: str | None = None) -> tuple[dict | None, str | None]:
        url = f"{self.api}/products/{self.product}/updates"
        if version:
            url += "?" + urllib.parse.urlencode({"version": version})
        return self._json(url, etag)

    def keys(self) -> dict:
        body, _ = self._json(f"{self.api}/products/{self.product}/keys")
        return body or {}

    def download(self, url: str, size: int, sha256: str, directory: str,
                 progress: Callable[[int, int], None] | None = None,
                 cancelled: Callable[[], bool] | None = None) -> str:
        """Stream into a temp file in `directory`; returns its path once the
        size and SHA-256 match the signed manifest. Deletes the file otherwise."""
        resp = self._open(url, timeout=60)
        with resp:
            declared = resp.headers.get("Content-Length")
            if declared and declared.isdigit() and int(declared) > size:
                raise DownloadInvalid("too_large", resp.status, "Content-Length")
            try:
                return stream_to_file(resp, size, sha256, directory, progress, cancelled)
            except (OSError, http.client.HTTPException) as exc:
                raise Transient("network", 0, type(exc).__name__) from None


def stream_to_file(resp, size: int, sha256: str, directory: str,
                   progress: Callable[[int, int], None] | None = None,
                   cancelled: Callable[[], bool] | None = None) -> str:
    fd, path = tempfile.mkstemp(prefix=TEMP_PREFIX, suffix=".exe", dir=directory)
    digest, written = hashlib.sha256(), 0
    try:
        with os.fdopen(fd, "wb") as out:
            while True:
                if cancelled and cancelled():
                    raise UpdateError("cancelled")
                chunk = resp.read(_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if written > size:
                    raise DownloadInvalid("too_large", 200, f"> {size} bytes")
                digest.update(chunk)
                out.write(chunk)
                if progress:
                    progress(written, size)
        if written != size:
            raise DownloadInvalid("size_mismatch", 200, f"{written} != {size}")
        if digest.hexdigest() != sha256:
            raise DownloadInvalid("sha256_mismatch", 200)
        return path
    except BaseException:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
