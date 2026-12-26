"""The part that talks to Instagram. Runs as its own process.

The window starts this app again with ``--worker``, writes one JSON job to its
stdin and reads one JSON event per line from its stdout. Keeping it separate
means Stop can simply end the process, and an updated download engine is
picked up by the next job without restarting the window.

Every request is made by gallery-dl, at gallery-dl's own pace for Instagram.
"""

import json
import logging
import os
import sys
import time
from datetime import datetime

from . import engine, paths
from .targets import ROOT

# Instagram pins at most three posts to the top of a profile. Seeing more old
# posts than that in a row means we've really reached the old part.
ENOUGH_IN_A_ROW = 5

# Give up once this many files in a row can't be saved.
TOO_MANY_FAILURES = 5

SECTION_URLS = {
    "avatar": ROOT + "/{}/avatar/",
    "stories": ROOT + "/stories/{}/",
    "highlights": ROOT + "/{}/highlights/",
    "posts": ROOT + "/{}/posts/",
    "reels": ROOT + "/{}/reels/",
    "reposts": ROOT + "/{}/reposts/",
    "tagged": ROOT + "/{}/tagged/",
}
SECTION_ORDER = tuple(SECTION_URLS)

# Long lists, whose position is worth remembering
LISTS = ("posts", "reels", "reposts", "tagged", "saved", "collection")
# Lists with the newest post first. The others go by when something was
# saved, reposted or tagged, so an old post there says nothing about the rest.
BY_DATE = ("posts", "reels")
# Lists of other people's posts, which get their author's name in the file name
FROM_OTHERS = ("reposts", "saved", "collection")

# Errors after which carrying on would only make things worse.
FATAL = {"login", "expired", "challenge", "rate_limit", "network", "files",
         "disk", "disk_full"}

_out = None


def emit(kind, **data):
    data["t"] = kind
    try:
        _out.write(json.dumps(data, ensure_ascii=False) + "\n")
        _out.flush()
    except OSError:
        os._exit(1)   # the window is gone, so there's no one to work for


# --------------------------------------------------------------------------
# Remembering where an interrupted profile download got to

class Progress:
    """Position of unfinished profile downloads, saved after every page.

    A position is only good for the same folder and the same kinds of files.
    With anything else, the part before it would be missing files.
    """

    def __init__(self, spec):
        self.path = paths.data_dir() / "progress.json"
        self.username = spec["username"]
        self.home = os.path.join(spec["folder"], self.username)
        self.match = [spec["folder"], spec["photos"], spec["videos"]]

    def _edit(self, section, value):
        data = paths.read_json(self.path, {})
        user = data.setdefault(self.username, {})
        if value is None:
            user.pop(section, None)
            if not user:
                del data[self.username]
        else:
            user[section] = value
        try:
            paths.write_json(self.path, data)
        except OSError:
            pass  # only costs the ability to resume

    def get(self, section):
        saved = paths.read_json(self.path, {}).get(
            self.username, {}).get(section)
        if saved and saved["match"] == self.match and \
                os.path.isdir(self.home):
            return saved
        return None

    def save(self, section, cursor, posts):
        self._edit(section, {"cursor": cursor, "posts": posts,
                             "match": self.match})

    def clear(self, section):
        self._edit(section, None)


# --------------------------------------------------------------------------
# Explaining failures

def classify(exc, message, section, logged_in):
    """Map an engine failure to one of the codes the window knows how to word."""
    text = f"{message} {exc or ''}".lower()
    status = getattr(exc, "status", None)
    name = exc.__class__.__name__ if exc else ""

    if isinstance(exc, OSError) and getattr(exc, "errno", None) == 28:
        return "disk_full"
    if "redirect to challenge" in text or name == "ChallengeError" or \
            "checkpoint" in text:
        return "challenge"
    if status == 429 or "429" in text or "wait a few minutes" in text:
        return "rate_limit"
    if "redirect to login" in text or "redirect to home" in text or \
            status in (401, 403) or "login_required" in text or \
            name in ("AuthRequired", "AuthorizationError"):
        return "expired" if logged_in else "login"
    if name == "NotFoundError" or status == 404:
        return "not_found" if logged_in else "not_found_anon"
    if name == "HttpError" and not status:
        return "network"
    if status and status >= 500:
        return "server"
    if isinstance(exc, OSError):
        return "disk"
    if section == "single" and isinstance(exc, (TypeError, LookupError)):
        return "no_post"   # Instagram answered, but without the post in it
    return "engine"


