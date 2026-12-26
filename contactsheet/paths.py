"""Where the app keeps its own files, plus small helpers for writing them."""

import json
import os
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"


def data_dir():
    override = os.environ.get("CONTACTSHEET_DATA")
    if override:
        base = Path(override)
    elif WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA",
                                   Path.home() / "AppData/Local")) / "ContactSheet"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME",
                                   Path.home() / ".local/share")) / "contactsheet"
    base.mkdir(parents=True, exist_ok=True)
    return base


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as fp:
            data = json.load(fp)
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) else default


def write_atomic(path, data):
    """Write bytes so that a crash halfway never leaves a broken file."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as fp:
        fp.write(data)
    os.replace(tmp, path)


def write_json(path, data):
    write_atomic(path, json.dumps(data, ensure_ascii=False,
                                  indent=1).encode("utf-8"))
