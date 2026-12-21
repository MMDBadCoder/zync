import socket
import threading
from datetime import timedelta

import pytest

from zync import engine as g
from zync import source as s
from zync import web as w

PROXY = "socks5://example:pass%40word@127.0.0.1:1080"
CFG = g.DEFAULT | dict(
    proxyEnabled=True, googleProxy=PROXY, url="https://mail.example", user="me"
)


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "http://proxy:8080",
        "socks4://proxy:1",
        "socks5://server",
        "socks5://:8080",
        "socks5://s:70000",
        "socks5://s:0",
        "socks5://s:80/path",
        "socks5://s:80?token",
        "socks5://me@s:1080",
        "socks5://s:1080#fragment",
        "socks5://s p:80",
    ],
)
def test_bad_proxy(bad):
    with pytest.raises(s.Problem):
        g.validate(CFG | dict(googleProxy=bad))


def test_secret():
    c = w.edit(CFG.copy(), {"googleProxy": ""})
    assert c["googleProxy"] == PROXY
    assert "googleProxy" not in w.public(c)
    assert w.public(c)["hasProxy"]
    assert not g.google_proxies(w.edit(c, {"proxyEnabled": False}))
    w.edit(c, {"forgetProxy": True})
    assert not c["googleProxy"] and not c["proxyEnabled"]


def test_route(monkeypatch):
    calls = []

    class Response:
        status_code = 200

        def json(self):
            return {}

    def capture(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return Response()

    monkeypatch.setattr(g.requests, "request", capture)
    for grant in ("refresh_token", "authorization_code"):
        g.token(CFG, grant_type=grant)
    for method in ("GET", "POST", "PATCH", "DELETE"):
        g.google(CFG, "access", method, "/id/events")
    assert len(calls) == 6
    for _, url, kw in calls:
        assert url.startswith((g.API, g.TOKEN))
        assert not kw["allow_redirects"]
        assert kw["proxies"] == {"https": PROXY.replace("socks5:", "socks5h:")}

    def direct(method, url, **kw):
        assert "proxies" not in kw and PROXY not in str(kw)
        raise s.Problem("direct")

    monkeypatch.setattr(s.requests, "request", direct)
    with pytest.raises(s.Problem, match="direct"):
        s.discover(CFG)


def test_real_socks_handshake():
    # A local SOCKS5 stub rejects CONNECT before any TLS traffic leaves the machine.
    seen = []
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        server.settimeout(4)

        def accept():
            conn, _ = server.accept()
            with conn, conn.makefile("rb") as stream:
                conn.settimeout(4)
                assert stream.read(3) == b"\x05\x01\x00"
                conn.sendall(b"\x05\x00")
                assert stream.read(4) == b"\x05\x01\x00\x03"
                seen.append(stream.read(stream.read(1)[0]))
                assert stream.read(2) == b"\x01\xbb"
                conn.sendall(b"\x05\x05\x00\x01" + bytes(6))

        for func in [lambda c: g.token(c), lambda c: g.google(c, "fake", "GET")]:
            t = threading.Thread(target=accept, daemon=True)
            t.start()
            with pytest.raises(s.Problem, match="SOCKS5") as err:
                func(
                    CFG
                    | dict(
                        googleProxy="socks5://127.0.0.1:" + str(server.getsockname()[1])
                    )
                )
            assert "127.0.0.1" not in str(err.value)
            t.join(5)
    assert seen == [b"oauth2.googleapis.com", b"www.googleapis.com"]


@pytest.mark.parametrize(
    "focus,first",
    [
        ("2026-03-20", "2026-03-14"),
        ("2026-03-21", "2026-03-21"),
        ("2026-01-01", "2025-12-27"),
    ],
)
def test_week(monkeypatch, tmp_path, focus, first):
    monkeypatch.setattr(g, "HOME", tmp_path / "state")
    with g.locked() as db:
        g.save(db, CFG | dict(zone="Asia/Tehran", past=0, future=0))
    captured = []

    def events(c, a, b):
        captured.append((a, b))
        return {}

    monkeypatch.setattr(w, "events", events)
    r = (
        w.app_for(8787, "key")
        .test_client()
        .post(
            "/api/preview",
            base_url="http://127.0.0.1:8787",
            headers={"X-Zync": "key"},
            json={"date": focus},
        )
    )
    assert r.json["week"] == first and PROXY not in r.text
    a, b = captured[0]
    assert a.isoformat() == first + "T00:00:00+03:30" and b - a == timedelta(days=7)
    assert r.json["config"]["past"] == r.json["config"]["future"] == 0
