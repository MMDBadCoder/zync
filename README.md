# <img src="zync/static/zync.svg" width="36" alt=""> Zync

**One-way sync from Zimbra to Google Calendar on Linux.** Choose which calendars and details to copy, preview the result in your browser, then let Zync run on a schedule.

[Install](#install) · [Update a running instance](docs/updating.md) · [Google SOCKS5](docs/setup.md#google-socks5-proxy) · [Google sign-in](docs/setup.md#first-sync) · [CLI](#command-line) · [Troubleshooting](docs/troubleshooting.md) · [Contributing](CONTRIBUTING.md)

![Zync hourly week view from Saturday to Friday, with Jalali dates and overlapping meetings](docs/images/calendar.png)

*The dashboard runs on 127.0.0.1. All screenshots use sample data.*

## Plan your week and day

Week opens with Saturday through Friday side by side. Jalali dates appear above their Gregorian equivalents. Select a day heading to focus on its hourly timeline and agenda. Open a meeting to read its details. Browsing other weeks leaves the sync window unchanged.

![Day view with a time grid and chronological agenda](docs/images/day.png)

## How it works

Zync reads selected calendars over CalDAV and copies events into a separate Google calendar called **Zync · Zimbra**. It requests Google's [app-created calendar permission](https://developers.google.com/workspace/calendar/api/auth). Your primary calendar and unrelated Google events stay untouched.

- **Preview before copying.** See what will appear in Google before you sign in. A dry run compares both sides without writing events.
- **Route Google requests through SOCKS5.** Configure an optional proxy for Calendar and OAuth token calls. Zimbra and browser sign-in keep their own network settings.
- **Control sensitive details.** Private meetings appear as Busy by default. Choose whether to include descriptions, locations, links, organizers or attendee addresses. Zync never sends invitations.
- **Handle recurring meetings.** Zimbra expands each series into individual occurrences. Zync tracks moved instances using their original recurrence IDs.
- **Protect manual edits.** Zync skips Google copies that have changed since the last sync and reports conflicts. Deletion is off by default.

## Install

You need Linux, Git and Python 3.11+ with pip and venv. On Debian or Ubuntu, install the matching Python venv package. Run these commands as your normal user.

```bash
git clone https://github.com/MMDBadCoder/zync.git
cd zync
./install.sh
export PATH="$HOME/.local/bin:$PATH"
zync
```

On a Linux desktop, `zync` opens your browser automatically. You can also open [127.0.0.1:8787](http://127.0.0.1:8787/) directly. Use `zync --no-browser` to skip automatic launch.

> [!IMPORTANT]
> Zync stores credentials and OAuth tokens in an unencrypted SQLite database in a user-only directory. Use a trusted account and an app password where available. The dashboard binds only to loopback and has no login. Other users and processes on the same machine can read settings and control sync while it runs. Keep the Google client JSON and state directory private.

## First sync

1. Open **Connections**, enter the HTTPS origin and Zimbra credentials, then choose **Test & discover calendars**. Select one calendar and save.
2. Set your time zone and date range under **Settings**. Keep automatic sync off while testing.
3. Choose **Event fields**, save your preferences, then open **Calendar**. The selected week loads automatically.
4. [Create a Google Desktop OAuth client](docs/setup.md#first-sync), import its JSON under **Connections**, and sign in. This creates a dedicated Google calendar.
5. Choose **Dry run** and review the counts. Use **Sync now** when ready. Check the result in Google before enabling scheduled sync.

| Schedule | Event fields |
| --- | --- |
| [![Worker status, interval and weekdays](docs/images/schedule.png)](docs/images/schedule.png) | [![Field selection, privacy, filters and reminder settings](docs/images/fields.png)](docs/images/fields.png) |

## Privacy and cleanup

In **Secure words**, add literal words or phrases and save the dictionary. Zync masks matching characters with asterisks before preview and sync. In **Settings**, choose how far back and ahead to sync, set the time zone, or preview a cleanup of unchanged Google copies that start inside the window.

| Settings | Secure words |
| --- | --- |
| [![Window and cleanup controls](docs/images/settings.png)](docs/images/settings.png) | [![Secure words with example masks](docs/images/words.png)](docs/images/words.png) |

[How repeat sync, masking and cleanup work](docs/setup.md#repeat-sync-and-cleanup)

## Command line

| Command | Effect |
| --- | --- |
| `zync --version` | Print the installed release |
| `zync` | Start or open the local dashboard |
| `zync run --port 9898` | Choose a different loopback port |
| `zync dashboard` | Print the running dashboard URL |
| `zync sync --dry-run` | Count proposed changes |
| `zync sync` | Run once using saved settings |
| `zync status` / `zync logs` | Inspect settings and recent results |
| `zync worker` | Run the scheduler without a web server |
| `zync enable --linger` | Keep user services running after logout and start the worker at boot |
| `zync enable` / `zync disable` | Start or stop the systemd user service and manage login startup |

Run **`zync enable` once after upgrading from 0.2.0** to replace the previous dashboard unit with the independent worker. Select **Enable scheduled sync** under Schedule and save. You can then stop the dashboard with Ctrl+C. For operation across logout see the [background service guide](docs/setup.md#cli-and-background-operation).

## Current limitations

This is an early release. Automated tests use simulated services. Live compatibility depends on your server and Google account configuration.

Zync requires CalDAV recurrence expansion. Each occurrence becomes its own Google event. Selecting shared calendars with overlapping meetings can create duplicates. Changes in Google never flow back to Zimbra. See the [data protection and deletion rules](docs/setup.md#data-and-protection) before turning on removal.