# --------------------------------------------------------------------------
# Engine glue

def build_job_class(ctx):
    """Create the DownloadJob subclass that reports to the window."""
    from gallery_dl import exception, job, output

    class Output:
        """Receives file-level progress from the engine."""

        def __init__(self, owner):
            self.owner = owner
            self.last = 0.0

        def start(self, path):
            self.last = 0.0
            emit("start", path=clean_path(path))

        def progress(self, total, done, speed):
            now = time.monotonic()
            if now - self.last >= 0.15:
                self.last = now
                emit("progress", total=total or 0, done=done, speed=speed)

        def skip(self, path):
            self.owner.file_ready(path, False)

        def success(self, path):
            self.owner.file_ready(path, True)

    class Logger(output.LoggerAdapter):
        """The engine hands exceptions to its logger; keep the latest one."""

        def traceback(self, exc):
            ctx["excs"].append(exc)
            super().traceback(exc)

    class SheetJob(job.DownloadJob):
        _logger_adapter = Logger

        def __init__(self, url, parent=None):
            super().__init__(url, parent)
            self.out = Output(self)
            self.section = ctx["section"]
            self.known_in_a_row = self.failed_in_a_row = 0
            self.post_files = self.post_new = 0
            self.post_pinned = False
            self.captioned = True
            extr = self.extractor
            extr.sleep = self._sleep
            extr.wait = self._wait

        # -- pacing ------------------------------------------------------

        def _sleep(self, seconds, reason):
            if seconds >= 1.0:
                emit("wait", seconds=round(seconds, 1), reason=reason)
            time.sleep(seconds)

        def _wait(self, seconds=None, until=None, adjust=1.0, reason=""):
            if seconds is None:
                seconds = float(until) - time.time()
            seconds = max(0.0, float(seconds) + adjust)
            emit("wait", seconds=round(seconds, 1), reason="limit")
            time.sleep(seconds)

        # -- choosing posts ----------------------------------------------

        def _init(self):
            super()._init()
            extr = self.extractor
            self._watch_privacy(extr)
            if self.section in LISTS:
                self._limit_posts(extr)
                self._track_position(extr)
            elif ctx["since"]:
                inner = self.pred_url

                def recent(url, kwdict):
                    return self._recent(kwdict) and inner(url, kwdict)
                self.pred_url = recent

        def _watch_privacy(self, extr):
            """Notice when a profile is looked up that we can't see into."""
            if self.section in ("avatar", "me"):
                return      # these are visible either way
            look_up = extr.api.user

            def user(*args, **kwargs):
                found = look_up(*args, **kwargs)
                ctx["private"] = closed_to(found, ctx["my_id"])
                return found
            extr.api.user = user

        @staticmethod
        def _recent(kwdict):
            try:
                stamp = (kwdict["date"] - datetime(1970, 1, 1)).total_seconds()
            except (KeyError, TypeError):
                return True
            return stamp >= ctx["since"]

        def _limit_posts(self, extr):
            """Apply 'latest N' and 'since' without asking for extra pages."""
            source = self._reel_source(extr) if self.section == "reels" \
                else extr.posts
            limit, since = ctx["latest"], ctx["since"]

            def posts():
                taken = old = 0
                for post in source():
                    pinned = self.section in BY_DATE and \
                        bool(extr._extract_pinned(post))
                    if since and int(post.get("taken_at") or since) < since:
                        old += 1
                        if old >= ENOUGH_IN_A_ROW and self.section in BY_DATE:
                            return
                        continue
                    old = 0
                    yield post
                    if not pinned:
                        taken += 1
                    if limit and taken >= limit:
                        return
            extr.posts = posts

        def _reel_source(self, extr):
            """List reels, skipping ones the posts section already handled.

            The engine makes one extra request per reel, and most reels are
            also on the main grid, so this saves a lot of waiting.
            """
            done = ctx["codes"]
            if not done or not hasattr(extr.api, "user_reels"):
                return extr.posts

            def posts():
                for reel in extr.api.user_reels(extr.item):
                    code = reel["media"]["code"]
                    if code not in done:
                        yield from extr.api.media(code)
            return posts

        def _track_position(self, extr):
            if not ctx["remember"]:
                return
            advance = extr._update_cursor

            def update(cursor):
                # After a failed file, keep the earlier position, so that
                # continuing comes past that file again.
                if cursor and not ctx["file_failed"]:
                    ctx["progress"].save(ctx["place"], cursor, ctx["seen"])
                return advance(cursor)
            extr._update_cursor = update

        # -- reacting to what the engine does ----------------------------

        def handle_directory(self, kwdict):
            if self.section == "me":
                ctx["me"] = kwdict.get("username") or ""
                self._report_user({"user": kwdict})
                return
            self._check_known()
            super().handle_directory(kwdict)

            self.post_files = self.post_new = 0
            self.post_pinned = self.section in BY_DATE and \
                bool(kwdict.get("pinned"))
            self.captioned = not ctx["captions"] or \
                self.section not in (*LISTS, "single")
            ctx["seen"] += 1
            code = kwdict.get("post_shortcode")
            if self.section == "posts" and code:
                ctx["codes"].add(code)

            self._report_user(kwdict)
            if self.section != "avatar":
                emit("post", code=code or "", url=kwdict.get("post_url") or "",
                     caption=kwdict.get("description") or "")

        def handle_url(self, url, kwdict):
            before = self.post_files
            super().handle_url(url, kwdict)
            if self.post_files > before:
                self.failed_in_a_row = 0
                return
            ctx["file_failed"] = True
            self.failed_in_a_row += 1
            if self.failed_in_a_row >= TOO_MANY_FAILURES:
                ctx["gave_up"] = True
                raise exception.StopExtraction()

        def _check_known(self):
            """In 'only what's new' mode, stop once nothing is new any more."""
            if not self.post_files or self.post_pinned:
                return
            self.known_in_a_row = \
                0 if self.post_new else self.known_in_a_row + 1
            if ctx["only_new"] and self.section != "tagged" and \
                    self.known_in_a_row >= ENOUGH_IN_A_ROW:
                raise exception.StopExtraction()

        def _report_user(self, kwdict):
            user = kwdict.get("user") or {
                "username": kwdict.get("username"),
                "full_name": kwdict.get("fullname")}
            if ctx["user_sent"] or not isinstance(user, dict) or \
                    not user.get("username"):
                return
            ctx["user_sent"] = True
            emit("user", username=user["username"],
                 name=user.get("full_name") or "",
                 posts=user.get("media_count") or user.get("count_media") or 0,
                 followers=user.get("follower_count") or
                 user.get("count_followed") or 0,
                 private=bool(user.get("is_private")))

        def file_ready(self, path, new):
            kwdict = self.pathfmt.kwdict
            self.post_files += 1
            self.post_new += new
            path = clean_path(path)
            if self.section == "avatar":
                self._write_bio(path, kwdict.get("user") or {})
            elif not self.captioned:
                self.captioned = True
                self._write_caption(kwdict)
            video = bool(kwdict.get("video_url")) and \
                os.path.splitext(path)[1].lower() not in (".jpg", ".webp", ".png")
            emit("file", path=path, new=bool(new), video=video,
                 seconds=kwdict.get("duration") or 0,
                 url=kwdict.get("post_url") or "")

        # -- text files --------------------------------------------------

        def _write_caption(self, kwdict):
            name = f"{local_day(kwdict.get('post_date'))}_" \
                   f"{kwdict.get('post_shortcode')}.txt"
            if self.section in FROM_OTHERS:
                name = f"{kwdict.get('username')}_{name}"
            path = os.path.join(self.pathfmt.realdirectory, name)
            lines = [kwdict.get("description") or "(no caption)", "",
                     f"Link: {kwdict.get('post_url')}",
                     f"By: @{kwdict.get('username')}",
                     f"Posted: {local_time(kwdict.get('post_date'))}"]
            if kwdict.get("location_name"):
                lines.append(f"Location: {kwdict['location_name']}")
            people = [u["username"] for u in kwdict.get("tagged_users") or ()
                      if u.get("username")]
            if people:
                lines.append("Tagged: " + ", ".join("@" + p for p in people))
            write_text(path, lines)

        def _write_bio(self, picture, user):
            links = [link.get("url") for link in user.get("bio_links") or ()
                     if isinstance(link, dict) and link.get("url")]
            if not links and user.get("external_url"):
                links = [user["external_url"]]
            lines = [f"@{user.get('username')}", user.get("full_name") or "",
                     "", user.get("biography") or "", ""]
            lines += [f"Link: {link}" for link in links]
            for label, key in (("Posts", "media_count"),
                               ("Followers", "follower_count"),
                               ("Following", "following_count")):
                if user.get(key) is not None:
                    lines.append(f"{label}: {user[key]:,}")
            lines.append(f"Saved: {datetime.now():%Y-%m-%d %H:%M}")
            write_text(os.path.join(self.pathfmt.realdirectory, "Bio.txt"),
                       lines, replace=True)

    return SheetJob


