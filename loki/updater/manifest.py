"""The signed release manifest (`release.signed`) and platform file selection.

The signature is checked over the exact bytes first (verify_release); only then
is the text parsed. Size and SHA-256 come from the signed `file` lines, never
from the unsigned `files[]` list.
"""

import platform
import re
import sys
from dataclasses import dataclass, field

HEADER = "maznet-release:v2"

SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
FILE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
SIZE = re.compile(r"^(0|[1-9]\d{0,11})$")
RELEASED = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$")
PLATFORM = re.compile(r"^(-|[a-z0-9]+-[a-z0-9_]+)$")


class ManifestError(ValueError):
    """The release must not be installed. `code` is a stable reason for UI/logs."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


@dataclass(frozen=True)
class FileEntry:
    sha256: str
    size: int
    platform: str | None      # None = "-" (any platform)
    name: str


@dataclass(frozen=True)
class Manifest:
    version: str
    released: str
    files: list[FileEntry] = field(default_factory=list)


def version_tuple(text: str) -> tuple[int, int, int]:
    m = SEMVER.match(text or "")
    if not m:
        raise ManifestError("bad_version", repr(text))
    return tuple(int(x) for x in m.groups())  # type: ignore[return-value]


def parse(signed: str, product: str) -> Manifest:
    """Parse an already *verified* manifest and check it belongs to `product`."""
    lines = signed.split("\n")
    if lines[0] != HEADER:
        raise ManifestError("bad_manifest", "header")
    if len(lines) < 5:
        raise ManifestError("bad_manifest", "too short")

    head: dict[str, str] = {}
    for line in lines[1:4]:
        key, sep, value = line.partition(" ")
        if not sep or key in head or key not in ("product", "version", "released"):
            raise ManifestError("bad_manifest", "head line")
        head[key] = value
    if head["product"] != product:
        raise ManifestError("wrong_product", head["product"])
    version_tuple(head["version"])
    if not RELEASED.match(head["released"]):
        raise ManifestError("bad_manifest", "released")

    files = []
    for line in lines[4:]:
        parts = line.split(" ")
        if (len(parts) != 5 or parts[0] != "file" or not SHA256_HEX.match(parts[1])
                or not SIZE.match(parts[2]) or not PLATFORM.match(parts[3])
                or not FILE_NAME.match(parts[4])):
            raise ManifestError("bad_manifest", "file line")
        files.append(FileEntry(
            sha256=parts[1],
            size=int(parts[2]),
            platform=None if parts[3] == "-" else parts[3],
            name=parts[4],
        ))
    return Manifest(version=head["version"], released=head["released"], files=files)


def check_not_older(manifest: Manifest, installed: str, last_released: str) -> None:
    """Anti-rollback: strictly newer version, and not released before the last install."""
    if version_tuple(manifest.version) <= version_tuple(installed):
        raise ManifestError("not_newer", f"{manifest.version} <= {installed}")
    # Same fixed format (YYYY-MM-DDTHH:MM:SS+00:00) — string order is time order.
    if last_released and manifest.released < last_released:
        raise ManifestError("older_release", f"{manifest.released} < {last_released}")


def platform_label() -> str | None:
    """windows-x86_64, linux-aarch64, macos-arm64... None when unsupported."""
    os_name = {"win32": "windows", "darwin": "macos"}.get(
        sys.platform, "linux" if sys.platform.startswith("linux") else ""
    )
    machine = platform.machine().lower()
    if machine in ("amd64", "x86_64"):
        arch = "x86_64"
    elif machine in ("arm64", "aarch64"):
        arch = "aarch64" if os_name == "linux" else "arm64"
    else:
        arch = ""
    if not os_name or not arch:
        return None
    return f"{os_name}-{arch}"


def select_file(manifest: Manifest, label: str | None) -> FileEntry:
    """Exactly one file for our platform, else exactly one "-" file, else an error.
    Never falls back to another platform's file or guesses from the name."""
    exact = [f for f in manifest.files if label and f.platform == label]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise ManifestError("no_platform_file", f"{len(exact)} files for {label}")
    generic = [f for f in manifest.files if f.platform is None]
    if len(generic) == 1:
        return generic[0]
    raise ManifestError("no_platform_file", f"{len(generic)} generic files, platform {label}")
