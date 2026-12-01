"""Update orchestration: schedule, check, verify, download, stage, install.

Flow (release builds):
  check once a day -> verify the signed manifest -> download the exe next to the
  running one -> size + SHA-256 from the manifest -> `--self-test` -> stage it as
  Loki.new.exe -> the user restarts now (watched handover with rollback) or the
  swap happens when the app closes (rollback on the next starts if needed).
Dev builds and source runs never install on their own.

Read-only folder (e.g. Program Files): the app can't replace itself. On request
the same verified download (signature, size, SHA-256, self-test) is saved to the
user's Downloads folder instead, and the app offers to restart "as
administrator" (`--update-now`): the elevated instance takes the saved copy
(re-hashed after copying next to the exe), installs it and restarts into it.
"""

import logging
import logging.handlers
import os
import random
import threading
import time
from dataclasses import dataclass
from typing import Callable

from .. import APP_NAME, APP_VERSION, IS_DEV, paths
from . import config, installer, manifest
from .client import (Client, DownloadInvalid, LinkExpired, Rejected, RetryLater, Transient,
                     UpdateError, stream_to_file)
from .installer import InstallError
from .manifest import ManifestError, version_tuple
from .storage import read_json, write_json
from .trust import TrustStore

log = logging.getLogger("loki.update")


def _setup_file_log(folder: str) -> None:
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    log.propagate = False
    try:
        handler = logging.handlers.RotatingFileHandler(
            os.path.join(folder, "update.log"), maxBytes=256 * 1024, backupCount=1, encoding="utf-8")
    except OSError:
        log.addHandler(logging.NullHandler())
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)


@dataclass
class Offer:
    version: str
    released: str
    file: manifest.FileEntry
    url: str
    kid: str
    signed: str
    signature: str
    notes: str


# ---------------------------------------------------------------------- #
# State file (shared by the old and the new process during a handover)
# ---------------------------------------------------------------------- #
def _state_path(folder: str) -> str:
    return os.path.join(folder, "update_state.json")


def _load_state(folder: str) -> dict:
    state = read_json(_state_path(folder))
    state.setdefault("released", "")
    state.setdefault("rejected", [])
    state.setdefault("schedule", {})
    if not isinstance(state["rejected"], list):
        state["rejected"] = []
    if not isinstance(state["schedule"], dict):
        state["schedule"] = {}
    return state


def _save_state(folder: str, state: dict) -> None:
    if not write_json(_state_path(folder), state):
        log.warning("state file could not be written")


def _reject(state: dict, version: str) -> None:
    if version not in state["rejected"]:
        state["rejected"].append(version)


# ---------------------------------------------------------------------- #
# Before the UI: roll back a version that keeps failing to start
# ---------------------------------------------------------------------- #
def boot(folder: str | None = None) -> bool:
    """Runs first thing in main(). True = another binary was started, exit now."""
    if not paths.is_frozen() or os.name != "nt":
        return False
    folder = folder or paths.config_dir()
    _setup_file_log(folder)
    state = _load_state(folder)
    pending = state.get("pending")
    exe = installer.target()

    if isinstance(pending, dict) and installer.same_path(pending.get("target", ""), exe):
        if pending.get("version") != APP_VERSION:
            # The swap was undone (watchdog rollback or a manual copy) — forget it.
            state["pending"] = None
            _save_state(folder, state)
        else:
            pending["attempts"] = int(pending.get("attempts") or 0) + 1
            _save_state(folder, state)
            if pending["attempts"] > config.MAX_BOOT_ATTEMPTS:
                log.error("version %s did not start %d times, rolling back",
                          APP_VERSION, pending["attempts"] - 1)
                try:
                    # The backup name is derived, never read from the state file.
                    installer.restore(exe, installer.sibling("old", exe), running_from_exe=True)
                except InstallError as exc:
                    log.error("rollback failed: %s", exc)
                    return False
                _reject(state, APP_VERSION)
                state["pending"] = None
                _save_state(folder, state)
                try:
                    installer.launch(exe)
                except OSError as exc:
                    log.error("could not start the restored version: %s", exc)
                return True
            return False

    if not state.get("pending"):
        installer.cleanup(exe)
    return False