def closed_to(user, my_id):
    """Whether a profile is private and the account ``my_id`` can't see it."""
    if not user.get("is_private") or \
            str(user.get("id") or user.get("pk")) == my_id:
        return False
    friendship = user.get("friendship_status") or {}
    return not (friendship.get("following", True) and
                user.get("followed_by_viewer", True))


def account_id(cookies):
    """The number of the signed-in account, or "" if there is none."""
    number = cookies.get("ds_user_id") or \
        cookies.get("sessionid", "").replace(":", "%3A").partition("%3A")[0]
    return number if number.isdecimal() else ""


def clean_path(path):
    """Drop the long-path prefix the engine adds on Windows."""
    return path[4:] if path.startswith("\\\\?\\") else path


def _local(date):
    try:
        return datetime.fromtimestamp(
            (date - datetime(1970, 1, 1)).total_seconds())
    except (TypeError, ValueError, OSError):
        return None


def local_day(date):
    date = _local(date)
    return date.strftime("%Y-%m-%d") if date else "undated"


def local_time(date):
    date = _local(date)
    return date.strftime("%Y-%m-%d %H:%M") if date else "unknown"


def write_text(path, lines, replace=False):
    if not replace and os.path.exists(path):
        return
    try:
        with open(path, "w", encoding="utf-8-sig", newline="\r\n") as fp:
            fp.write("\n".join(lines).strip() + "\n")
    except OSError as exc:
        emit("log", level="warning", text=f"Couldn't save {path}: {exc}")


