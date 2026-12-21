# Zync setup and operation

Zync copies events from selected Zimbra CalDAV calendars into one dedicated Google Calendar. The dashboard and background sync worker run independently. No hosted backend is needed.

[Updating an existing installation](updating.md) · [Google SOCKS5 proxy](#google-socks5-proxy)

## Install

Use Python 3.11 or newer with venv and pip. On Debian or Ubuntu install python3-venv if needed. From the extracted source directory run these commands as your normal user.

```sh
./install.sh
export PATH="$HOME/.local/bin:$PATH"
zync
```

Alternatively run `pipx install .` or install the downloaded wheel with pipx. The installer uses a private virtual environment under ~/.local/share/zync. It needs internet access to install dependencies. Use one installation method.

Run `zync` to open the dashboard at http://127.0.0.1:8787/. Running it again opens the existing instance. Desktop launch uses the default browser on X11 or Wayland. On headless systems or with `--no-browser`, the command prints the URL. Use `zync run --port 9898` to choose another port at startup.

**Local access** — The dashboard has no access key. Anyone who can reach the loopback port can view event previews, read secure words, change settings and initiate cleanup. Use a trusted machine and stop the dashboard after configuration. The worker does not listen on any network port.

## First sync

1. Under Connections enter the HTTPS origin (e.g. https://mail.example.org), full email address and Zimbra password or app password. Choose Test & discover calendars, select a calendar and save. Start with one to avoid duplicate meetings across shared calendars. Use a trusted TLS certificate. For private roots set REQUESTS_CA_BUNDLE to an appropriate CA bundle including Google's roots.
2. In Settings set your IANA time zone, such as Europe/Berlin. New installations default to Asia/Tehran. Upgrades preserve the saved time zone. Choose past and future days around today. Leave automatic sync off for now. Set privacy, field selection and exclusions in Event fields. Save each page.
3. Open Calendar. Zync reads the selected week automatically. Select a day heading to inspect events. If required, set up the [Google proxy](#google-socks5-proxy) before connecting Google.
4. Sign in to [Google Cloud](https://console.cloud.google.com/), select or create a project, and [enable Google Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com). Configure Google Auth Platform branding and audience. For an external app in testing add your own Google account as a test user. Configure the [calendar.app.created scope](https://developers.google.com/workspace/calendar/api/auth). Under Clients create an OAuth client ID of type [Desktop app](https://developers.google.com/identity/protocols/oauth2/native-app) and download the JSON file. Keep it private.
5. In Connections import that file and click Connect Google. Complete authorization in the same browser tab. On first authorization Zync creates the separate “Zync · Zimbra” calendar. No events are copied until you sync. Reconnect with the same account if authorization expires. Forgetting the connection clears the local grant and target. A fresh connection creates another calendar. To revoke access use [Google account connections](https://myaccount.google.com/connections).
6. Run Dry run, review counts, then Sync now. Check the dedicated Google calendar before enabling automatic sync. Scheduled sync uses the saved interval and time zone. Equal start and stop times select the whole day. An overnight period belongs to the weekday when it starts. The scheduler checks every 20 seconds and retries failures at the next eligible interval. A missed window does not replay missed runs.

## Hourly planner

The read-only planner shows your selected Zimbra sources after applying the event field and privacy filters. It does not show unrelated Google events. Weeks run from Saturday through Friday in the configured time zone. The header uses the Solar Hijri (Jalali) calendar and includes Gregorian reference dates. Changing the time zone in Settings affects both the planner and synchronization.

- **Week** shows seven columns. All-day events have their own row. Overlapping meetings appear side by side. Overnight events are split at local midnight.
- **Day** shows one timeline plus an agenda. Click any event for details. Use the arrows to move by day or week, **Today** to return, and **Refresh** to fetch current Zimbra data.
- **Fit events** starts with 08:00–18:00 and extends to include earlier or later meetings. **24 hours** displays the full day. Scroll as needed on small displays.
- Browsing fetches one week from Zimbra independently of your sync window. Only the saved past and future day limits govern Google sync. Use Dry run for counts across that window.

## Google SOCKS5 proxy

In **Connections → Google SOCKS5 proxy**, select **Enable proxy**, enter the URL and choose **Save proxy**. For a local proxy use `socks5://127.0.0.1:1080`. For authentication use `socks5://username:password@host:port` and percent-encode special characters in each credential. Both socks5 and socks5h inputs use proxy-side DNS. HTTP and SOCKS4 URLs are rejected.

The setting covers OAuth code exchange, token refresh, calendar creation and lookup, and every event request from the dashboard, scheduler and CLI. Zync never retries a failed proxy request over a direct connection. Browser sign-in at accounts.google.com uses your browser network settings. The local dashboard and CalDAV requests do not receive this setting. Independently configured environment proxies may still affect networking. Avoid exporting ALL_PROXY or HTTPS_PROXY for this feature.

The saved URL is masked in the UI and stored in the same private, unencrypted database as your credentials. Leave the field blank to retain it. Uncheck **Enable proxy** to pause routing, or check **Clear saved proxy and disable** to erase the saved setting. Save changes. After connecting Google, verify with a dry run. Proxy routing cannot grant missing API permissions.

## Secure words

Open **Secure words**, type a word or phrase, click **Add word** or press Enter, then **Save dictionary**. To undo, remove the entry and save again. Entries are literal, case-insensitive substrings. For example, adding `Atlas` changes `ATLAS planning` to `***** planning`. Overlaps are covered. Each matched Unicode code point becomes one asterisk. Up to 256 entries of 128 characters each are supported.

Zync masks the outgoing title, prefix, description and location, including copied URLs and addresses. A masked link may no longer work. This happens after filtering and before preview, change detection and upload. The original Zimbra entry stays intact. The dictionary is stored unencrypted and visible in the dashboard. This feature masks text, not attachments, encoded variants or older history. Sync again to update existing in-window copies. Check conflicts and old copies separately. Removing a word can expose it again on a later sync.

## Repeat sync and cleanup

Zync combines the source account, calendar URL, event UID and original recurrence ID to identify a copy. The Google event carries private `zyncScope`, `zyncKey` and `zyncHash` properties. SQLite stores its Google ID, ETag and content fingerprint.

| Situation | Result |
| --- | --- |
| Same source and settings twice | The second run skips unchanged copies |
| New event or changed source fields | Create a copy or update the mapped event in place |
| Manually added Google event | Leave untouched |
| Google copy edited or manually deleted | Report a conflict and skip it |
| Source event gone, cancelled or excluded | Keep by default. Optional removal applies only within the configured window and has bulk safeguards |

Keep the database and Google connection when upgrading. Different source calendars can contain the same meeting. Copies from those calendars have distinct identities.

**Manual cleanup** is separate from automatic removal. Open **Settings**, set days before and after today, then save. Zero on both sides selects today only. The saved time zone determines midnight. Use **Preview cleanup** to review dates, masked titles and the protected count. Only unchanged mapped copies starting within the inclusive window qualify, including copies from deselected calendars for the same account. Events starting before the window are kept even when they extend into it.

Confirmation expires after five minutes. Zync checks the candidate list again, pauses scheduled sync and uses conditional Google deletes. It leaves the dictionary, sync history, other dates, manual events and Zimbra originals intact. If a request fails, check History and preview again. **A later manual sync or resuming scheduled sync can recreate deleted copies** if source events still match. This cleanup is deliberately allowed to remove more than the automatic bulk limit after confirmation.

## CLI and background operation

In Schedule select the interval, hours and weekdays, enable automatic sync and save. Separately, install the worker once as your normal user.

```sh
zync enable
systemctl --user status zync.service
zync status
zync logs
```

The service runs `zync worker` independently. Closing the dashboard or browser does not stop it. With default login settings the service starts at login. To start at boot and keep running after logout, use `zync enable --linger` instead. This invokes `loginctl enable-linger` for the user and may require authorization. Lingering affects all user services. `zync disable` stops and disables only Zync. If you enabled lingering solely for Zync, use `loginctl disable-linger` to undo that user-wide setting.

Without systemd, supervise `zync worker` using your process manager. Use the same user and XDG state directory. Keep network access and any required proxy available to that worker. The machine must be powered on and awake. Manual `zync sync` and `zync sync --dry-run` work independently of scheduled hours.

## Data and protection

* Credentials, OAuth tokens, settings, event mappings and recent status messages live under ~/.local/state/zync (or XDG_STATE_HOME/zync). The directory is user-only with mode 0700. **The SQLite database is unencrypted.** Use a trusted Linux account, encrypted storage and an app password where available. Do not share the database. Keep it when upgrading to preserve mappings. No event descriptions are stored locally by the sync engine.
* Zimbra receives read-only PROPFIND and REPORT requests. Zync requests server-expanded instances and stores individual Google events. The original recurrence ID identifies moved instances. Calendar URL is part of identity. Identical meetings on different selected calendars are separate copies. Server expansion support is required.
* Google receives only selected details and timing, plus private tracking metadata. Titles default to enabled. Private and confidential events default to Busy. Descriptions may themselves contain addresses or links. Guest addresses and organizer text are optional and never create invitations. Skip declined matches the configured email address exactly, ignoring case. Reminders use one configurable popup. Zero-duration timed events are represented as one minute.
* Existing Google calendars are outside the sync target. Zync requires a matching local mapping and private Google metadata before updating a copy. Changed Google ETags and manually deleted copies are reported as conflicts and skipped. There is no automatic conflict resolution or reverse sync. A failed operation may have copied some events. Review history and run a dry run before retrying.
* Removal defaults to off. Cancelled or filtered events and old copies can remain in Google. When enabled, removal applies to missing managed events starting inside the current window on selected calendars, including newly excluded events. A proposed removal of over five events, over 25% of the compared set, or all remaining events stops the run. Unselecting a calendar or narrowing the window does not clean up older copies. Review old copies manually after changing privacy rules.
* The diagnostic probe is independent of the app. It is not required for setup.

## Development

```sh
python3 -m venv .venv
.venv/bin/pip install -e . pytest
.venv/bin/python -m pytest -q
```

Tests use synthetic data and mocked remote services. Live verification requires a Zimbra account, a Google Desktop OAuth client and a Linux login session for systemd.
