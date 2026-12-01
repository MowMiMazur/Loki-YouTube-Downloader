"""Self-replacement of the single-file Windows executable.

A running .exe can't be overwritten on Windows, but it can be renamed:
    Loki.exe        -> Loki.old.exe   (kept, hidden, until the new one is confirmed)
    Loki.new.exe    -> Loki.exe       (the verified, self-tested download)
Every file lives in the executable's own folder, so both renames stay on one
filesystem and are atomic.
"""

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time

from .. import paths
from . import config
from .client import TEMP_PREFIX

_FILE_ATTRIBUTE_HIDDEN = 0x2
_FILE_ATTRIBUTE_NORMAL = 0x80
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


class InstallError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


# ---------------------------------------------------------------------- #
# Locations
# ---------------------------------------------------------------------- #
def target() -> str:
    return os.path.abspath(sys.executable)


def sibling(kind: str, exe: str | None = None) -> str:
    """Loki.exe -> Loki.new.exe / Loki.old.exe / Loki.failed.exe"""
    exe = exe or target()
    stem, _ = os.path.splitext(os.path.basename(exe))
    return os.path.join(os.path.dirname(exe), f"{stem}.{kind}.exe")


def same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def can_self_install() -> tuple[bool, str]:
    """(True, "") or (False, reason code for the UI)."""
    if os.name != "nt":
        return False, "unsupported_os"
    if not paths.is_frozen():
        return False, "source_run"
    folder = os.path.dirname(target())
    try:
        fd, probe = tempfile.mkstemp(prefix=TEMP_PREFIX + "probe-", dir=folder)
        os.close(fd)
        os.remove(probe)
    except OSError:
        return False, "folder_read_only"
    return True, ""


# ---------------------------------------------------------------------- #
# File attributes (Windows) — hidden helpers next to the exe
# ---------------------------------------------------------------------- #
def _set_attrs(path: str, attrs: int) -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.kernel32.SetFileAttributesW(str(path), attrs)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass


def hide(path: str) -> None:
    _set_attrs(path, _FILE_ATTRIBUTE_HIDDEN)


def unhide(path: str) -> None:
    _set_attrs(path, _FILE_ATTRIBUTE_NORMAL)


def _move(src: str, dst: str, attempts: int = 10) -> None:
    """os.replace with retries — antivirus scanners hold fresh files briefly."""
    for i in range(attempts):
        try:
            unhide(src)
            if os.path.exists(dst):
                unhide(dst)
            os.replace(src, dst)
            return
        except OSError:
            if i == attempts - 1:
                raise
            time.sleep(0.5)


def remove(path: str, attempts: int = 1) -> bool:
    for i in range(attempts):
        try:
            unhide(path)
            os.remove(path)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            if i < attempts - 1:
                time.sleep(0.5)
    return False


# ---------------------------------------------------------------------- #
# Processes
# ---------------------------------------------------------------------- #
def _child_env() -> dict:
    env = os.environ.copy()
    # The new exe must unpack itself instead of reusing this process's bundle.
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def self_test(exe: str, expected_version: str, timeout: int = config.SELF_TEST_TIMEOUT) -> None:
    """Run `exe --self-test <file>`; it must report `expected_version`."""
    fd, result = tempfile.mkstemp(prefix="loki-selftest-", suffix=".json")
    os.close(fd)
    os.remove(result)
    try:
        try:
            proc = subprocess.Popen(
                [exe, "--self-test", result],
                cwd=os.path.dirname(exe), env=_child_env(), creationflags=_NO_WINDOW,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise InstallError("self_test_failed", f"start: {exc}") from None
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_tree(proc.pid)
            raise InstallError("self_test_failed", "timeout") from None
        try:
            with open(result, "r", encoding="utf-8") as f:
                report = json.load(f)
        except (OSError, ValueError):
            raise InstallError("self_test_failed", f"no report (exit {code})") from None
        if code != 0 or not isinstance(report, dict) or not report.get("ok"):
            raise InstallError("self_test_failed", f"exit {code}")
        if report.get("version") != expected_version:
            raise InstallError("self_test_failed", f"version {report.get('version')!r}")
    finally:
        remove(result)


def launch(exe: str) -> subprocess.Popen:
    return subprocess.Popen(
        [exe], cwd=os.path.dirname(exe), env=_child_env(), creationflags=_DETACHED,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        close_fds=True,
    )


_SE_ERR_ACCESSDENIED = 5      # ShellExecute's answer when the UAC prompt is declined


def launch_elevated(exe: str, args: list[str]) -> str | None:
    """Start `exe args` "as administrator" (UAC prompt). None on success,
    otherwise "elevation_cancelled" or "elevation_failed"."""
    if os.name != "nt":
        return "elevation_failed"
    from ctypes import wintypes

    previous = os.environ.get("PYINSTALLER_RESET_ENVIRONMENT")
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"    # in case the environment is inherited
    com = None
    try:
        windll = ctypes.windll  # type: ignore[attr-defined]
        # ShellExecute from a worker thread: COM first (STA, no OLE1 DDE).
        com = windll.ole32.CoInitializeEx(None, 0x2 | 0x4)
        user32 = windll.user32
        user32.GetForegroundWindow.restype = wintypes.HWND
        owner = user32.GetForegroundWindow()       # the app's window: UAC prompt in front of it
        shell_execute = windll.shell32.ShellExecuteW
        shell_execute.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                  wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int]
        shell_execute.restype = ctypes.c_void_p
        rc = shell_execute(owner, "runas", exe, subprocess.list2cmdline(args),
                           os.path.dirname(exe), 1) or 0
    except Exception:  # noqa: BLE001
        return "elevation_failed"
    finally:
        if com in (0, 1):                          # S_OK / S_FALSE: balance it
            ctypes.windll.ole32.CoUninitialize()  # type: ignore[attr-defined]
        if previous is None:
            os.environ.pop("PYINSTALLER_RESET_ENVIRONMENT", None)
        else:
            os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = previous
    if rc > 32:
        return None
    return "elevation_cancelled" if rc == _SE_ERR_ACCESSDENIED else "elevation_failed"