class LogHandler(logging.Handler):
    """Forward the engine's messages; the window keeps them for its log view."""

    def emit(self, record):
        try:
            text = record.getMessage()
        except Exception:
            text = str(record.msg)
        if text.endswith(" posts are private"):
            return      # also said of your own account; we check it ourselves
        if record.levelno >= logging.ERROR:
            CONTEXT["last_error"] = text
        emit("log", level=record.levelname.lower(),
             text=f"{record.name}: {text}")


CONTEXT = {}


def configure(spec, section):
    from gallery_dl import config

    config.clear()
    config.set(("cache",), "file", str(paths.data_dir() / "engine-cache.sqlite3"))
    config.set(("downloader",), "progress", 0.0)

    opt = ("extractor", "instagram")
    folder = "{target|username|user[username]}"
    day = "{post_date:Olocal/%Y-%m-%d}_{post_shortcode}"
    if section in FROM_OTHERS:
        day = "{username}_" + day
    moment = "{date:Olocal/%Y-%m-%d_%H-%M-%S}_{shortcode}.{extension}"

    values = {
        "base-directory": spec["folder"],
        "cookies": spec["cookies"] or None,
        "user-cache": "memory",
        "warn-images": False,
        "warn-videos": False,
        "path-restrict": "windows",
        "path-strip": "windows",
        "directory": {
            "type == 'story'": [folder, "Stories"],
            "type == 'highlight'": [folder, "Highlights",
                                    "{highlight_title|post_id}"],
            "subcategory == 'tagged'": [folder, "Tagged"],
            "subcategory == 'reposts'": [folder, "Reposts"],
            "subcategory == 'saved'": [folder, "Saved"],
            "subcategory == 'collection'": [folder, "Saved",
                                            "{collection}"],
            "subcategory == 'avatar'": [folder, "Profile picture"],
            "type == 'reel'": [folder, "Reels"],
            "": [folder, "Posts"],
        },
        "filename": {
            "type in ('story', 'highlight')": moment,
            "subcategory == 'avatar'":
                "{target|username}_{media_id}.{extension}",
            "count > 1": day + "_{num:>02}.{extension}",
            "": day + ".{extension}",
        },
        "postprocessors": [{"name": "mtime"}],
        "videos": True if spec["best_video"] else "merged",
    }
    values["keywords"] = {"collection": spec["name"]}
    if spec["username"]:
        values["keywords"]["target"] = spec["username"]
    if section != "avatar":
        if not spec["videos"]:
            values["videos"] = False
        elif not spec["photos"]:
            values["file-filter"] = "video_url"
    for key, value in values.items():
        config.set(opt, key, value)

    ytdl = {"forward-cookies": False, "progress": 0.0}
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        ytdl["raw-options"] = {"ffmpeg_location": ffmpeg}
    else:
        config.set(opt, "videos", values["videos"] and "merged")
    for key, value in ytdl.items():
        config.set(("downloader", "ytdl"), key, value)


