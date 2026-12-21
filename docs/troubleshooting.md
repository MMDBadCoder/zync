# Troubleshooting Zync

[Setup guide](setup.md) · [Project home](../README.md)

### The dashboard is inaccessible

Run `zync` to start or reopen the dashboard. Open http://127.0.0.1:8787/ on the same machine. The background worker runs without a web server. If another program uses the default port, try `zync run --port 9898`.

### Discovery fails or the preview is empty

Use the server origin, for example `https://mail.example.org`, without a webmail path. Check the full email address, app password and trusted CA certificates. Select and save at least one discovered calendar. Choose Today and Refresh. The planner fetches the displayed Saturday–Friday week independently of the sync window. Check the time zone and event filters.

To check server capabilities, run `bash zimbra-probe.sh` and use the prompts. The probe reads calendar metadata and event data from up to three calendars. Review the generated log locally. Keep credentials, raw responses and account details out of public issues.

### Google authorization fails

Check that the Calendar API is enabled in the project that owns the Desktop OAuth client. Confirm that the account is allowed by the consent screen audience and your organization. Restart sign-in from Connections if the callback expired. Reconnect with the same account to reuse your existing target.

### Automatic sync does not run

Check both the schedule switch and the running process. Check the configured time zone, selected weekdays and start and stop times. Run these commands for the background service.

```sh
systemctl --user status zync.service
zync status
zync logs
```

After upgrading from 0.2.0, run `zync enable` to replace the old service. Without systemd keep `zync worker` running. If a sync was interrupted, use `zync sync --dry-run` before retrying.

### Conflicts or unexpected copies appear

Zync preserves Google-side edits. Review conflicting copies manually. Two selected source calendars can each contain the same meeting. Deselecting one stops future updates to its copies and leaves existing copies intact. A safety stop prevents large deletion batches. Disable removal and review your date window, source selection and filters before continuing.

### Google Calendar returns HTTP 403

Start with the failed operation and reason shown in Zync 0.1.1 or later. Older versions discarded the reason. Update the installation and restart Zync to get the new diagnostic. Keep the existing connection and state database.

- **Create calendar or open calendar** happens during Google sign-in. Confirm that the [Google Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com) is enabled in the project that issued your Desktop OAuth client. If you just enabled it, wait a few minutes before signing in again.
- **List events** happens during dry runs and sync. For insufficient permissions, reconnect using the original account and grant access to app-created calendars. For domainPolicy, ask your Workspace administrator to review access.
- **Create, update or remove event** happens during a real sync. Some previous changes may already have succeeded. Check the dedicated calendar and run a dry run before applying more changes.
- **Rate limits** trigger up to three short retries with exponential backoff and jitter. Longer server-requested waits stop the current attempt. For quotaExceeded, pause scheduled sync and check usage limits before resuming.

See [Google Calendar API error guidance](https://developers.google.com/workspace/calendar/api/guides/errors). If asking for help, share only the operation, HTTP status and reason code.
