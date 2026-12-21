import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urljoin, urlsplit
from zoneinfo import ZoneInfo

import requests
from defusedxml.ElementTree import fromstring
from icalendar import Calendar

UTC = timezone.utc
D = "{DAV:}"
C = "{urn:ietf:params:xml:ns:caldav}"
NS = 'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"'


class Problem(Exception):
    pass


def digest(*values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def origin(url):
    try:
        p = urlsplit(url)
        if (
            p.scheme == "https"
            and p.hostname
            and p.username is None
            and not p.query
            and not p.fragment
            and not re.search(r"[\s\\\x00-\x1f]", url)
        ):
            return p.hostname, p.port or 443
    except ValueError:
        pass
    raise Problem("Use an HTTPS Zimbra origin without a webmail path.")


def dav(c, url, method, xml):
    if origin(url) != origin(c["url"]) or not urlsplit(url).path.startswith("/dav/"):
        raise Problem("Blocked a calendar outside the Zimbra DAV server.")
    with requests.request(
        method,
        url,
        auth=(c["user"], c["password"]),
        headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
        data=xml.encode(),
        timeout=(8, 45),
        allow_redirects=False,
        stream=True,
    ) as r:
        if r.status_code != 207:
            raise Problem(
                f"Zimbra returned HTTP {r.status_code}. Check the server, credentials and calendar access."
            )
        buf = bytearray()
        for chunk in r.iter_content(65536):
            buf.extend(chunk)
            if len(buf) > 32 * 1024 * 1024:
                raise Problem("Response too large. Reduce the sync window.")
    root = fromstring(bytes(buf))
    if root.tag != D + "multistatus":
        raise Problem("Unexpected Zimbra response.")
    for item in root.findall(D + "response"):
        props = {}
        for part in item.findall(D + "propstat"):
            if " 200" in part.findtext(D + "status", ""):
                props.update({v.tag: v for v in part.findall(D + "prop/*")})
        yield item.findtext(D + "href"), props


def discover(c):
    home = c["url"] + "/dav/" + quote(c["user"], safe="@") + "/"
    xml = f"<d:propfind {NS}><d:prop><d:resourcetype/><d:displayname/><c:supported-calendar-component-set/></d:prop></d:propfind>"
    found = {}
    for href, p in dav(c, home, "PROPFIND", xml):
        if (
            not href
            or D + "resourcetype" not in p
            or p[D + "resourcetype"].find(C + "calendar") is None
        ):
            continue
        comps = p.get(C + "supported-calendar-component-set")
        if (
            comps is not None
            and len(comps)
            and not any(x.get("name") == "VEVENT" for x in comps)
        ):
            continue
        url = urljoin(home, href)
        if origin(url) != origin(home) or not urlsplit(url).path.startswith("/dav/"):
            continue
        name = p.get(D + "displayname")
        found[url] = (name.text if name is not None else None) or urlsplit(
            url
        ).path.rstrip("/").split("/")[-1]
    if not found:
        raise Problem("No accessible event calendars found.")
    return found


def bounds(c, now):
    day = now.astimezone(ZoneInfo(c["zone"])).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return day - timedelta(days=c["past"]), day + timedelta(days=c["future"] + 1)


def normalize(prop, zone):
    dt = prop.dt
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo(str(prop.params.get("TZID", zone))))
        return dt.astimezone(UTC)
    return dt


def stamp(dt):
    return {"dateTime" if isinstance(dt, datetime) else "date": dt.isoformat()}


def mask_words(text, words):
    """Match literal substrings, including overlaps, before replacing any characters."""
    if not words or not text:
        return text
    folded = text.casefold()
    # Case folding can expand a single character, for example ß into ss.
    indices = None
    if len(folded) != len(text):
        indices = [i for i, ch in enumerate(text) for _ in ch.casefold()]
    mask = bytearray(len(text))
    for word in words:
        needle = word.casefold()
        if not needle:
            continue
        pos = folded.find(needle)
        while pos != -1:
            stop = pos + len(needle)
            left, right = (
                (indices[pos], indices[stop - 1] + 1) if indices else (pos, stop)
            )
            mask[left:right] = b"1" * (right - left)
            pos = folded.find(needle, pos + 1)
    return "".join("*" if mask[i] else ch for i, ch in enumerate(text))


