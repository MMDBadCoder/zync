import argparse
import fcntl
import os
import secrets
import subprocess
import sys
import threading
import time
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

from waitress import create_server

from .engine import HOME, UTC, Problem, load, locked, run, scheduled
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
        choices=["run", "enable", "disable", "status", "sync", "logs", "dashboard"],
    )
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose port 1024–65535")
    cmd = args.command
    if cmd in ("enable", "disable"):
        ctl = ["systemctl", "--user"]
        if cmd == "enable":
            unit = Path.home() / ".config/systemd/user/zync.service"
            unit.parent.mkdir(parents=True, exist_ok=True)
            unit.write_text(f"""[Unit]
Description=Zync calendar dashboard
[Service]
ExecStart="{sys.executable}" -m zync.cli run --port {args.port}
Restart=on-failure
RestartSec=10
UMask=0077
[Install]
WantedBy=default.target
""")
            subprocess.run(ctl + ["daemon-reload"], check=True)
        return subprocess.call(ctl + [cmd, "--now", "zync.service"])
    try:
        if cmd == "dashboard":
            with (HOME / "instance").open("r") as fd:
                try:
                    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    print((HOME / "dashboard").read_text().strip())
                else:
                    raise Problem("Dashboard stopped. Run zync to start it.")
            return
        with locked() as db:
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
                    if "INVOCATION_ID" not in os.environ:
                        print((HOME / "dashboard").read_text())
                    else:
                        raise Problem(
                            "Stop the foreground instance before starting the service."
                        )
                    return
                key = secrets.token_urlsafe(32)
                url = f"http://127.0.0.1:{args.port}/#{key}"
                server = create_server(
                    app_for(args.port, key), host="127.0.0.1", port=args.port
                )
                (HOME / "dashboard").write_text(url + "\n")
        if cmd == "run":
            if "INVOCATION_ID" not in os.environ:
                print(url, flush=True)
            threading.Thread(target=scheduler, daemon=True).start()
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
