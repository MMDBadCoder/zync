import fcntl
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

import requests

from .source import UTC, Problem, bounds, digest, events, mask_words, origin

HOME = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "zync"
DEFAULT = dict(
    url="",
    user="",
    password="",
    selected=[],
    calendars={},
    client="",
    secret="",
    proxyEnabled=False,
    googleProxy="",
    refresh="",
    target="",
    zone="Asia/Tehran",
    past=7,
    future=30,
    interval=15,
    days=list(range(7)),
    start="00:00",
    stop="00:00",
    enabled=False,
    title=True,
    description=False,
    location=False,
    link=False,
    organizer=False,
    guests=False,
    skipDeclined=False,
    allDay=True,
    availability=True,
    private="busy",
    prefix="",
    exclude="",
    reminder=-1,
    remove=False,
    words=[],
)
API = "https://www.googleapis.com/calendar/v3/calendars"
TOKEN = "https://oauth2.googleapis.com/token"


def init():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    HOME.chmod(0o700)
    db = sqlite3.connect(HOME / "state.db", isolation_level=None)
    db.executescript("""CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY,v TEXT);
    CREATE TABLE IF NOT EXISTS mapping(k TEXT PRIMARY KEY,id TEXT,etag TEXT,hash TEXT);
    CREATE TABLE IF NOT EXISTS history(at INTEGER, message TEXT);""")
    return db


@contextmanager
def locked():
    with closing(init()) as db, open(HOME / "operation", "a") as fd:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Problem("Another operation is running. Try again shortly.")
        yield db


def load(db):
    row = db.execute("select v from state where k='config'").fetchone()
    return DEFAULT | (json.loads(row[0]) if row else {})


def save(db, c):
    db.execute("insert or replace into state values('config',?)", (json.dumps(c),))


def validate(c):
    for k, v in DEFAULT.items():
        if type(c[k]) != type(v):
            raise Problem("Invalid setting " + k)
    for k, low, high in [
        ("interval", 1, 1440),
        ("past", 0, 365),
        ("future", 0, 730),
        ("reminder", -1, 40320),
    ]:
        if not low <= c[k] <= high:
            raise Problem(f"{k} must be between {low} and {high}.")
    if (
        c["private"] not in ["busy", "skip", "copy"]
        or not c["days"]
        or not all(type(d) == int and d in range(7) for d in c["days"])
    ):
        raise Problem("Select valid privacy settings and weekdays.")
    try:
        ZoneInfo(c["zone"])
        for key in ["start", "stop"]:
            if datetime.strptime(c[key], "%H:%M").strftime("%H:%M") != c[key]:
                raise ValueError
    except (ValueError, KeyError):
        raise Problem("Check time zone and schedule hours.")
    if len(c["words"]) > 256 or any(
        not isinstance(w, str) or not w.strip() or len(w) > 128 or "\n" in w
        for w in c["words"]
    ):
        raise Problem("Use up to 256 words or phrases, each up to 128 characters.")
    c["words"] = list({w.strip().casefold(): w.strip() for w in c["words"]}.values())
    google_proxies(c)
    c["url"] = c["url"].strip().rstrip("/")
    if c["url"]:
        origin(c["url"])
        if urlsplit(c["url"]).path:
            raise Problem("Remove the path from the server URL.")
    if any(x not in c["calendars"] for x in c["selected"]):
        raise Problem("Discover calendars again.")
    if c["enabled"] and not (c["target"] and c["selected"]):
        raise Problem("Connect both calendars before enabling the schedule.")


def scheduled(c, now):
    local = now.astimezone(ZoneInfo(c["zone"]))
    a, b = c["start"], c["stop"]
    t = local.strftime("%H:%M")
    day = local.weekday()
    if a > b and t < b:
        day = (day - 1) % 7
    return (
        c["enabled"]
        and day in c["days"]
        and (a == b or (a <= t < b if a < b else t >= a or t < b))
    )


