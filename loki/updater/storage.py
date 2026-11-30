"""Small JSON files written atomically (temp file + rename in the same dir)."""

import json
import os
import tempfile
import time


def read_json(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_json(path: str, data: dict) -> bool:
    directory = os.path.dirname(path) or "."
    try:
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=directory)
    except OSError:
        return False
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        # On Windows the rename fails while another process has the file open
        # for reading (the old version polls the state during a handover).
        for attempt in range(40):
            try:
                os.replace(tmp, path)
                return True
            except PermissionError:
                if attempt == 39:
                    raise
                time.sleep(0.05)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return False