def convert(c, url, e, lo, hi):
    if e.errors or "RRULE" in e or "RDATE" in e or not e.get("UID"):
        raise Problem("Invalid or unexpanded event received. Sync stopped.")
    if str(e.get("STATUS", "")).upper() == "CANCELLED":
        return
    guests = e.get("ATTENDEE", [])
    if not isinstance(guests, list):
        guests = [guests]
    if c["skipDeclined"] and any(
        str(g).lower().removeprefix("mailto:") == c["user"].lower()
        and str(g.params.get("PARTSTAT", "")).upper() == "DECLINED"
        for g in guests
    ):
        return
    start = normalize(e["DTSTART"], c["zone"])
    timed = isinstance(start, datetime)
    end = (
        normalize(e["DTEND"], c["zone"])
        if "DTEND" in e
        else start
        + (e.decoded("DURATION") if "DURATION" in e else timedelta(days=int(not timed)))
    )
    if type(start) != type(end) or end < start:
        raise Problem("Invalid event dates.")
    if end == start:
        end += timedelta(minutes=1) if timed else timedelta(days=1)
    if not timed:
        if not c["allDay"]:
            return
        lo, hi = lo.date(), hi.date()
    if start >= hi or end <= lo:
        return
    rid = (
        normalize(e["RECURRENCE-ID"], c["zone"]).isoformat()
        if "RECURRENCE-ID" in e
        else ""
    )
    key = digest(url) + digest(c["user"], url, str(e["UID"]), rid)
    private = str(e.get("CLASS", "PUBLIC")).upper() != "PUBLIC"
    if private and c["private"] == "skip":
        return
    mask = private and c["private"] == "busy"

    def field(name):
        return str(e.get(name, "")) if not mask else ""

    title = field("SUMMARY") or "Busy"
    if c["exclude"] and c["exclude"].casefold() in title.casefold():
        return
    desc = field("DESCRIPTION") if c["description"] else ""
    if c["link"] and field("URL"):
        desc = (desc + "\n" + field("URL")).strip()
    if c["organizer"] and field("ORGANIZER"):
        desc = (desc + "\nOrganizer: " + field("ORGANIZER")).strip()
    if guests and c["guests"] and not mask:
        desc = (
            desc
            + "\nAttendees: "
            + ", ".join(str(g).removeprefix("mailto:") for g in guests)
        ).strip()
    reminders = {"useDefault": False, "overrides": []}
    if c["reminder"] >= 0:
        reminders["overrides"] = [{"method": "popup", "minutes": c["reminder"]}]
    body = dict(
        summary=c["prefix"] + (title if c["title"] else "Busy"),
        description=desc,
        location=field("LOCATION") if c["location"] else "",
        start=stamp(start),
        end=stamp(end),
        visibility="private",
        transparency="transparent"
        if c["availability"] and field("TRANSP").upper() == "TRANSPARENT"
        else "opaque",
        reminders=reminders,
    )
    for name in ("summary", "description", "location"):
        body[name] = mask_words(body[name], c["words"])
    return key, body


def events(c, lo, hi):
    if not c["selected"]:
        raise Problem("Select at least one source calendar.")
    a, b = [t.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ") for t in (lo, hi)]
    span = f'start="{a}" end="{b}"'
    xml = f'<c:calendar-query {NS}><d:prop><d:getetag/><c:calendar-data><c:expand {span}/></c:calendar-data></d:prop><c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT"><c:time-range {span}/></c:comp-filter></c:comp-filter></c:filter></c:calendar-query>'
    result = {}
    for url in c["selected"]:
        for _, p in dav(c, url, "REPORT", xml):
            data = p.get(C + "calendar-data")
            if data is None or not data.text:
                raise Problem("Incomplete CalDAV response. Sync stopped.")
            cal = Calendar.from_ical(data.text)
            if cal.errors or not cal.walk("VEVENT"):
                raise Problem("Incomplete calendar data.")
            for event in cal.walk("VEVENT"):
                pair = convert(c, url, event, lo, hi)
                if pair:
                    k, v = pair
                    if k in result and result[k] != v:
                        raise Problem("Conflicting recurring instances. Sync stopped.")
                    result[k] = v
    return result