def reveal(path: str) -> bool:
    """Open Explorer with `path` selected."""
    if os.name != "nt" or not os.path.exists(path):
        return False
    try:
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
    except OSError:
        return False
    return True


def kill_tree(pid: int) -> None:
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], creationflags=_NO_WINDOW,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
    except (OSError, subprocess.SubprocessError):
        pass


# ---------------------------------------------------------------------- #
# Swap / rollback
# ---------------------------------------------------------------------- #
def stage(downloaded: str, staged: str) -> None:
    _move(downloaded, staged)
    hide(staged)


def unique_path(folder: str, name: str) -> str:
    """folder/name, or "name (1).exe", "name (2).exe"… when it is taken."""
    stem, ext = os.path.splitext(name)
    path, n = os.path.join(folder, name), 1
    while os.path.exists(path):
        path, n = os.path.join(folder, f"{stem} ({n}){ext}"), n + 1
    return path


def place(downloaded: str, final: str) -> None:
    """Give a verified download its final, visible name (Downloads fallback)."""
    _move(downloaded, final)


def swap(staged: str, exe: str, old: str) -> None:
    """exe -> old, staged -> exe. On failure the original exe is put back."""
    if os.path.exists(old) and not remove(old, attempts=5):
        raise InstallError("swap_failed", "previous backup is in use")
    try:
        _move(exe, old)
    except OSError as exc:
        raise InstallError("swap_failed", f"backup: {exc}") from None
    try:
        _move(staged, exe)
    except OSError as exc:
        try:
            _move(old, exe)
        except OSError:
            pass
        raise InstallError("swap_failed", f"replace: {exc}") from None
    unhide(exe)
    hide(old)


def restore(exe: str, old: str, running_from_exe: bool = False) -> None:
    """Put `old` back in place of `exe`. When this very process runs from `exe`
    it can't be replaced, only renamed away — it goes to *.failed.exe."""
    if not os.path.exists(old):
        raise InstallError("rollback_failed", "backup missing")
    try:
        if running_from_exe:
            failed = sibling("failed", exe)
            if os.path.exists(failed):
                remove(failed, attempts=3)
            _move(exe, failed)
            hide(failed)
        _move(old, exe)
        unhide(exe)
    except OSError as exc:
        raise InstallError("rollback_failed", str(exc)) from None


def cleanup(exe: str | None = None, max_age: int = 3600) -> None:
    """Leftovers of earlier updates: backups and stale downloads. Files still in
    use (a backup some process runs from) simply stay until the next start."""
    exe = exe or target()
    for kind in ("old", "failed"):
        remove(sibling(kind, exe))
    cleanup_temp(os.path.dirname(exe), max_age)


def cleanup_temp(folder: str, max_age: int = 3600) -> None:
    """Partial downloads left behind by a crash (never anything else)."""
    try:
        names = os.listdir(folder)
    except OSError:
        return
    now = time.time()
    for name in names:
        if not name.startswith(TEMP_PREFIX):
            continue
        path = os.path.join(folder, name)
        try:
            if now - os.path.getmtime(path) > max_age:
                remove(path)
        except OSError:
            pass
