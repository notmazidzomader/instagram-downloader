"""Turn whatever was pasted into the address field into something to download."""

import re
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

ROOT = "https://www.instagram.com"
_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com",
          "instagr.am", "www.instagr.am"}
_USERNAME = re.compile(r"[A-Za-z0-9_](?:[A-Za-z0-9._]{0,28}[A-Za-z0-9_])?\Z")
_CODE = re.compile(r"[A-Za-z0-9_-]{5,}\Z")

# What the "My ..." buttons write into the address field.
MY_SAVED = "my saved posts"
MY_REPOSTS = "my reposts"
_MINE = re.compile(rf"\b(?:{MY_SAVED}|{MY_REPOSTS})\b", re.IGNORECASE)

# First path segments that are Instagram pages, not people.
_RESERVED = {"about", "accounts", "api", "challenge", "developer", "direct",
             "directory", "emails", "explore", "graphql", "legal", "web",
             "your_activity", "press", "privacy", "terms"}
_POST_KINDS = {"p": "post", "tv": "post", "reel": "reel", "reels": "reel"}


@dataclass(frozen=True)
class Target:
    kind: str        # profile, reposts, saved, collection,
    #                  post, reel, story, highlight or share
    name: str        # username, collection, or the post's short code;
    #                  empty where it's about the signed-in account
    url: str

    @property
    def private(self):
        """Whether this needs to know who is signed in."""
        return self.kind in ("saved", "collection") or \
            self.kind == "reposts" and not self.name

    @property
    def browsable(self):
        """Whether this is a long list that can be cut short or resumed."""
        return self.kind in ("profile", "reposts", "saved", "collection")

    @property
    def label(self):
        if self.kind == "profile":
            return "@" + self.name
        if self.kind == "saved":
            return "My saved posts"
        if self.kind == "reposts":
            return f"Reposts by @{self.name}" if self.name else "My reposts"
        return {"post": "Post", "reel": "Reel", "story": "Story",
                "highlight": "Highlight", "share": "Shared link",
                "collection": "Saved in",
                }[self.kind] + " " + self.name


def parse(text):
    """Return a Target, or None if the text isn't something we can download."""
    text = text.strip().strip("<>\"'")
    if not text or any(c.isspace() for c in text):
        return None

    if "/" not in text:
        name = text[1:] if text.startswith("@") else text
        if name.lower() in _HOSTS or not _USERNAME.match(name):
            return None
        return _profile(name)

    if "://" not in text:
        text = "https://" + text
    try:
        parts = urlsplit(text)
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or host not in _HOSTS:
        return None

    path = [p for p in parts.path.split("/") if p]
    if not path:
        return None
    first = path[0].lower()

    if first == "share" and len(path) > 1:
        return Target("share", path[-1], f"{ROOT}/{'/'.join(path)}/")

    if first == "s" and len(path) > 1:
        query = f"?{parts.query}" if parts.query else ""
        return Target("highlight", path[1], f"{ROOT}/s/{path[1]}{query}")

    if first == "stories":
        if len(path) > 2 and path[1].lower() == "highlights":
            if path[2].isdecimal():
                return Target("highlight", path[2],
                              f"{ROOT}/stories/highlights/{path[2]}/")
            return None
        if len(path) > 1 and _USERNAME.match(path[1]):
            tail = f"{path[2]}/" if len(path) > 2 and path[2].isdecimal() else ""
            return Target("story", "@" + path[1],
                          f"{ROOT}/stories/{path[1]}/{tail}")
        return None

    # instagram.com/p/CODE and instagram.com/USER/p/CODE
    for i in (0, 1):
        if len(path) > i + 1 and path[i].lower() in _POST_KINDS:
            code = path[i + 1]
            if not _CODE.match(code):
                return None
            kind = _POST_KINDS[path[i].lower()]
            segment = "reel" if kind == "reel" else "p"
            return Target(kind, code, f"{ROOT}/{segment}/{code}/")

    if first in _RESERVED or first in _POST_KINDS or \
            not _USERNAME.match(path[0]):
        return None

    section = path[1].lower() if len(path) > 1 else ""
    if section == "reposts":
        name = path[0].lower()
        return Target("reposts", name, f"{ROOT}/{name}/reposts/")
    if section == "saved":
        # Whatever name is in the link, Instagram only ever shows your own.
        if len(path) > 3 and path[3].isdecimal():
            return Target("collection", unquote(path[2]),
                          f"{ROOT}/{path[0]}/saved/{path[2]}/{path[3]}/")
        return Target("saved", "", f"{ROOT}/me/saved/")
    return _profile(path[0])


def _profile(name):
    name = name.lower()
    return Target("profile", name, f"{ROOT}/{name}/")


def parse_many(text):
    """Split pasted text into targets. Returns (targets, words not understood)."""
    good, bad = [], []
    for phrase in _MINE.findall(text):
        kind = "saved" if phrase.lower() == MY_SAVED else "reposts"
        target = Target(kind, "", f"{ROOT}/me/{kind}/")
        if target not in good:
            good.append(target)
    text = _MINE.sub(" ", text)
    for word in text.replace(",", " ").split():
        target = parse(word)
        if target is None:
            bad.append(word)
        elif target not in good:
            good.append(target)
    return good, bad
