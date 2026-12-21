# Troubleshooting Zync

[Setup guide](setup.md) · [Project home](../README.md)

### The dashboard is inaccessible

Run `zync dashboard` and open the complete link on the same machine. A restart rotates the access key. If the process is stopped, start it with `zync`. If another program uses the default port, try `zync run --port 9898`.

### Discovery fails or the preview is empty

Use the server origin, for example `https://mail.example.org`, without a webmail path. Check the full email address, app password and trusted CA certificates. Select and save at least one discovered calendar. The preview only loads the configured date window, even when you browse other months.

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

For a foreground process, leave the terminal open. If a sync was interrupted, use `zync sync --dry-run` before retrying.

### Conflicts or unexpected copies appear

Zync preserves Google-side edits. Review conflicting copies manually. Two selected source calendars can each contain the same meeting. Deselecting one stops future updates to its copies and leaves existing copies intact. A safety stop prevents large deletion batches. Disable removal and review your date window, source selection and filters before continuing.