def google_proxies(c):
    value = c["googleProxy"]
    if not value and not c["proxyEnabled"]:
        return {}
    try:
        p = urlsplit(value)
        if (
            p.scheme not in ("socks5", "socks5h")
            or not p.hostname
            or not p.port
            or p.path
            or p.query
            or p.fragment
            or any(ch.isspace() or ord(ch) < 32 or ch in "?#\\" for ch in value)
            or (
                "@" in p.netloc
                and (not p.username or not p.password or p.netloc.count("@") != 1)
            )
        ):
            raise ValueError
    except ValueError:
        raise Problem(
            "Use socks5://host:port or socks5://user:password@host:port."
        ) from None
    # Resolve Google names at the proxy. This mapping never reaches CalDAV.
    return {"https": "socks5h://" + p.netloc} if c["proxyEnabled"] else {}


def google_request(c, method, url, **kwargs):
    proxies = google_proxies(c)
    try:
        return requests.request(
            method, url, proxies=proxies, allow_redirects=False, **kwargs
        )
    except requests.RequestException:
        if proxies:
            raise Problem(
                "Google connection through SOCKS5 failed. Check the proxy, credentials and TLS settings."
            ) from None
        raise


def token(c, **fields):
    r = google_request(
        c,
        "POST",
        TOKEN,
        data=dict(client_id=c["client"], client_secret=c["secret"], **fields),
        timeout=25,
    )
    if r.status_code != 200:
        raise Problem(
            f"Google authorization failed ({r.status_code}). Reconnect Google."
        )
    return r.json()


_RATE = {"rateLimitExceeded", "userRateLimitExceeded", "RATE_LIMIT_EXCEEDED"}
_API_OFF = "Enable Google Calendar API in the Google Cloud project that owns the Desktop OAuth client. Wait a few minutes and retry."
_SCOPE = "Reconnect Google with the same account and grant access to calendars created by this app."
_ACCESS = "Check access to the Zync calendar and any Google Workspace restrictions. Reconnect with the original account."
_HINTS = {
    "SERVICE_DISABLED": _API_OFF,
    "accessNotConfigured": _API_OFF,
    "ACCESS_TOKEN_SCOPE_INSUFFICIENT": _SCOPE,
    "insufficientPermissions": _SCOPE,
    "domainPolicy": "Ask your Workspace administrator to check Calendar API and OAuth app access.",
    "forbiddenForNonOrganizer": "Google requires organizer permission. Review the affected copy in the Zync calendar.",
    "quotaExceeded": "Calendar usage limit reached. Pause scheduled sync and wait before trying again.",
    "dailyLimitExceeded": "Daily quota reached. Review Google Calendar API quotas in Google Cloud.",
    "forbidden": _ACCESS,
    **{
        r: "Requests are being throttled. Wait before retrying and increase the sync interval."
        for r in _RATE
    },
}


def google_reason(response):
    # Provider messages and metadata can contain account and project identifiers.
    try:
        payload = response.json()
    except ValueError:
        return None
    error = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(error, dict):
        return None
    for field in ("details", "errors"):
        entries = error.get(field)
        if isinstance(entries, list):
            for entry in entries:
                reason = entry.get("reason") if isinstance(entry, dict) else None
                if isinstance(reason, str) and reason in _HINTS:
                    return reason
    return None


def google_failure(status, method, path, reason):
    if not path:
        action = "create calendar"
    elif path.endswith("/events"):
        action = "list events" if method == "GET" else "create event"
    else:
        action = {
            "GET": "open calendar",
            "PATCH": "update event",
            "DELETE": "remove event",
        }.get(method, "calendar request")
    hint = _HINTS.get(reason) or {
        401: "Reconnect Google with the original account.",
        403: "Check Google Calendar API enablement in the OAuth client project, calendar access and Workspace policy.",
        404: "Check whether the Zync calendar or event still exists.",
        409: "Review the existing event and run a dry run before retrying.",
        412: "The Google event changed during sync. Run a dry run to review conflicts.",
        429: _HINTS["rateLimitExceeded"],
    }.get(status, "Check sync history and retry with a dry run.")
    detail = f", {reason}" if reason else ""
    return Problem(
        f"Google Calendar could not {action} (HTTP {status}{detail}). {hint}"
    )