def self_test(report_path: str) -> int:
    """`Loki.exe --self-test <file>`: the bundle loads and knows its version."""
    import json

    report = {"ok": False, "version": APP_VERSION}
    try:
        import nacl.signing  # noqa: F401  — signature checks of the next update
        import webview  # noqa: F401
        import yt_dlp  # noqa: F401

        if not os.path.isfile(paths.resource("web", "index.html")):
            raise RuntimeError("web/index.html missing from the bundle")
        report["ok"] = True
    except Exception as exc:  # noqa: BLE001
        report["error"] = f"{type(exc).__name__}: {exc}"
    try:
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f)
    except OSError:
        return 2
    return 0 if report["ok"] else 1


# ---------------------------------------------------------------------- #
# The service the UI talks to
# ---------------------------------------------------------------------- #
class Updater:
    def __init__(self, emit: Callable[[str, dict], None] | None = None,
                 quit_app: Callable[[], None] | None = None,
                 folder: str | None = None, client: Client | None = None,
                 trust: TrustStore | None = None, auto_install: bool | None = None,
                 can_install: tuple[bool, str] | None = None, check_on_start: bool = False,
                 can_elevate: bool | None = None, downloads: str | None = None):
        self.folder = folder or paths.config_dir()
        _setup_file_log(self.folder)
        self._emit_cb = emit
        self._quit = quit_app
        self.client = client or Client(user_agent=f"{APP_NAME}/{APP_VERSION} (Windows)")
        self.trust = trust or TrustStore(os.path.join(self.folder, "update_keys.json"))
        self.cache_path = os.path.join(self.folder, "update_cache.json")
        self.auto_install = (not IS_DEV) if auto_install is None else auto_install
        self.can_install, self.install_reason = can_install or installer.can_self_install()
        # Read-only folder: the update can still be saved to Downloads, and a
        # restart as administrator (when not elevated already) installs it.
        self.fallback = not self.can_install and self.install_reason == "folder_read_only"
        if can_elevate is None:
            can_elevate = (self.fallback and os.name == "nt" and paths.is_frozen()
                           and not paths.is_elevated())
        self.can_elevate = can_elevate
        self._downloads = downloads
        # Started with --update-now (restart as administrator): check right away.
        self.forced = check_on_start
        self.page = config.PAGE_FALLBACK

        self._lock = threading.Lock()
        self._busy = False
        self._offer: Offer | None = None
        self._status: dict = self._status_for("idle")
        self._wake = threading.Event()
        self._scheduler: threading.Thread | None = None

    # ------------------------------------------------------------------ #
    # Events / status
    # ------------------------------------------------------------------ #
    def _log(self, msg: str, *args, level: int = logging.INFO) -> None:
        text = msg % args if args else msg
        log.log(level, text)
        if self._emit_cb:
            self._emit_cb("log", {"line": f"[{time.strftime('%H:%M:%S')}] [update] {text}"})

    def _status_for(self, phase: str, **extra) -> dict:
        return {
            "phase": phase,
            "current": APP_VERSION,
            "can_install": self.can_install,
            "reason": self.install_reason,
            "auto": self.auto_install,
            "page": self.page,
            "fallback": self.fallback,
            "can_elevate": self.can_elevate,
            "forced": self.forced,
            "folder": os.path.dirname(installer.target()),
            **extra,
        }

    def _set(self, phase: str, **extra) -> None:
        self._status = self._status_for(phase, **extra)
        if self._emit_cb:
            self._emit_cb("app-update", dict(self._status))

    def _offer_info(self, offer: Offer) -> dict:
        return {"latest": offer.version, "released_at": offer.released, "notes": offer.notes}

    def status(self) -> dict:
        return dict(self._status)

    def downloads_dir(self) -> str:
        if self._downloads is None:
            self._downloads = paths.downloads_dir()
        return self._downloads

    def _begin(self) -> bool:
        with self._lock:
            if self._busy:
                return False
            self._busy = True
            return True

    def _end(self) -> None:
        with self._lock:
            self._busy = False

    def _spawn(self, fn, *args) -> bool:
        if not self._begin():
            return False

        def run():
            try:
                fn(*args)
            except Exception as exc:  # noqa: BLE001 — never kill the app
                self._log("unexpected error: %s: %s", type(exc).__name__, exc, level=logging.ERROR)
                self._set("error", code="internal")
            finally:
                self._end()

        threading.Thread(target=run, daemon=True, name="loki-update").start()
        return True

    # ------------------------------------------------------------------ #
    # Entry points (called from the JS bridge)
    # ------------------------------------------------------------------ #
    def confirm_startup(self) -> str | None:
        """The UI is up: a freshly installed version is confirmed. Returns it."""
        if not paths.is_frozen():
            return None
        state = _load_state(self.folder)
        pending = state.get("pending")
        exe = installer.target()
        if not (isinstance(pending, dict) and pending.get("version") == APP_VERSION
                and installer.same_path(pending.get("target", ""), exe)):
            return None
        saved = state.get("saved") if isinstance(state.get("saved"), dict) else None

        state.update({
            "installed": APP_VERSION,
            "released": max(state.get("released") or "", pending.get("released") or ""),
            "kid": pending.get("kid"),
            "signed": pending.get("signed"),
            "signature": pending.get("signature"),
            "installed_at": int(time.time()),
            "pending": None,
            "staged": None,
            "saved": None,
        })
        history = [h for h in state.get("history") or [] if isinstance(h, dict)]
        history.append({"version": APP_VERSION, "released": pending.get("released"),
                         "installed_at": state["installed_at"]})
        state["history"] = history[-3:]
        state["rejected"] = [v for v in state["rejected"]
                             if isinstance(v, str) and _newer(v, APP_VERSION)]
        _save_state(self.folder, state)
        self._log("updated to %s (signed by %s)", APP_VERSION, pending.get("kid"))

        old = installer.sibling("old", exe)
        # The previous version may still be running its watchdog for a moment.
        threading.Thread(target=installer.remove, args=(old, 60), daemon=True).start()
        if saved and saved.get("version") == APP_VERSION:
            threading.Thread(target=_remove_saved_copy, args=(saved,), daemon=True).start()
        return APP_VERSION

    def start(self) -> dict:
        """After the FFmpeg check: show a staged update, start the daily schedule."""
        state = _load_state(self.folder)
        staged = self._verified_staged(state)
        if staged:
            self._set("ready", latest=staged["version"], released_at=staged["released"],
                      notes=staged.get("notes") or "")
        elif self.fallback:
            saved = self._saved(state)
            if saved:
                self._set("saved", latest=saved["version"], released_at=saved.get("released") or "",
                          notes=saved.get("notes") or "", path=saved["path"])
        if self._scheduler is None:
            self._scheduler = threading.Thread(target=self._schedule_loop, daemon=True,
                                               name="loki-update-schedule")
            self._scheduler.start()
        return self.status()

    def check_now(self) -> bool:
        """On user request (ignores the daily schedule, not Retry-After)."""
        return self._spawn(self._check, True)

    def install_now(self) -> bool:
        """Download + stage the offered version (dev builds, auto-install off) —
        or, in a read-only folder, save it to the Downloads folder."""
        if self._offer is None:
            return False
        if self.can_install:
            return self._spawn(self._download_and_stage, self._offer)
        if self.fallback:
            return self._spawn(self._save_copy, self._offer)
        return False

    def restart_elevated(self) -> bool:
        """Restart "as administrator" so the app can update itself."""
        if not self.can_elevate:
            return False
        return self._spawn(self._elevate)

    def reveal_saved(self) -> bool:
        """Show the copy saved to Downloads in Explorer."""
        saved = self._saved(_load_state(self.folder))
        return bool(saved) and installer.reveal(saved["path"])

    def restart_now(self) -> bool:
        return self._spawn(self._handover)

    def on_exit(self) -> None:
        """The window closed: swap in a staged update (rollback guarded by boot())."""
        if not self.can_install or not self._begin():
            return
        try:
            state = _load_state(self.folder)
            staged = self._verified_staged(state)
            if not staged or state.get("pending"):
                return
            exe, old = installer.target(), installer.sibling("old")
            installer.swap(staged["path"], exe, old)
            state["pending"] = self._pending_from(staged, exe, old, "deferred")
            state["staged"] = None
            _save_state(self.folder, state)
            self._log("installed %s on exit; it starts next time", staged["version"])
        except InstallError as exc:
            self._log("install on exit failed: %s", exc, level=logging.ERROR)
        finally:
            self._end()

    # ------------------------------------------------------------------ #
    # Schedule
    # ------------------------------------------------------------------ #
    def _schedule_loop(self) -> None:
        manual = self.forced         # restarted as administrator to update: don't wait a day
        while True:
            self._spawn(self._check, manual)
            manual = False
            self._wake.wait(600)
            self._wake.clear()

    @staticmethod
    def _schedule_success(state: dict, now: float) -> None:
        state["schedule"] = {
            "next_check": now + config.CHECK_INTERVAL + random.uniform(0, config.CHECK_JITTER),
            "retry_at": 0, "backoff": 0, "last_check": now,
        }

    @staticmethod
    def _schedule_backoff(state: dict, now: float) -> float:
        sched = state["schedule"]
        backoff = min(max(config.BACKOFF_MIN, float(sched.get("backoff") or 0) * 2), config.BACKOFF_MAX)
        delay = backoff * random.uniform(0.8, 1.2)
        sched.update({"backoff": backoff, "retry_at": now + delay})
        return delay

    @staticmethod
    def _schedule_retry_after(state: dict, now: float, seconds: int) -> None:
        state["schedule"]["retry_at"] = now + max(1, seconds)

    @staticmethod
    def _schedule_skip_day(state: dict, now: float) -> None:
        sched = state["schedule"]
        sched.update({"next_check": now + config.CHECK_INTERVAL, "retry_at": 0, "backoff": 0})

    @staticmethod
    def _due(state: dict, now: float, manual: bool) -> tuple[bool, float]:
        """(may ask now, seconds to wait). Manual checks skip the daily timer and the
        network backoff, never a server's Retry-After."""
        sched = state["schedule"]
        retry_at = float(sched.get("retry_at") or 0)
        if manual:
            hard = retry_at if sched.get("server_wait") else 0
            return now >= hard, max(0.0, hard - now)
        due_at = max(float(sched.get("next_check") or 0), retry_at)
        return now >= due_at, max(0.0, due_at - now)

    # ------------------------------------------------------------------ #
    # Check
    # ------------------------------------------------------------------ #
    def _check(self, manual: bool) -> None:
        now = time.time()
        state = _load_state(self.folder)
        ok, wait = self._due(state, now, manual)
        if not ok:
            if manual:
                self._set("error", code="retry_later", seconds=int(wait), manual=True)
            return
        if manual:
            self._set("checking", manual=True)

        started = time.monotonic()
        try:
            if self.trust.refresh_due():
                self._refresh_keys(unknown=False)
            offer = self._fetch_offer(state)
        except RetryLater as exc:
            self._schedule_retry_after(state, now, exc.seconds)
            state["schedule"]["server_wait"] = True
            _save_state(self.folder, state)
            self._log("server busy (%s, HTTP %s), next try in %ss", exc.code, exc.status, exc.seconds)
            self._set("error", code="maintenance" if exc.maintenance else "retry_later",
                      seconds=exc.seconds, manual=manual)
            return
        except Transient as exc:
            delay = self._schedule_backoff(state, now)
            state["schedule"]["server_wait"] = False
            _save_state(self.folder, state)
            self._log("check failed (%s, HTTP %s), next try in %ds", exc.code, exc.status, delay)
            self._set("error", code="network", manual=manual)
            return
        except Rejected as exc:
            self._schedule_skip_day(state, now)
            _save_state(self.folder, state)
            self._log("server refused the check (%s, HTTP %s)", exc.code, exc.status,
                      level=logging.ERROR)
            self._set("error", code=exc.code if exc.code == "not_found" else "server_refused",
                      manual=manual)
            return
        except ManifestError as exc:
            self._schedule_success(state, now)
            _save_state(self.folder, state)
            self._log("release rejected: %s", exc, level=logging.ERROR)
            self._set("error", code="verify_failed", detail=exc.code, manual=manual)
            return

        self._schedule_success(state, now)
        _save_state(self.folder, state)
        took = time.monotonic() - started

        if offer is None:
            self._log("installed %s is up to date (%.2fs)", APP_VERSION, took)
            self._offer = None
            if manual:
                self._set("up_to_date", manual=True)
            return

        self._log("found %s, signature OK (kid %s), file %s (%.2fs)",
                  offer.version, offer.kid, offer.file.name, took)
        if offer.version in state["rejected"]:
            self._log("%s failed to start earlier — not installed again", offer.version)
            self._set("rejected", manual=manual, **self._offer_info(offer))
            return

        self._offer = offer
        staged = self._verified_staged(state)
        if staged and staged["version"] == offer.version:
            self._set("ready", **self._offer_info(offer))
        elif self.can_install and (self.auto_install or self.forced):
            self._download_and_stage(offer)
        else:
            saved = self._saved(state, offer.version) if self.fallback else None
            if saved:
                self._set("saved", manual=manual, path=saved["path"], **self._offer_info(offer))
            else:
                self._set("available", manual=manual, **self._offer_info(offer))

    def _refresh_keys(self, unknown: bool) -> None:
        now = time.time()
        if unknown:
            if not self.trust.unknown_refresh_allowed(now):
                return
            self.trust.unknown_fetch_at = now
        try:
            body = self.client.keys()
        except UpdateError as exc:
            self._log("keyset refresh failed: %s", exc, level=logging.WARNING)
            self.trust.save()
            return
        if body.get("code") == "keyset":
            added, revoked = self.trust.apply_keyset(body.get("data") or {})
            if added or revoked:
                self._log("trust store: %d key(s) added, %d revoked", added, revoked)
        self.trust.fetched_at = now
        self.trust.save()

    def _fetch_offer(self, state: dict, use_cache: bool = True) -> Offer | None:
        cache = read_json(self.cache_path) if use_cache else {}
        cached = cache.get("body") if cache.get("query") == APP_VERSION else None
        etag = cache.get("etag") if isinstance(cached, dict) else None

        body, new_etag = self.client.updates(APP_VERSION, etag)
        if body is None:                                    # 304 Not Modified
            if not isinstance(cached, dict):
                body, new_etag = self.client.updates(APP_VERSION)
            else:
                body = cached
        if body is not None and body is not cached:
            write_json(self.cache_path, {"query": APP_VERSION, "etag": new_etag, "body": body})

        code = body.get("code")
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        product = data.get("product") if isinstance(data.get("product"), dict) else {}
        page = product.get("page")
        if isinstance(page, str) and page.startswith("https://"):
            self.page = page
        self._log("updates: %s (installed %s)", code, APP_VERSION)
        if code != "update_available":
            return None                    # up_to_date, no_release (decided by code)
        return self._verify(data.get("release"), state)

    def _verify(self, release, state: dict) -> Offer:
        if not isinstance(release, dict):
            raise ManifestError("bad_release")
        signed = release.get("signed")
        signature = release.get("signature") if isinstance(release.get("signature"), dict) else {}
        kid, value = signature.get("kid"), signature.get("value")
        if not all(isinstance(v, str) for v in (signed, kid, value)):
            raise ManifestError("bad_release")

        if self.trust.key(kid, "release") is None:
            self._refresh_keys(unknown=True)
        if not self.trust.verify("release", kid, signed.encode("utf-8"), value):
            raise ManifestError("bad_signature", f"kid {kid}")

        parsed = manifest.parse(signed, config.PRODUCT)
        manifest.check_not_older(parsed, APP_VERSION, state.get("released") or "")
        entry = manifest.select_file(parsed, manifest.platform_label())
        if not entry.name.lower().endswith(".exe"):
            raise ManifestError("unsupported_package", entry.name)

        url = next((f.get("url") for f in release.get("files") or []
                    if isinstance(f, dict) and f.get("name") == entry.name), None)
        if not isinstance(url, str) or not url.startswith("https://"):
            raise ManifestError("no_url", entry.name)
        notes = release.get("notes") if isinstance(release.get("notes"), str) else ""
        return Offer(version=parsed.version, released=parsed.released, file=entry, url=url,
                     kid=kid, signed=signed, signature=value, notes=notes)

    # ------------------------------------------------------------------ #
    # Download + stage
    # ------------------------------------------------------------------ #
    def _fetch(self, offer: Offer, folder: str, reuse: str | None = None) -> tuple[str, Offer] | None:
        """The release file as a temp file in `folder`, size and SHA-256 checked
        against the signed manifest. `reuse` (the copy saved to Downloads) is
        copied instead of downloaded when it still matches. None: status is set."""
        last = {"pct": -1}

        def progress(done: int, total: int) -> None:
            pct = int(done * 100 / total) if total else 100
            if pct != last["pct"]:
                last["pct"] = pct
                self._set("downloading", progress=pct, **self._offer_info(offer))

        progress(0, offer.file.size)
        if reuse:
            try:
                with open(reuse, "rb") as src:
                    path = stream_to_file(src, offer.file.size, offer.file.sha256, folder, progress)
                self._log("took %s from %s, size and SHA-256 match", offer.file.name,
                          os.path.dirname(reuse))
                return path, offer
            except (OSError, UpdateError) as exc:
                self._log("saved copy not usable (%s) — downloading", exc, level=logging.WARNING)
                last["pct"] = -1

        started = time.monotonic()
        path = None
        for attempt in range(2):
            try:
                path = self.client.download(offer.url, offer.file.size, offer.file.sha256,
                                            folder, progress)
                break
            except LinkExpired as exc:
                self._log("download link %s, asking again", exc.code)
                if attempt:
                    self._set("error", code="download_failed", **self._offer_info(offer))
                    return None
                try:
                    fresh = self._fetch_offer(_load_state(self.folder), use_cache=False)
                except (UpdateError, ManifestError) as err:
                    self._log("re-check failed: %s", err, level=logging.ERROR)
                    self._set("error", code="download_failed", **self._offer_info(offer))
                    return None
                if fresh is None or fresh.version != offer.version:
                    self._set("idle")
                    return None
                offer = self._offer = fresh
            except DownloadInvalid as exc:
                self._log("download of %s rejected: %s — file deleted", offer.file.name, exc,
                          level=logging.ERROR)
                self._set("error", code="download_invalid", **self._offer_info(offer))
                return None
            except UpdateError as exc:
                state = _load_state(self.folder)
                if isinstance(exc, RetryLater):
                    self._schedule_retry_after(state, time.time(), exc.seconds)
                else:
                    self._schedule_backoff(state, time.time())
                _save_state(self.folder, state)
                self._log("download failed: %s", exc, level=logging.WARNING)
                self._set("error", code="download_failed", **self._offer_info(offer))
                return None
        if path is None:
            return None
        self._log("downloaded %s, size and SHA-256 match (%.1fs)",
                  offer.file.name, time.monotonic() - started)
        return path, offer

    def _self_test(self, path: str, offer: Offer, remove: bool = True) -> bool:
        self._set("verifying", **self._offer_info(offer))
        try:
            installer.self_test(path, offer.version)
        except InstallError as exc:
            if remove:
                installer.remove(path, attempts=5)
            state = _load_state(self.folder)
            _reject(state, offer.version)
            _save_state(self.folder, state)
            self._log("%s failed its self-test (%s) — not installed", offer.version, exc,
                      level=logging.ERROR)
            self._set("error", code="self_test_failed", **self._offer_info(offer))
            return False
        return True

    def _download_and_stage(self, offer: Offer) -> None:
        state = _load_state(self.folder)
        saved = self._saved(state, offer.version)
        got = self._fetch(offer, os.path.dirname(installer.target()),
                          reuse=saved["path"] if saved else None)
        if got is None:
            return
        path, offer = got
        if not self._self_test(path, offer):
            return

        staged_path = installer.sibling("new")
        try:
            installer.stage(path, staged_path)
        except OSError as exc:
            installer.remove(path)
            self._log("staging failed: %s", exc, level=logging.ERROR)
            self._set("error", code="install_failed", **self._offer_info(offer))
            return
        state = _load_state(self.folder)
        state["staged"] = {
            "version": offer.version, "released": offer.released, "kid": offer.kid,
            "signed": offer.signed, "signature": offer.signature, "notes": offer.notes,
            "name": offer.file.name, "size": offer.file.size, "sha256": offer.file.sha256,
            "path": staged_path,
        }
        _save_state(self.folder, state)
        self._log("%s is ready to install", offer.version)
        self._set("ready", **self._offer_info(offer))

    # ------------------------------------------------------------------ #
    # Read-only folder: save to Downloads, or restart as administrator
    # ------------------------------------------------------------------ #
    def _saved(self, state: dict, version: str | None = None) -> dict | None:
        """The copy saved to Downloads, if it is still there and still worth
        offering (newer than this version, not rejected; `version` if given).
        Size only — whoever installs it hashes it again."""
        saved = state.get("saved")
        if not isinstance(saved, dict):
            return None
        try:
            ok = (_newer(saved["version"], APP_VERSION)
                  and saved["version"] not in state["rejected"]
                  and (version is None or saved["version"] == version)
                  and os.path.getsize(saved["path"]) == saved["size"])
        except (KeyError, TypeError, OSError):
            ok = False
        if ok:
            return saved
        state["saved"] = None
        _save_state(self.folder, state)
        return None

    def _save_copy(self, offer: Offer) -> None:
        folder = self.downloads_dir()
        info = self._offer_info(offer)
        state = _load_state(self.folder)
        saved = self._saved(state, offer.version)
        if saved:
            self._set("saved", path=saved["path"], **info)
            return
        installer.cleanup_temp(folder)

        # Already there (an earlier save, or fetched from the program page)?
        name = os.path.basename(offer.file.name)
        existing = os.path.join(folder, name)
        try:
            same = _file_sha256(existing, offer.file.size) == offer.file.sha256
        except OSError:
            same = False

        if same:
            self._log("%s is already in %s, SHA-256 matches", name, folder)
            if not self._self_test(existing, offer, remove=False):
                return
            final = existing
        else:
            got = self._fetch(offer, folder)
            if got is None:
                return
            path, offer = got
            if not self._self_test(path, offer):
                return
            final = installer.unique_path(folder, name)
            try:
                installer.place(path, final)
            except OSError as exc:
                installer.remove(path)
                self._log("could not save to %s: %s", folder, exc, level=logging.ERROR)
                self._set("error", code="save_failed", **info)
                return

        state = _load_state(self.folder)
        state["saved"] = {
            "version": offer.version, "released": offer.released, "notes": offer.notes,
            "name": offer.file.name, "size": offer.file.size, "sha256": offer.file.sha256,
            "path": final,
        }
        _save_state(self.folder, state)
        self._log("%s saved to %s (the program folder is read-only)", offer.version, final)
        self._set("saved", path=final, **info)

    def _elevate(self) -> None:
        before = self.status()
        keep = {k: before[k] for k in ("latest", "released_at", "notes", "path") if k in before}
        self._set("elevating", **keep)
        error = installer.launch_elevated(installer.target(), ["--update-now"])
        if error:
            self._log("restart as administrator: %s", error, level=logging.WARNING)
            # Back to where the user was, with a note why nothing happened.
            self._status = dict(before, notice=error)
            if self._emit_cb:
                self._emit_cb("app-update", dict(self._status))
            return
        self._log("restarting as administrator to install the update")
        if self._quit:
            self._quit()

    def _verified_staged(self, state: dict) -> dict | None:
        """The staged file re-checked from scratch (signature, anti-rollback, hash)."""
        staged = state.get("staged")
        staged_path = installer.sibling("new") if paths.is_frozen() else None
        if not isinstance(staged, dict):
            if staged_path and os.path.exists(staged_path):
                installer.remove(staged_path)
            return None
        try:
            if not self.trust.verify("release", staged["kid"], staged["signed"].encode("utf-8"),
                                     staged["signature"]):
                raise ManifestError("bad_signature")
            parsed = manifest.parse(staged["signed"], config.PRODUCT)
            manifest.check_not_older(parsed, APP_VERSION, state.get("released") or "")
            entry = manifest.select_file(parsed, manifest.platform_label())
            if (parsed.version != staged["version"] or entry.name != staged["name"]
                    or not staged_path or not installer.same_path(staged["path"], staged_path)
                    or parsed.version in state["rejected"]):
                raise ManifestError("stale_stage")
            if _file_sha256(staged_path, entry.size) != entry.sha256:
                raise ManifestError("sha256_mismatch")
        except (ManifestError, KeyError, TypeError, AttributeError, OSError) as exc:
            self._log("staged update discarded: %s", exc, level=logging.WARNING)
            if staged_path:
                installer.remove(staged_path)
            state["staged"] = None
            _save_state(self.folder, state)
            return None
        return dict(staged, released=parsed.released)

    # ------------------------------------------------------------------ #
    # Install: watched handover to the new version
    # ------------------------------------------------------------------ #
    @staticmethod
    def _pending_from(staged: dict, exe: str, old: str, mode: str) -> dict:
        return {
            "version": staged["version"], "released": staged["released"], "kid": staged["kid"],
            "signed": staged["signed"], "signature": staged["signature"],
            "target": exe, "old": old, "attempts": 0, "mode": mode, "at": int(time.time()),
        }

    def _handover(self) -> None:
        state = _load_state(self.folder)
        staged = self._verified_staged(state)
        if not staged or not self.can_install:
            self._set("error", code="install_failed")
            return
        version = staged["version"]
        exe, old = installer.target(), installer.sibling("old")
        self._set("restarting", latest=version, released_at=staged["released"])
        try:
            installer.swap(staged["path"], exe, old)
        except InstallError as exc:
            self._log("install failed: %s", exc, level=logging.ERROR)
            self._set("error", code="install_failed", latest=version)
            return
        state["pending"] = self._pending_from(staged, exe, old, "restart")
        state["staged"] = None
        _save_state(self.folder, state)
        self._log("installed %s, starting it", version)

        try:
            proc = installer.launch(exe)
        except OSError as exc:
            self._log("new version did not start: %s", exc, level=logging.ERROR)
            self._rollback(version, exe, old)
            return

        deadline = time.monotonic() + config.STARTUP_TIMEOUT
        while time.monotonic() < deadline:
            if self._confirmed(version):
                self._log("%s is running — closing %s", version, APP_VERSION)
                self._set("handover", latest=version)
                if self._quit:
                    self._quit()
                return
            if proc.poll() is not None:
                break
            time.sleep(0.5)
        if self._confirmed(version):          # confirmed right before exiting
            if self._quit:
                self._quit()
            return
        if proc.poll() is None:
            installer.kill_tree(proc.pid)
            self._log("%s gave no sign of life in %ss", version, config.STARTUP_TIMEOUT,
                      level=logging.ERROR)
        else:
            self._log("%s exited during startup (code %s)", version, proc.returncode,
                      level=logging.ERROR)
        time.sleep(1)
        self._rollback(version, exe, old)

    def _confirmed(self, version: str) -> bool:
        state = _load_state(self.folder)
        return state.get("installed") == version and not state.get("pending")

    def _rollback(self, version: str, exe: str, old: str) -> None:
        state = _load_state(self.folder)
        try:
            installer.restore(exe, old)
        except InstallError as exc:
            self._log("rollback failed: %s", exc, level=logging.ERROR)
            self._set("error", code="rollback_failed", latest=version)
            return
        _reject(state, version)
        state["pending"] = None
        _save_state(self.folder, state)
        self._log("rolled back to %s; %s will not be installed again automatically",
                  APP_VERSION, version, level=logging.WARNING)
        self._set("error", code="start_failed", latest=version)


def _newer(a: str, b: str) -> bool:
    try:
        return version_tuple(a) > version_tuple(b)
    except ManifestError:
        return False


def _remove_saved_copy(saved: dict) -> None:
    """After a confirmed update: delete the copy we saved to Downloads, but
    only while it is still exactly the file we put there."""
    try:
        path = saved["path"]
        if _file_sha256(path, int(saved["size"])) == saved["sha256"]:
            installer.remove(path, attempts=3)
    except (KeyError, TypeError, ValueError, OSError):
        pass


def _file_sha256(path: str, expected_size: int) -> str:
    import hashlib

    if os.path.getsize(path) != expected_size:
        return ""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