def find_ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def root_cause(errors):
    """The error that explains a failure best.

    While looking up a profile, the engine turns every failure into "not
    found", so a refused request just before that is the real reason.
    """
    if not errors:
        return None
    last = errors[-1]
    if len(errors) > 1 and hasattr(errors[-2], "status") and \
            isinstance(last, (NameError, LookupError)) or \
            last.__class__.__name__ == "NotFoundError" and len(errors) > 1:
        return errors[-2]
    return last


def run_section(url, section, spec, cursor=None):
    """Download one section. Returns an error code, or None if it went well."""
    from gallery_dl import config

    configure(spec, section)
    if cursor:
        config.set(("extractor", "instagram"), "cursor", cursor)
    CONTEXT.update(section=section, excs=[], last_error="", private=False,
                   file_failed=False, gave_up=False)

    try:
        status = CONTEXT["job"](url).run()
    except Exception as exc:
        CONTEXT["excs"].append(exc)
        CONTEXT["last_error"] = f"{exc.__class__.__name__}: {exc}"
        status = 1

    if CONTEXT["private"]:
        return "private"
    if not status:
        return None
    if CONTEXT["gave_up"]:
        # Trouble with the drive leaves an OSError behind, a bad connection
        # or a refusal by Instagram's file servers doesn't.
        disk = [e for e in CONTEXT["excs"] if type(e).__module__ == "builtins"
                and isinstance(e, OSError)]
        return "disk" if disk else "files"
    cause = root_cause(CONTEXT["excs"])
    if status == 4 and cause is None:
        return "some_files"   # single files failed, the rest is fine
    return classify(cause, CONTEXT["last_error"], section,
                    bool(spec["cookies"]))


def find_me(spec):
    """Look up the signed-in account's username. Returns an error code."""
    if not CONTEXT["my_id"]:
        return "expired" if spec["cookies"] else "login"
    CONTEXT["me"] = ""
    error = run_section(f"{ROOT}/id:{CONTEXT['my_id']}/info/", "me", spec)
    if error:
        return error
    if not CONTEXT["me"]:
        return "engine"
    spec["username"] = CONTEXT["me"]
    return None