def google(c, access, method, path="", body=None, params=None, etag=None):
    headers = {"Authorization": "Bearer " + access}
    if etag:
        headers["If-Match"] = etag
    for attempt in range(4):
        r = google_request(
            c,
            method,
            API + path,
            headers=headers,
            json=body,
            params=params,
            timeout=30,
        )
        if r.status_code == 204:
            return {}
        if r.status_code in (200, 201):
            return r.json()
        reason = google_reason(r)
        transient = r.status_code in (403, 429) and (
            reason in _RATE or (r.status_code == 429 and reason is None)
        )
        if transient and attempt < 3:
            delay = 2**attempt + secrets.randbelow(1000) / 1000
            after = r.headers.get("Retry-After")
            if after is not None:
                if not after.isdecimal() or len(after) > 2 or int(after) > 10:
                    raise google_failure(r.status_code, method, path, reason)
                delay = max(delay, int(after))
            time.sleep(delay)
            continue
        raise google_failure(r.status_code, method, path, reason)


def in_window(item, lo, hi):
    t = item.get("start", {})
    if "date" in t:
        return lo.date() <= date.fromisoformat(t["date"]) < hi.date()
    return "dateTime" in t and lo <= datetime.fromisoformat(t["dateTime"]) < hi


def managed_events(c):
    access = token(c, grant_type="refresh_token", refresh_token=c["refresh"])[
        "access_token"
    ]
    path = "/" + quote(c["target"], safe="") + "/events"
    scope = digest(c["target"], c["user"], c["url"])
    current = {}
    params = dict(maxResults=2500, privateExtendedProperty="zyncScope=" + scope)
    while True:
        page = google(c, access, "GET", path, params=params)
        for item in page["items"]:
            meta = item.get("extendedProperties", {}).get("private", {})
            if meta.get("zyncScope") != scope or not meta.get("zyncKey"):
                continue
            k = meta["zyncKey"]
            if k in current:
                raise Problem("Duplicate managed IDs. Review the Google calendar.")
            current[k] = item
        if not page.get("nextPageToken"):
            break
        params["pageToken"] = page["nextPageToken"]
    return access, path, scope, current


def cleanup(db, c, expected=None):
    """Preview or apply the same reviewed set, rechecking Google on confirmation."""
    if not c["target"] or not c["user"] or not c["url"]:
        raise Problem("Connect both accounts before cleanup.")
    lo, hi = bounds(c, datetime.now(UTC))
    access, path, scope, current = managed_events(c)
    candidates = []
    details = []
    skipped = 0
    for key, item in sorted(current.items()):
        if not in_window(item, lo, hi):
            continue
        mk = digest(scope, key)
        row = db.execute("select id,etag,hash from mapping where k=?", (mk,)).fetchone()
        if (
            not row
            or not row[1]
            or row[0] != item.get("id")
            or row[1] != item.get("etag")
            or row[2] != item["extendedProperties"]["private"].get("zyncHash")
            or item.get("attendees")
            or item.get("recurrence")
            or item.get("recurringEventId")
        ):
            skipped += 1
            continue
        candidates.append((mk, row[0], row[1]))
        if expected is None:
            start = item["start"]
            when = (
                start["date"] + " · All day"
                if "date" in start
                else datetime.fromisoformat(start["dateTime"])
                .astimezone(lo.tzinfo)
                .strftime("%Y-%m-%d %H:%M")
            )
            title = (
                mask_words(item.get("summary") or "Busy", c["words"])
                if c["title"]
                else "Busy"
            )
            details.append(when + " · " + title)
    fingerprint = digest(
        scope, lo.isoformat(), hi.isoformat(), c["zone"], c["enabled"], candidates
    )
    if expected is None:
        return fingerprint, dict(
            count=len(candidates),
            details=sorted(details),
            skipped=skipped,
            first=lo.date().isoformat(),
            last=(hi.date() - timedelta(days=1)).isoformat(),
            zone=c["zone"],
            scheduled=c["enabled"],
        )
    if not candidates or fingerprint != expected:
        raise Problem("The window, schedule or copies changed. Preview cleanup again.")
    # Pause before the first write, including when a later deletion fails.
    c["enabled"] = False
    save(db, c)
    removed = 0
    try:
        for mk, eid, etag in candidates:
            google(
                c,
                access,
                "DELETE",
                path + "/" + eid,
                params={"sendUpdates": "none"},
                etag=etag,
            )
            db.execute("delete from mapping where k=?", (mk,))
            removed += 1
    finally:
        message = f"Cleanup · {removed} of {len(candidates)} copies deleted. Automatic sync is off."
        record(db, message)
    return message


