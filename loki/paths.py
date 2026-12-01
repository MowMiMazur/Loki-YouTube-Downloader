"""Path resolution for both source and frozen (PyInstaller) runs."""

import functools
import os
import sys


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def resource_dir() -> str:
    """Bundled assets root (web/, assets/, fonts/)."""
    if is_frozen():
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def app_dir() -> str:
    """Writable dir next to the executable (settings, ffmpeg)."""
    if is_frozen():
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@functools.lru_cache(maxsize=None)
def _writable_dir(name: str) -> str:
    """<app>/<name>, or a per-user fallback when the app sits somewhere
    read-only (Program Files, a network share, a folder locked by security
    software). Never raises — a caller must not lose FFmpeg detection just
    because a directory could not be created."""
    primary = os.path.join(app_dir(), name)
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    fallback = os.path.join(base, "Loki", name)

    # Started "as administrator" from a protected folder (e.g. to update
    # itself): keep using the user's settings and FFmpeg instead of creating a
    # second, empty set next to the exe.
    if is_elevated() and not os.path.isdir(primary) and os.path.isdir(fallback):
        return fallback

    try:
        os.makedirs(primary, exist_ok=True)
        probe = os.path.join(primary, ".write-test")
        with open(probe, "w"):
            pass
        os.remove(probe)
        return primary
    except OSError:
        pass

    try:
        os.makedirs(fallback, exist_ok=True)
    except OSError:
        return primary          # nothing writable; callers degrade gracefully
    return fallback


def config_dir() -> str:
    """Settings dir, created if missing."""
    return _writable_dir("config")


def bin_dir() -> str:
    """Binaries dir (ffmpeg/ffprobe), created if missing."""
    return _writable_dir("bin")


def resource(*parts: str) -> str:
    return os.path.join(resource_dir(), *parts)


def data(*parts: str) -> str:
    return os.path.join(app_dir(), *parts)


@functools.lru_cache(maxsize=None)
def is_elevated() -> bool:
    """Running with administrator rights (Windows, elevated token)."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return False


def downloads_dir() -> str:
    """The user's Downloads folder, also when it was moved (Known Folder API)."""
    if os.name == "nt":
        try:
            import ctypes
            import uuid
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                            ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

            folder_id = GUID.from_buffer_copy(uuid.UUID("374DE290-123F-4565-9164-39C4925E467B").bytes_le)
            shell32, ole32 = ctypes.windll.shell32, ctypes.windll.ole32  # type: ignore[attr-defined]
            shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD,
                                                     wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
            shell32.SHGetKnownFolderPath.restype = ctypes.HRESULT
            ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
            buf = ctypes.c_void_p()
            try:
                shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(buf))
                path = ctypes.wstring_at(buf.value) if buf.value else ""
            finally:
                ole32.CoTaskMemFree(buf)
            if path and os.path.isdir(path):
                return path
        except Exception:  # noqa: BLE001 — HRESULT failure raises OSError
            pass
    return default_download_dir()


def default_download_dir() -> str:
    downloads = os.path.join(os.path.expanduser("~"), "Downloads")
    return downloads if os.path.isdir(downloads) else os.path.expanduser("~")
