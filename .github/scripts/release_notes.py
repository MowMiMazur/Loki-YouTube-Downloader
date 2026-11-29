"""Validate the release notes carried by an annotated tag, and extract them.

The notes of a release are the message of its annotated tag, in this layout
(sections are optional, but the ones present keep this order and both
languages carry the same ones):

    # [v1.2.3]

    ## Polski

    ### Zmiany krytyczne
    * ...
    ### Nowości
    * ...
    ### Poprawki
    * ...

    ---

    ## English

    ### Critical changes
    * ...
    ### New features
    * ...
    ### Fixes
    * ...

Usage:
    python .github/scripts/release_notes.py v1.2.3                 # check the tag
    python .github/scripts/release_notes.py v1.2.3 --out notes.md  # check + write
    python .github/scripts/release_notes.py v1.2.3 --file notes.md # check a draft
                                                                   # before tagging
Exit code 0 = valid, 1 = invalid / tag missing / lightweight tag.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys

LANGUAGES = [
    ("Polski", ["Zmiany krytyczne", "Nowości", "Poprawki"]),
    ("English", ["Critical changes", "New features", "Fixes"]),
]
SEPARATOR = "---"
TAG_RE = re.compile(r"^v\d+\.\d+\.\d+$")
SIGNATURE_MARKERS = (
    "-----BEGIN PGP SIGNATURE-----",
    "-----BEGIN SSH SIGNATURE-----",
    "-----BEGIN SIGNED MESSAGE-----",
)

_ANNOTATE = os.environ.get("GITHUB_ACTIONS") == "true"


class NotesError(Exception):
    pass


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True)


def tag_message(tag: str) -> str:
    ref = f"refs/tags/{tag}"
    kind = _git("cat-file", "-t", ref)
    if kind.returncode != 0:
        raise NotesError(f"Tag {tag} does not exist.")
    if kind.stdout.decode().strip() != "tag":
        raise NotesError(
            f"Tag {tag} is lightweight — release notes live in an annotated tag. "
            f"Recreate it with: git tag -a {tag} --cleanup=whitespace -F notes.md"
        )
    raw = _git("cat-file", "-p", ref)
    if raw.returncode != 0:
        raise NotesError(f"Cannot read tag {tag}.")
    # Header (object/type/tag/tagger) ends at the first blank line.
    _, _, body = raw.stdout.decode("utf-8").partition("\n\n")
    for marker in SIGNATURE_MARKERS:
        cut = body.find(marker)
        if cut != -1:
            body = body[:cut]
    return body


def normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    lines = [line.rstrip() for line in text.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n"


def validate(text: str, tag: str) -> list[str]:
    """Return a list of problems; empty means the notes are valid."""
    errors: list[str] = []
    lines = text.split("\n")

    def err(lineno: int, msg: str) -> None:
        errors.append(f"line {lineno}: {msg}")

    title = f"# [{tag}]"
    if not lines or lines[0] != title:
        err(1, f"first line must be exactly '{title}' (found '{lines[0] if lines else ''}')")

    lang_names = [name for name, _ in LANGUAGES]
    lang_idx = -1                          # index into LANGUAGES
    found: dict[str, list[tuple[str, int]]] = {}   # lang -> [(section, bullets)]
    section_idx = -1
    separator_line = 0
    in_section = False

    for no, line in enumerate(lines[1:], start=2):
        if not line:
            continue

        if line == SEPARATOR:
            if separator_line:
                err(no, f"'{SEPARATOR}' may appear only once (between Polski and English)")
            elif lang_idx != 0:
                err(no, f"'{SEPARATOR}' must come after the Polski part, before ## English")
            separator_line = no
            in_section = False
            continue

        if line.startswith("## "):
            name = line[3:].strip()
            expected = lang_idx + 1
            if name not in lang_names:
                err(no, f"unknown language heading '## {name}' (allowed: {', '.join(lang_names)})")
            elif lang_names.index(name) != expected:
                err(no, f"'## {name}' out of order — expected '## {lang_names[min(expected, len(lang_names) - 1)]}'")
            else:
                if name == "English" and not separator_line:
                    err(no, f"missing '{SEPARATOR}' line before '## English'")
                lang_idx = expected
                found[name] = []
                section_idx = -1
            in_section = False
            continue

        if line.startswith("### "):
            name = line[4:].strip()
            if lang_idx < 0:
                err(no, f"section '### {name}' before any language heading")
                continue
            lang, allowed = LANGUAGES[lang_idx]
            if name not in allowed:
                err(no, f"unknown {lang} section '### {name}' (allowed, in this order: {', '.join(allowed)})")
                in_section = False
                continue
            idx = allowed.index(name)
            if idx <= section_idx:
                err(no, f"'### {name}' duplicated or out of order (order: {', '.join(allowed)})")
            section_idx = max(section_idx, idx)
            found[lang].append((name, 0))
            in_section = True
            continue

        if line.startswith("#"):
            err(no, f"unexpected heading '{line}' — only '# [{tag}]', '## <language>' and '### <section>' are used")
            continue

        if line.startswith("* "):
            if not in_section:
                err(no, "bullet outside a '### <section>'")
                continue
            if not line[2:].strip():
                err(no, "empty bullet")
            lang = LANGUAGES[lang_idx][0]
            name, count = found[lang][-1]
            found[lang][-1] = (name, count + 1)
            continue

        if re.match(r"^[-+] ", line):
            err(no, "bullets use '* ', not '- ' or '+ '")
            continue

        if line[0] in " \t":
            if not in_section or not found[LANGUAGES[lang_idx][0]][-1][1]:
                err(no, "indented line must follow a bullet")
            continue

        err(no, f"unexpected text outside a bullet: '{line[:60]}'")

    for lang, allowed in LANGUAGES:
        if lang not in found:
            errors.append(f"missing '## {lang}' part")
            continue
        if not found[lang]:
            errors.append(f"'## {lang}' has no '### <section>'")
        for name, count in found[lang]:
            if count == 0:
                errors.append(f"{lang}: section '### {name}' has no bullets")

    # Both languages must describe the same sections (same positions in order).
    if all(lang in found for lang, _ in LANGUAGES):
        shape = [
            [allowed.index(name) for name, _ in found[lang] if name in allowed]
            for lang, allowed in LANGUAGES
        ]
        if shape[0] != shape[1]:
            pl = [LANGUAGES[0][1][i] for i in shape[0]]
            en = [LANGUAGES[1][1][i] for i in shape[1]]
            errors.append(
                f"Polski and English sections differ: {pl} vs {en} "
                "(each Polish section needs its English counterpart)"
            )

    return errors


def main() -> int:
    # Polish section names must survive a Windows console / CI log pipe.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tag", help="release tag, e.g. v1.2.3")
    parser.add_argument("--file", help="validate this file instead of the tag message")
    parser.add_argument("--out", help="write the validated notes here (UTF-8)")
    args = parser.parse_args()

    try:
        if not TAG_RE.match(args.tag):
            raise NotesError(f"'{args.tag}' is not a release tag (vX.Y.Z).")
        if args.file:
            with open(args.file, encoding="utf-8") as f:
                raw = f.read()
        else:
            raw = tag_message(args.tag)
    except (NotesError, OSError) as exc:
        print(f"::error::{exc}" if _ANNOTATE else f"ERROR: {exc}", file=sys.stderr)
        return 1

    notes = normalize(raw)
    errors = validate(notes, args.tag)
    if errors:
        source = args.file or f"tag {args.tag}"
        print(f"Release notes in {source} are invalid:", file=sys.stderr)
        if not args.file and not re.search(r"(?m)^#", notes):
            # git tag's default --cleanup=strip treats "#" lines as comments.
            errors.insert(0, "the tag has no headings at all - it was probably created without "
                             f"--cleanup=whitespace (git tag -a {args.tag} --cleanup=whitespace -F notes.md)")
        for e in errors:
            print(f"::error title=Release notes::{e}" if _ANNOTATE else f"  - {e}", file=sys.stderr)
        return 1

    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(notes)
    print(f"Release notes for {args.tag}: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