def run_lists(spec):
    """Download a profile's sections, or one list such as saved posts."""
    if spec["mine"]:
        emit("section", name="me", resumed=False, seen=0)
        error = find_me(spec)
        if error:
            emit("problem", code=error, section="me",
                 detail=CONTEXT["last_error"])
            return error

    username = spec["username"]
    progress = Progress(spec)
    CONTEXT["progress"] = progress
    worst = None

    for section in spec["sections"]:
        url = spec["url"] if section == "collection" else \
            SECTION_URLS.get(section, spec["url"]).format(username)
        # Several collections can be on the go, each with its own position.
        place = url if section == "collection" else section
        CONTEXT["place"] = place
        saved = progress.get(place) if CONTEXT["remember"] and \
            section in LISTS else None
        cursor = saved and saved["cursor"]
        CONTEXT["seen"] = saved["posts"] if saved else 0
        emit("section", name=section, resumed=bool(cursor),
             seen=CONTEXT["seen"])
        error = run_section(url, section, spec, cursor)

        if cursor and error is None:
            # The old part is done. Now pick up whatever was posted since.
            progress.clear(place)
            CONTEXT["only_new"] = True
            emit("section", name=section, resumed=False, newest=True, seen=0)
            error = run_section(url, section, spec)
            CONTEXT["only_new"] = spec["range"] == "new"

        if error in (None, "some_files"):
            if CONTEXT["remember"] and section in LISTS:
                progress.clear(place)
        if error:
            emit("problem", code=error, section=section,
                 detail=CONTEXT["last_error"])
            worst = error if worst in (None, "some_files") else worst
        if error in FATAL or error in ("private", "not_found",
                                       "not_found_anon"):
            break
    return worst


def run_job(spec):
    from gallery_dl import output, version

    logging.setLoggerClass(output.Logger)
    root = logging.getLogger()
    root.handlers[:] = [LogHandler()]
    root.setLevel(logging.DEBUG if spec.get("verbose") else logging.INFO)
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    CONTEXT.update(
        codes=set(), seen=0, user_sent=False, last_error="",
        my_id=account_id(spec["cookies"]),
        captions=spec["captions"],
        latest=spec["latest"] if spec["range"] == "latest" else 0,
        since=spec["since"] if spec["range"] == "since" else 0,
        only_new=spec["range"] == "new",
        # Only a full download has a position worth coming back to.
        remember=spec["range"] == "all",
    )
    CONTEXT["job"] = build_job_class(CONTEXT)
    emit("engine", version=version.__version__)

    if spec["sections"]:
        error = run_lists(spec)
    else:
        emit("section", name="single", resumed=False, seen=0)
        error = run_section(spec["url"], "single", spec)
        if error:
            emit("problem", code=error, section="single",
                 detail=CONTEXT["last_error"])
    emit("done", error=error)


def firefox_cookies():
    """Read the Instagram sign-in from this user's own Firefox profile."""
    from gallery_dl import cookies
    try:
        found = cookies.load_cookies(
            ("firefox", None, None, None, ".instagram.com"))
        emit("cookies", cookies={c.name: c.value for c in found})
    except Exception as exc:
        emit("cookies", cookies={}, error=f"{exc.__class__.__name__}: {exc}")


def update_engine():
    try:
        emit("updated", packages=engine.update(), error="")
    except (engine.UpdateError, OSError) as exc:
        emit("updated", packages={}, error=str(exc))


def main(task="download"):
    global _out
    # Keep a private handle to the pipe, so stray prints from a library
    # can't end up in the middle of the event stream. In a windowed .exe
    # Python sets up no stdin, stdout or stderr at all, but the pipes from
    # the window are still there as files 0 and 1.
    _out = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stderr

    if task == "update":
        return update_engine()
    engine.activate()
    if task == "firefox":
        return firefox_cookies()
    with os.fdopen(os.dup(0), "rb") as pipe:
        run_job(json.loads(pipe.read().decode("utf-8")))
