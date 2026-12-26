"""The download engine: gallery-dl, helped by yt-dlp for some videos.

Instagram changes often, and the engine changes with it. A copy comes with
the app, but newer releases are fetched from the Python Package Index into the
app's own folder and take over from there. That way the engine can be updated
even when the app is a single .exe file.
"""

import hashlib
import importlib
import io
import re
import shutil
import sys
import urllib.parse
import zipfile
from importlib import metadata

from . import paths

# package on the index -> module it contains
PACKAGES = {"gallery-dl": "gallery_dl", "yt-dlp": "yt_dlp"}
INDEX = "https://pypi.org/pypi/{}/json"
FILES_HOST = "files.pythonhosted.org"


class UpdateError(Exception):
    pass


def _home():
    return paths.data_dir() / "engine"


def _installed():
    """Downloaded versions, as {package: version}."""
    data = paths.read_json(_home() / "versions.json", {})
    return {name: version for name, version in data.items()
            if name in PACKAGES and isinstance(version, str)
            and (_home() / f"{name}-{version}").is_dir()}


def _bundled(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return ""


def _order(version):
    return [int(part) for part in re.findall(r"\d+", version)]


def _current(name):
    """(version, folder), with no folder for the copy that came with the app."""
    bundled, fetched = _bundled(name), _installed().get(name, "")
    if _order(fetched) > _order(bundled):
        return fetched, _home() / f"{name}-{fetched}"
    return bundled, None


def version():
    return _current("gallery-dl")[0] or "missing"


def activate():
    """Make the newest engine importable. Call before importing it."""
    for name, module in PACKAGES.items():
        folder = _current(name)[1]
        if not folder:
            continue
        sys.path.insert(0, str(folder))
        try:
            importlib.import_module(module)
        except Exception:
            # Better an older engine than none at all.
            sys.path.remove(str(folder))
            for key in [k for k in sys.modules
                        if k == module or k.startswith(module + ".")]:
                del sys.modules[key]


# --------------------------------------------------------------------------
# Updating

def _runs_here(requirement):
    """Check a "requires Python" note such as ">=3.10"."""
    for sign, wanted in re.findall(r"(>=|<)\s*([\d.]+)", requirement or ""):
        mine, wanted = list(sys.version_info[:3]), _order(wanted)
        if (sign == ">=" and mine < wanted) or (sign == "<" and mine >= wanted):
            return False
    return True


def _fetch(session, name):
    """Download the latest release if it's newer. Returns its version."""
    answer = session.get(INDEX.format(name), timeout=30)
    answer.raise_for_status()
    release = answer.json()
    latest = release["info"]["version"]
    if _order(latest) <= _order(_current(name)[0]):
        return None
    if not re.fullmatch(r"[0-9A-Za-z.]+", latest):
        raise UpdateError(f"Unexpected version number for {name}.")
    if not _runs_here(release["info"].get("requires_python")):
        raise UpdateError(f"{name} {latest} needs a newer version of this app.")

    for file in release["urls"]:
        if file["filename"].endswith("-py3-none-any.whl"):
            break
    else:
        raise UpdateError(f"{name} {latest} has no file this app can use.")
    if urllib.parse.urlsplit(file["url"]).hostname != FILES_HOST:
        raise UpdateError(f"{name} {latest} is offered from an unknown site.")

    answer = session.get(file["url"], timeout=120)
    answer.raise_for_status()
    if hashlib.sha256(answer.content).hexdigest() != file["digests"]["sha256"]:
        raise UpdateError(f"The download of {name} {latest} was damaged. "
                          "Try again.")

    target = _home() / f"{name}-{latest}"
    fresh = _home() / f"{name}-{latest}.new"
    for folder in (target, fresh):
        shutil.rmtree(folder, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(answer.content)) as wheel:
        wheel.extractall(fresh)
    if not (fresh / PACKAGES[name] / "__init__.py").is_file():
        shutil.rmtree(fresh, ignore_errors=True)
        raise UpdateError(f"{name} {latest} isn't laid out as expected.")
    fresh.rename(target)
    return latest


def update():
    """Bring both packages up to date. Returns {package: new version}."""
    import requests

    _home().mkdir(parents=True, exist_ok=True)
    updated = {}
    with requests.Session() as session:
        for name in PACKAGES:
            try:
                latest = _fetch(session, name)
            except (requests.RequestException, KeyError, ValueError) as exc:
                raise UpdateError(
                    f"Couldn't download {name}: {exc}") from exc
            if latest:
                updated[name] = latest
                paths.write_json(_home() / "versions.json",
                                 {**_installed(), name: latest})
    _clean_up()
    return updated


def _clean_up():
    """Delete downloaded versions that are no longer used."""
    keep = {f"{name}-{number}" for name, number in _installed().items()}
    for folder in _home().iterdir():
        if folder.is_dir() and folder.name not in keep:
            shutil.rmtree(folder, ignore_errors=True)
