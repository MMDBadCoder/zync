from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit
from xml.etree.ElementTree import Element

import pytest
from icalendar import Calendar

from zync import engine as g
from zync import source as s
from zync import web as w

URL = "https://mail.example/dav/me/Calendar/"
C = g.DEFAULT | dict(
    zone="UTC",
    url="https://mail.example",
    user="me",
    password="test-password",
    calendars={URL: "Work"},
    selected=[URL],
)
NOW = datetime(2026, 3, 8, 12, tzinfo=UTC)


def ics(extra="", start="DTSTART:20260308T120000Z"):
    return f"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:one
{start}
SUMMARY:Meeting
DESCRIPTION:secret
LOCATION:Room
ATTENDEE:mailto:someone@example.org
{extra}
END:VEVENT
END:VCALENDAR""".replace("\n\n", "\n")


def convert(extra="", start="DTSTART:20260308T120000Z", **settings):
    c = C | settings
    return s.convert(
        c,
        URL,
        Calendar.from_ical(ics(extra, start)).walk("VEVENT")[0],
        *s.bounds(c, NOW),
    )


@pytest.mark.parametrize(
    "bad",
    [
        "http://mail",
        "https://me@mail",
        "https://mail?x=1",
        "https://mail#test",
        "https://mail:abc",
        "https://mail\\a",
        "https://mail\n",
    ],
)
def test_origin(bad):
    with pytest.raises(s.Problem):
        s.origin(bad)


@pytest.mark.parametrize(
    "field,value",
    [
        ("past", -1),
        ("future", 731),
        ("zone", "Fake/Zone"),
        ("days", []),
        ("days", [7]),
        ("days", [True]),
        ("enabled", True),
        ("start", "25:00"),
        ("stop", "3:00"),
        ("private", "x"),
        ("selected", ["x"]),
        ("interval", 0),
        ("interval", True),
        ("reminder", 40321),
        ("url", "https://mail/webmail"),
    ],
)
def test_config(field, value):
    with pytest.raises(s.Problem):
        g.validate(C | {field: value})


@pytest.mark.parametrize(
    "d,ok",
    [
        ("2026-03-09T22:00", True),
        ("2026-03-10T01:59", True),
        ("2026-03-10T02:00", False),
        ("2026-03-09T01:30", False),
        ("2026-03-10T23:00", False),
    ],
)
def test_overnight(d, ok):
    assert (
        g.scheduled(
            C | dict(days=[0], enabled=True, start="22:00", stop="02:00"),
            datetime.fromisoformat(d).replace(tzinfo=UTC),
        )
        == ok
    )


def test_dst():
    a, b = s.bounds(C | dict(zone="America/New_York", past=0, future=0), NOW)
    assert b.timestamp() - a.timestamp() == 23 * 3600
    assert (
        convert(start="DTSTART;TZID=America/New_York:20260308T120000")[1]["start"][
            "dateTime"
        ]
        == "2026-03-08T16:00:00+00:00"
    )


def test_floating():
    assert convert(start="DTSTART:20260308T120000", zone="Asia/Tehran")[1]["start"][
        "dateTime"
    ].endswith("08:30:00+00:00")


def test_all_day():
    start = "DTSTART;VALUE=DATE:20260308"
    assert convert(start=start)[1]["end"] == {"date": "2026-03-09"}
    assert convert(start=start, allDay=False) is None


def test_duration():
    assert "13:00:00" in convert("DURATION:PT1H")[1]["end"]["dateTime"]


def test_private():
    _, v = convert("CLASS:PRIVATE", description=True, location=True)
    assert v["summary"] == "Busy" and not v["description"] and not v["location"]
    assert convert("CLASS:CONFIDENTIAL", private="skip") is None


def test_fields():
    _, v = convert(
        "TRANSP:TRANSPARENT",
        title=False,
        prefix="A ",
        description=True,
        location=True,
        reminder=10,
    )
    assert (
        v["summary"] == "A Busy"
        and v["description"] == "secret"
        and v["location"] == "Room"
    )
    assert v["transparency"] == "transparent" and "attendees" not in v
    assert v["reminders"]["overrides"][0]["minutes"] == 10


def test_filters():
    assert convert("STATUS:CANCELLED") is None
    assert convert(exclude="meET") is None
    assert convert(start="DTSTART:20270308T120000Z") is None


def test_repeat_identity():
    rid = "RECURRENCE-ID:20260308T100000Z"
    assert convert(rid)[0] == convert(rid, start="DTSTART:20260308T140000Z")[0]
    assert convert(rid)[0] != convert("RECURRENCE-ID:20260309T100000Z")[0]


@pytest.mark.parametrize(
    "extra", ["RRULE:FREQ=DAILY", "RDATE:20260309T120000Z", "DTEND:20260308T110000Z"]
)
def test_bad_event(extra):
    with pytest.raises(s.Problem):
        convert(extra)


def test_report(monkeypatch):
    def dav(c, url, method, xml):
        assert method == "REPORT" and "c:expand" in xml
        data = Element(s.C + "calendar-data")
        data.text = ics()
        yield "x", {data.tag: data}

    monkeypatch.setattr(s, "dav", dav)
    assert len(s.events(C, *s.bounds(C, NOW))) == 1


def test_incomplete(monkeypatch):
    monkeypatch.setattr(s, "dav", lambda *a: [("x", {})])
    with pytest.raises(s.Problem):
        s.events(C, *s.bounds(C, NOW))


def test_discovery(monkeypatch):
    resource = Element("type")
    resource.append(Element(s.C + "calendar"))
    p = {s.D + "resourcetype": resource}
    monkeypatch.setattr(
        s,
        "dav",
        lambda *args: [
            (URL, p),
            ("https://elsewhere/dav/me", p),
            ("/other", p),
            ("x", {}),
        ],
    )
    assert s.discover(C) == {URL: "Calendar"}


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(g, "HOME", tmp_path / "state")
    db = g.init()
    yield db
    db.close()


@pytest.fixture
def scenario(db, monkeypatch):
    c = C | dict(target="dedicated", refresh="token")
    src = {
        s.digest(URL) + str(i): dict(
            summary="Test", start={"date": datetime.now(UTC).date().isoformat()}
        )
        for i in range(5)
    }
    remote = {"personal": {"id": "personal", "summary": "Mine"}}
    writes = []

    def google(c, access, method, path, body=None, params=None, etag=None):
        assert path.startswith("/dedicated/events")
        if method == "GET":
            return dict(items=list(remote.values()))
        writes.append(method)
        eid = body["id"] if method == "POST" else path.split("/")[-1]
        assert eid != "personal"
        if method != "POST":
            assert etag == remote[eid]["etag"]
        if method == "DELETE":
            return remote.pop(eid)
        remote[eid] = body | dict(id=eid, etag=str(len(writes)))
        return remote[eid]

    monkeypatch.setattr(g, "token", lambda *a, **k: dict(access_token="ok"))
    monkeypatch.setattr(g, "google", google)
    monkeypatch.setattr(g, "events", lambda *a: src)
    return lambda dry=False: g.run(db, c, dry), src, remote, writes, c


def test_dry(scenario, db):
    run, src, remote, writes, c = scenario
    assert "5 created" in run(True)
    assert not writes and not db.execute("select * from mapping").fetchall()


def test_repeat(scenario):
    run, src, remote, writes, c = scenario
    run()
    assert "5 unchanged" in run()
    next(iter(src.values()))["summary"] = "changed"
    assert "1 updated" in run() and writes == ["POST"] * 5 + ["PATCH"]


def test_conflicts(scenario):
    run, src, remote, writes, c = scenario
    run()
    list(remote.values())[1]["etag"] = "changed"
    remote.popitem()
    assert "2 conflicts" in run() and len(writes) == 5


def test_removal(scenario):
    run, src, remote, writes, c = scenario
    run()
    src.popitem()
    assert "0 removed" in run()
    c["remove"] = True
    assert "1 removed" in run() and writes[-1] == "DELETE"
    assert remote["personal"]["summary"] == "Mine"


def test_bulk_stop(scenario):
    run, src, remote, writes, c = scenario
    run()
    src.clear()
    c["remove"] = True
    with pytest.raises(s.Problem, match="Safety"):
        run()
    assert len(writes) == 5


def test_unselected(scenario):
    run, src, remote, writes, c = scenario
    run()
    c.update(remove=True, selected=["other"])
    src.clear()
    assert "0 removed" in run()


def test_lock(db):
    with g.locked(), pytest.raises(s.Problem):
        with g.locked():
            pass


def test_redaction():
    assert not set(w.public(C)) & {"password", "secret", "refresh"}
    with pytest.raises(s.Problem):
        w.edit(C.copy(), {"url": "https://different"})


@pytest.fixture
def client(db):
    app = w.app_for(8787)
    app.config["SERVER_NAME"] = "127.0.0.1:8787"
    return app.test_client()


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Zync": "bad"},
        {"X-Zync": "dashboard", "Origin": "https://other"},
        {"X-Zync": "dashboard", "Host": "other"},
    ],
)
def test_guard(client, headers):
    assert client.post("/api/state", headers=headers).status_code == 403


def test_api(client, monkeypatch):
    monkeypatch.setattr(w, "discover", lambda c: {URL: "Work"})
    r = client.post("/api/discover", json=C, headers={"X-Zync": "dashboard"})
    assert (
        r.status_code == 200
        and r.json["config"]["calendars"] == {URL: "Work"}
        and b"test-password" not in r.data
    )


def test_oauth(client, monkeypatch):
    r = client.post(
        "/api/connect",
        json=dict(client="example", secret="s"),
        headers={"X-Zync": "dashboard"},
    )
    query = parse_qs(urlsplit(r.json["redirect"]).query)
    assert query["code_challenge_method"] == ["S256"]
    monkeypatch.setattr(
        w, "token", lambda *a, **k: dict(refresh_token="secret", access_token="token")
    )
    monkeypatch.setattr(w, "google", lambda *a, **k: dict(id="new"))
    path = "/oauth?code=ok&state=" + query["state"][0]
    assert client.get(path).status_code == 302
    assert client.get(path).status_code == 400


def test_guest_copy():
    v = convert(guests=True)[1]
    assert "someone@example.org" in v["description"] and "attendees" not in v
    assert not convert("CLASS:PRIVATE", guests=True)[1]["description"]


def test_decline():
    assert not convert("ATTENDEE;PARTSTAT=DECLINED:mailto:me", skipDeclined=True)


def test_dav_response(monkeypatch):
    class Response:
        status_code = 207

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def iter_content(self, size):
            yield b'<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:response><d:href>/dav/me/Work/</d:href><d:propstat><d:prop><d:resourcetype><c:calendar/></d:resourcetype><d:displayname>Office</d:displayname></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat><d:propstat><d:prop><d:displayname/></d:prop><d:status>HTTP/1.1 404 Not Found</d:status></d:propstat></d:response></d:multistatus>'

    def request(method, url, **kw):
        assert not kw["allow_redirects"] and url == "https://mail.example/dav/me/"
        return Response()

    monkeypatch.setattr(s.requests, "request", request)
    assert s.discover(C) == {"https://mail.example/dav/me/Work/": "Office"}


def test_pending_insert(scenario, monkeypatch):
    run, src, remote, writes, c = scenario
    original = g.google

    def flaky(*args, **kwargs):
        result = original(*args, **kwargs)
        if args[2] == "POST":
            raise TimeoutError
        return result

    monkeypatch.setattr(g, "google", flaky)
    with pytest.raises(TimeoutError):
        run()
    monkeypatch.setattr(g, "google", original)
    run()
    assert len(remote) == 6 and "5 unchanged" in run()


def provider_response(status, body):
    import json

    response = g.requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()
    return response


@pytest.mark.parametrize(
    "reason,expected",
    [
        ("SERVICE_DISABLED", "Enable Google Calendar API"),
        ("accessNotConfigured", "Enable Google Calendar API"),
        ("ACCESS_TOKEN_SCOPE_INSUFFICIENT", "grant access"),
        ("insufficientPermissions", "grant access"),
        ("domainPolicy", "administrator"),
        ("quotaExceeded", "Pause scheduled"),
        ("forbiddenForNonOrganizer", "organizer permission"),
        ("forbidden", "original account"),
    ],
)
def test_google_access_error(monkeypatch, reason, expected):
    reply = provider_response(
        403,
        {
            "error": {
                "details": [{"reason": reason}],
                "errors": [{"reason": "forbidden"}],
                "message": "sensitive",
            }
        },
    )
    monkeypatch.setattr(g.requests, "request", lambda *a, **kw: reply)
    monkeypatch.setattr(g.time, "sleep", lambda delay: pytest.fail("unexpected retry"))
    with pytest.raises(s.Problem) as ex:
        g.google(C, "sensitive", "GET", "/sensitive/events")
    message = str(ex.value)
    assert (
        "list events" in message
        and expected in message
        and reason in message
        and "sensitive" not in message
    )


@pytest.mark.parametrize(
    "status,reason",
    [(403, "userRateLimitExceeded"), (403, "rateLimitExceeded"), (429, None)],
)
def test_google_throttle(monkeypatch, status, reason):
    error = provider_response(status, {"error": {"errors": [{"reason": reason}]}})
    replies = iter([error, error, provider_response(200, {"id": "ok"})])
    delays = []
    monkeypatch.setattr(g.requests, "request", lambda *a, **kw: next(replies))
    monkeypatch.setattr(g.time, "sleep", delays.append)
    assert g.google(C, "secret", "POST", "/target/events") == {"id": "ok"}
    assert len(delays) == 2 and 1 <= delays[0] < 2 <= delays[1] < 3


def test_google_retry_cap(monkeypatch):
    error = provider_response(
        403, {"error": {"errors": [{"reason": "rateLimitExceeded"}]}}
    )
    delays = []
    monkeypatch.setattr(g.requests, "request", lambda *a, **kw: error)
    monkeypatch.setattr(g.time, "sleep", delays.append)
    with pytest.raises(s.Problem, match="create calendar"):
        g.google(C, "secret", "POST")
    assert len(delays) == 3
    error.headers["Retry-After"] = "120"
    with pytest.raises(s.Problem):
        g.google(C, "secret", "POST")
    assert len(delays) == 3


@pytest.mark.parametrize(
    "payload",
    [None, {"error": "private"}, {"error": {"errors": [{"reason": "private"}]}}],
)
def test_google_unknown(monkeypatch, payload):
    monkeypatch.setattr(
        g.requests, "request", lambda *a, **kw: provider_response(403, payload)
    )
    with pytest.raises(s.Problem) as ex:
        g.google(C, "secret", "PATCH", "/private/events/private")
    assert "update event" in str(ex.value) and "private" not in str(ex.value)


@pytest.mark.parametrize(
    "text,words,result",
    [
        ("Top Secret case", ["secret"], "Top ****** case"),
        ("ababa", ["aba"], "*****"),
        ("Trade secret", ["trade sec", "secret"], "************"),
        ("پروژه امن", ["امن"], "پروژه ***"),
        ("Straße", ["STRASSE"], "******"),
        ("x.y xy", ["x.y"], "*** xy"),
        ("1+2", ["+"], "1*2"),
        ("🗓hi", ["🗓"], "*hi"),
        ("", [], ""),
    ],
)
def test_mask_words(text, words, result):
    assert s.mask_words(text, words) == result


def test_mask_before_sync():
    base = convert()
    key, body = convert(
        words=["meet", "secret", "room", "someone", "work"],
        guests=True,
        prefix="Work ",
        description=True,
        location=True,
    )
    assert key == base[0]
    assert body["summary"] == "**** ****ing"
    assert body["location"] == "****"
    assert body["description"] == "******\nAttendees: *******@example.org"


def test_dictionary(client, db):
    hdr = {"X-Zync": "dashboard"}
    assert client.post(
        "/api/words", headers=hdr, json={"words": [" finance ", "Finance"]}
    ).json["config"]["words"] == ["Finance"]
    assert client.post("/api/save", headers=hdr, json={"words": []}).json["config"][
        "words"
    ] == ["Finance"]
    for bad in [[" "], ["abc"] * 257, [1], "secret"]:
        assert (
            client.post("/api/words", headers=hdr, json={"words": bad}).status_code
            == 400
        )
    assert g.load(db)["words"] == ["Finance"]


def test_cleanup_window(db, scenario):
    run, src, remote, writes, c = scenario
    run()
    c.update(enabled=True, selected=[], words=["Test"])
    items = list(remote.values())[1:]
    items[0]["start"] = {"date": "2000-01-01"}
    items[1]["start"] = {"date": "2099-01-01"}
    items[2]["etag"] = "modified"
    items[3]["attendees"] = [{"email": "a@example.com"}]
    signature, plan = g.cleanup(db, c)
    assert len(plan["details"]) == 1 and plan["details"][0].endswith("****")
    assert plan["count"] == 1 and plan["skipped"] == 2 and "DELETE" not in writes
    assert "1 of 1" in g.cleanup(db, c, signature)
    assert "personal" in remote and len(remote) == 5 and not g.load(db)["enabled"]
    assert db.execute("select count(*) from mapping").fetchone()[0] == 4


def test_cleanup_changed(db, scenario):
    run, src, remote, writes, c = scenario
    run()
    signature, _ = g.cleanup(db, c)
    list(remote.values())[2]["etag"] = "new"
    with pytest.raises(s.Problem, match="changed"):
        g.cleanup(db, c, signature)
    assert "DELETE" not in writes


def test_cleanup_ticket(db, scenario, client):
    run, src, remote, writes, c = scenario
    run()
    g.save(db, c)

    def call(action, **values):
        return client.post(
            "/api/" + action, json=values, headers={"X-Zync": "dashboard"}
        )

    assert call("cleanup").status_code == 400
    plan = call("review").json["cleanup"]
    assert plan["count"] == 5 and "DELETE" not in writes
    assert call("cleanup", ticket=plan["ticket"]).status_code == 200
    assert call("cleanup", ticket=plan["ticket"]).status_code == 400
    assert list(remote) == ["personal"]
    assert "5 created" in run() and "5 unchanged" in run()


def test_cleanup_partial(db, scenario, monkeypatch):
    run, src, remote, writes, c = scenario
    run()
    c["enabled"] = True
    original = g.google

    def flaky(*args, **kwargs):
        if args[2] == "DELETE" and "DELETE" in writes:
            raise s.Problem("changed")
        return original(*args, **kwargs)

    monkeypatch.setattr(g, "google", flaky)
    signature, _ = g.cleanup(db, c)
    with pytest.raises(s.Problem):
        g.cleanup(db, c, signature)
    assert not g.load(db)["enabled"]
    assert g.cleanup(db, c)[1]["count"] == 4
    assert (
        "1 of 5"
        in db.execute("select message from history order by rowid desc").fetchone()[0]
    )


def test_cleanup_no_matching_metadata(db, scenario):
    run, src, remote, writes, c = scenario
    run()
    for obj in list(remote.values())[1:]:
        obj["extendedProperties"]["private"]["zyncHash"] = "wrong"
    assert g.cleanup(db, c)[1]["count"] == 0
    assert "5 conflicts" in run()


@pytest.mark.parametrize(
    "env,skip,expected",
    [
        ({}, False, False),
        ({"DISPLAY": ":1"}, False, True),
        ({"WAYLAND_DISPLAY": "wayland-0"}, False, True),
        ({"DISPLAY": ":1"}, True, False),
    ],
)
def test_browser(env, skip, expected, monkeypatch):
    from zync import cli

    for name in ("DISPLAY", "WAYLAND_DISPLAY", "INVOCATION_ID"):
        monkeypatch.delenv(name, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    calls = []
    monkeypatch.setattr(cli.subprocess, "Popen", lambda cmd, **kw: calls.append(cmd))
    cli.announce("http://127.0.0.1:8787/", skip)
    assert bool(calls) == expected


def test_no_key(client):
    assert client.get("/").status_code == 200
    assert (
        client.post(
            "/api/state",
            headers={"X-Zync": "dashboard", "Origin": "http://127.0.0.1:8787"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/state",
            headers={"X-Zync": "dashboard", "Origin": "https://example.com"},
        ).status_code
        == 403
    )


def test_worker_lock(db):
    import fcntl

    assert not g.worker_active()
    with (g.HOME / "worker").open("a") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert g.worker_active()
    assert not g.worker_active()


def test_worker_without_dashboard(db, monkeypatch):
    from zync import cli

    calls = []
    g.save(db, C | dict(enabled=True, target="demo"))
    monkeypatch.setattr(cli, "run", lambda db, c: calls.append(c["target"]))
    monkeypatch.setattr(
        cli.time, "sleep", lambda delay: (_ for _ in ()).throw(KeyboardInterrupt)
    )
    for _ in range(2):
        with pytest.raises(KeyboardInterrupt):
            cli.scheduler()
    assert calls == ["demo"]


def test_enable_installs_worker(tmp_path, monkeypatch):
    from zync import cli

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(cli.sys, "argv", ["zync", "enable"])
    calls = []
    monkeypatch.setattr(cli.subprocess, "run", lambda cmd, **kwargs: calls.append(cmd))
    monkeypatch.setattr(cli.subprocess, "call", lambda cmd, **kwargs: calls.append(cmd))
    before = cli.os.umask(0o077)
    try:
        cli.main()
    finally:
        cli.os.umask(before)
    assert (
        "zync.cli worker"
        in (tmp_path / ".config/systemd/user/zync.service").read_text()
    )
    assert calls == [
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "zync.service"],
        ["systemctl", "--user", "restart", "zync.service"],
    ]


def test_tehran_default_and_saved_timezone(db):
    config = g.load(db)
    assert config["zone"] == "Asia/Tehran"
    midnight, _ = s.bounds(
        config | {"past": 0}, datetime(2026, 1, 1, 21, tzinfo=UTC)
    )
    assert midnight.isoformat() == "2026-01-02T00:00:00+03:30"
    g.save(db, config | {"zone": "UTC"})
    assert g.load(db)["zone"] == "UTC"
