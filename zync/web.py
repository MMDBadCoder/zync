import base64
import hashlib
import secrets
import time
from contextlib import closing
from datetime import date, timedelta
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import requests
from flask import Flask, redirect, request

from .engine import (
    DEFAULT,
    cleanup,
    google,
    init,
    load,
    locked,
    run,
    save,
    token,
    validate,
    worker_active,
)
from .source import Problem, datetime, discover, events


def public(c):
    return {
        k: v
        for k, v in c.items()
        if k not in ("password", "secret", "refresh", "googleProxy")
    } | {
        "hasProxy": bool(c["googleProxy"]),
        "hasPassword": bool(c["password"]),
        "hasSecret": bool(c["secret"]),
    }


def edit(c, data):
    old = c.copy()
    for k in DEFAULT.keys() - {"refresh", "target", "calendars", "words"}:
        if k in data and (k not in ("password", "secret", "googleProxy") or data[k]):
            c[k] = data[k]
    if data.get("forgetProxy") is True:
        c.update(googleProxy="", proxyEnabled=False)
    if c["url"].strip().rstrip("/") != old["url"] or c["user"] != old["user"]:
        if not data.get("password"):
            raise Problem("Re-enter the password for the new server or user.")
        c.update(calendars={}, selected=[], enabled=False)
    if c["client"] != old["client"] or c["secret"] != old["secret"]:
        if not data.get("secret"):
            raise Problem("Enter the new client secret.")
        c.update(refresh="", target="", enabled=False)
    validate(c)
    return c


def app_for(port):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 131072
    host = f"127.0.0.1:{port}"
    callback = "http://" + host + "/oauth"
    pending = {}
    reviews = {}

    @app.before_request
    def guard():
        if request.host != host:
            return "", 403
        if request.path.startswith("/api/"):
            if (
                request.headers.get("Origin", "http://" + host) != "http://" + host
                or request.headers.get("X-Zync") != "dashboard"
            ):
                return "", 403

    @app.after_request
    def protect(r):
        r.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                "X-Content-Type-Options": "nosniff",
            }
        )
        return r

    @app.errorhandler(Exception)
    def error(ex):
        msg = (
            str(ex)
            if isinstance(ex, Problem)
            else "Network or TLS error. Check connectivity and certificates."
            if isinstance(ex, requests.RequestException)
            else "Unexpected response or invalid input. Check settings and retry."
        )
        if request.path == "/oauth":
            return msg, 400, {"Content-Type": "text/plain"}
        return {"error": msg}, 400

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/oauth")
    def oauth():
        with locked() as db:
            c = load(db)
            state = pending.pop(request.args.get("state", ""), None)
            if (
                not state
                or time.time() > state[0]
                or state[2] != c["client"]
                or not request.args.get("code")
            ):
                raise Problem("Authorization expired or cancelled. Reconnect Google.")
            tokens = token(
                c,
                grant_type="authorization_code",
                code=request.args["code"],
                code_verifier=state[1],
                redirect_uri=callback,
            )
            if not tokens.get("refresh_token"):
                raise Problem("No offline token. Reauthorize Google.")
            access = tokens["access_token"]
            if c["target"]:
                google(c, access, "GET", "/" + quote(c["target"], safe=""))
            else:
                c["target"] = google(
                    c,
                    access,
                    "POST",
                    body={"summary": "Zync · Zimbra", "timeZone": c["zone"]},
                )["id"]
            c["refresh"] = tokens["refresh_token"]
            save(db, c)
        return redirect("/")

    @app.post("/api/<action>")
    def api(action):
        with closing(init()) if action in ("state", "preview") else locked() as db:
            c = load(db)
            extra = {}
            if action in ("save", "discover", "connect"):
                edit(c, request.get_json())
                if action == "discover":
                    if not all(c[x] for x in ("url", "user", "password")):
                        raise Problem("Fill in your Zimbra credentials.")
                    c["calendars"] = discover(c)
                    c["selected"] = [u for u in c["selected"] if u in c["calendars"]]
                    if not c["selected"]:
                        c["enabled"] = False
                    extra["message"] = (
                        f"Connected · {len(c['calendars'])} calendars found"
                    )
                if action == "connect":
                    if not c["client"] or not c["secret"]:
                        raise Problem("Enter Google Desktop OAuth credentials.")
                    state = secrets.token_urlsafe(32)
                    verifier = secrets.token_urlsafe(64)
                    challenge = (
                        base64.urlsafe_b64encode(
                            hashlib.sha256(verifier.encode()).digest()
                        )
                        .decode()
                        .rstrip("=")
                    )
                    pending.clear()
                    pending[state] = (time.time() + 600, verifier, c["client"])
                    extra["redirect"] = (
                        "https://accounts.google.com/o/oauth2/v2/auth?"
                        + urlencode(
                            dict(
                                client_id=c["client"],
                                redirect_uri=callback,
                                response_type="code",
                                scope="https://www.googleapis.com/auth/calendar.app.created",
                                access_type="offline",
                                prompt="consent",
                                state=state,
                                code_challenge=challenge,
                                code_challenge_method="S256",
                            )
                        )
                    )
                save(db, c)
            elif action == "words":
                c["words"] = request.get_json()["words"]
                validate(c)
                save(db, c)
                extra["message"] = (
                    "Secure words saved. Run a dry run to check pending updates."
                )
            elif action == "review":
                fingerprint, preview = cleanup(db, c)
                ticket = secrets.token_urlsafe(24)
                reviews.clear()
                reviews[ticket] = (time.monotonic() + 300, fingerprint)
                extra["cleanup"] = preview | {"ticket": ticket}
            elif action == "cleanup":
                review = reviews.pop(request.get_json().get("ticket"), None)
                if not review or time.monotonic() > review[0]:
                    raise Problem("Preview cleanup again before deleting copies.")
                extra["message"] = cleanup(db, c, review[1])
            elif action == "preview":
                zone = ZoneInfo(c["zone"])
                anchor = request.get_json().get("date")
                focus = (
                    date.fromisoformat(anchor) if anchor else datetime.now(zone).date()
                )
                saturday = focus - timedelta(days=(focus.weekday() - 5) % 7)
                lo = datetime.combine(saturday, datetime.min.time(), zone)
                extra["week"] = saturday.isoformat()
                extra["events"] = list(events(c, lo, lo + timedelta(days=7)).values())
            elif action in ("dry", "sync"):
                extra["message"] = run(db, c, action == "dry")
            elif action == "disconnect":
                pending.clear()
                c.update(refresh="", target="", enabled=False)
                save(db, c)
            elif action != "state":
                raise Problem("Unknown action.")
            return dict(
                config=public(c),
                worker=worker_active(),
                history=db.execute(
                    "select at,message from history order by rowid desc limit 50"
                ).fetchall(),
                **extra,
            )

    return app
