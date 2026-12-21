import argparse
import fcntl
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

from waitress import create_server

from .engine import (
    HOME,
    UTC,
    Problem,
    init,
    load,
    locked,
    run,
    scheduled,
    worker_active,
)
from .web import app_for


def scheduler():
    while True:
        try:
            with locked() as db:
                c = load(db)
                last = db.execute("select v from state where k='last'").fetchone()
                now = time.time()
                if scheduled(c, datetime.now(UTC)) and (
                    not last or now - float(last[0]) >= 60 * c["interval"]
                ):
                    db.execute("insert or replace into state values('last',?)", (now,))
                    run(db, c)
        except Exception as exc:
            print("Scheduler will retry:", type(exc).__name__, file=sys.stderr)
        time.sleep(20)


def announce(url, no_browser):
    print(url, flush=True)
    if no_browser or not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
        return
    if not re.fullmatch(r"http://127[.]0[.]0[.]1:[0-9]{1,5}/", url):
        return
    opener = shutil.which("xdg-open")
    command = (
        [opener, url] if opener else [sys.executable, "-m", "webbrowser", "-t", url]
    )
    try:
        subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        print("Open the URL above in your browser.", file=sys.stderr)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="Zync · Zimbra to Google Calendar")
    parser.add_argument(
        "--version", action="version", version="Zync " + version("zync-calendar")
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="run",
        choices=[
            "run",
            "enable",
            "disable",
            "status",
            "sync",
            "logs",
            "dashboard",
            "worker",
        ],
    )
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument(
        "--linger",
        action="store_true",
        help="With enable, keep the user service manager running after logout",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Print the dashboard URL without launching a browser",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose port 1024–65535")
    cmd = args.command
    if args.linger and cmd != "enable":
        parser.error("--linger requires enable")
    if cmd in ("enable", "disable"):
        ctl = ["systemctl", "--user"]
        if cmd == "enable":
            unit = Path.home() / ".config/systemd/user/zync.service"
            unit.parent.mkdir(parents=True, exist_ok=True)
            unit.write_text(f"""[Unit]
Description=Zync background calendar sync
[Service]
ExecStart="{sys.executable}" -m zync.cli worker
Restart=on-failure
RestartSec=10
UMask=0077
[Install]
WantedBy=default.target
""")
            if args.linger:
                subprocess.run(["loginctl", "enable-linger"], check=True)
            subprocess.run(ctl + ["daemon-reload"], check=True)
            subprocess.run(ctl + ["enable", "zync.service"], check=True)
            return subprocess.call(ctl + ["restart", "zync.service"])
        return subprocess.call(ctl + [cmd, "--now", "zync.service"])
    try:
        if cmd == "worker":
            HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
            with (HOME / "worker").open("a") as worker:
                try:
                    fcntl.flock(worker, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise Problem("A Zync worker is already running.")
                scheduler()
            return
        if cmd == "dashboard":
            with (HOME / "instance").open("r") as fd:
                try:
                    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    print((HOME / "dashboard").read_text().strip())
                else:
                    raise Problem("Dashboard stopped. Run zync to start it.")
            return
        with locked() if cmd == "sync" else closing(init()) as db:
            c = load(db)
            if cmd == "sync":
                print(run(db, c, args.dry_run))
            elif cmd == "logs":
                for t, msg in db.execute(
                    "select * from history order by rowid desc limit 50"
                ):
                    print(datetime.fromtimestamp(t), msg)
            elif cmd == "status":
                print(
                    "Selected calendars:",
                    len(c["selected"]),
                    "Google connected:",
                    bool(c["target"]),
                    "Schedule enabled:",
                    c["enabled"],
                    "Worker running:",
                    worker_active(),
                )
                print(
                    "Last result:",
                    db.execute(
                        "select message from history order by rowid desc limit 1"
                    ).fetchone()
                    or "Never",
                )
            else:
                instance = open(HOME / "instance", "a")
                try:
                    fcntl.flock(instance, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    announce((HOME / "dashboard").read_text().strip(), args.no_browser)
                    return
                url = f"http://127.0.0.1:{args.port}/"
                server = create_server(
                    app_for(args.port), host="127.0.0.1", port=args.port
                )
                (HOME / "dashboard").write_text(url + "\n")
        if cmd == "run":
            announce(url, args.no_browser)
            server.run()
    except Problem as ex:
        sys.exit(str(ex))
    except FileNotFoundError:
        sys.exit("Run zync first.")
    except Exception:
        sys.exit(
            "Operation failed. Check connectivity, configuration and available port."
        )


if __name__ == "__main__":
    sys.exit(main())