def record(db, msg):
    db.execute("insert into history values(?,?)", (int(time.time()), msg))
    db.execute(
        "delete from history where rowid not in (select rowid from history order by rowid desc limit 200)"
    )


def sync(db, c, dry=False):
    if not c["target"]:
        raise Problem("Connect Google first.")
    lo, hi = bounds(c, datetime.now(UTC))
    desired = events(c, lo, hi)
    access, path, scope, current = managed_events(c)
    counts = dict(created=0, updated=0, unchanged=0, conflicts=0, removed=0)
    actions = []
    selected = {digest(u) for u in c["selected"]}
    for key in sorted(set(desired) | set(current)):
        if key[:64] not in selected:
            continue
        obj = current.get(key)
        body = desired.get(key)
        mk = digest(scope, key)
        row = db.execute("select id,etag,hash from mapping where k=?", (mk,)).fetchone()
        if obj:
            if (
                not row
                or row[0] != obj["id"]
                or not obj.get("etag")
                or (row[1] and row[1] != obj["etag"])
                or obj["extendedProperties"]["private"].get("zyncHash") != row[2]
                or obj.get("recurringEventId")
                or obj.get("attendees")
                or obj.get("recurrence")
            ):
                counts["conflicts"] += 1
                continue
            if not row[1]:
                if obj["extendedProperties"]["private"].get("zyncHash") == row[2]:
                    if not dry:
                        db.execute(
                            "update mapping set etag=? where k=?", (obj["etag"], mk)
                        )
                counts["conflicts"] += 1
                continue
            if not body:
                if not c["remove"] or not in_window(obj, lo, hi):
                    continue
                op = "removed"
            elif digest(body) == row[2]:
                counts["unchanged"] += 1
                continue
            else:
                op = "updated"
        elif row and row[1]:
            counts["conflicts"] += 1
            continue
        else:
            op = "created"
        counts[op] += 1
        actions.append((op, key, mk, row, obj, body))
    n = counts["removed"]
    if n and (n > 5 or not desired or n * 4 > len(desired) + n):
        raise Problem(
            f"Safety stop for {n} deletions. Disable removal or review source filters."
        )
    if not dry:
        for op, key, mk, row, obj, body in actions:
            eid = row[0] if row else secrets.token_hex(16)
            dest = path + "/" + eid
            opts = {"sendUpdates": "none"}
            if op == "removed":
                google(c, access, "DELETE", dest, params=opts, etag=obj["etag"])
                db.execute("delete from mapping where k=?", (mk,))
                continue
            h = digest(body)
            payload = body | dict(
                extendedProperties={
                    "private": dict(zyncKey=key, zyncScope=scope, zyncHash=h)
                }
            )
            if op == "created":
                db.execute(
                    "insert or replace into mapping values(?,?,NULL,?)", (mk, eid, h)
                )
                out = google(c, access, "POST", path, payload | {"id": eid}, opts)
            else:
                out = google(c, access, "PATCH", dest, payload, opts, obj["etag"])
            db.execute(
                "insert or replace into mapping values(?,?,?,?)",
                (mk, eid, out["etag"], h),
            )
    return ("Preview · " if dry else "Sync · ") + ", ".join(
        f"{v} {k}" for k, v in counts.items()
    )


def run(db, c, dry=False):
    msg = "Sync interrupted. Retry to reconcile partial changes."
    try:
        msg = sync(db, c, dry)
        return msg
    except Problem as ex:
        msg = str(ex)
        raise
    finally:
        record(db, msg)


def worker_active():
    try:
        with (HOME / "worker").open("r") as fd:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except FileNotFoundError:
        pass
    return False
