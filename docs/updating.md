# Update a running Zync installation to 0.2.0

Use the same Linux user, installation method and XDG directories as before. Wait for any active sync to finish. Zync keeps configuration, tokens, history and event mappings outside the source directory. **Keep the state directory and existing Google connection.** A new authorization is unnecessary.

If your network requires SOCKS5, pause **Enable scheduled sync** and save before stopping the old version. Configure the proxy after upgrading and before resuming the schedule. The new proxy is off by default.

## 1. Stop the running process

For a systemd user service, run the following command. The service remains enabled for login.

```sh
systemctl --user stop zync.service
```

For a foreground process, press Ctrl+C in the terminal running Zync. Note any custom port. Close old dashboard tabs.

You can make a private backup after stopping the process. The backup contains unencrypted credentials. Keep it outside the repository.

```sh
state="${XDG_STATE_HOME:-$HOME/.local/state}/zync"
backup="$(mktemp -d "$HOME/zync-backup.XXXXXXXX")"
cp -a "$state" "$backup/"
```

## 2. Update the installed application

**Git clone with install.sh** — from your existing Zync clone on main, run the following to install the latest main version.

```sh
git pull --ff-only
./install.sh
export PATH="$HOME/.local/bin:$PATH"
zync --version
```

For exactly 0.2.0, use the tagged archive below instead. If Git reports local changes, save your work before updating. Pulling source alone leaves the installed executable unchanged.

**Source archive with install.sh** — extract a fresh copy without overwriting your previous source tree.

```sh
curl -fL https://github.com/MMDBadCoder/zync/archive/refs/tags/v0.2.0.tar.gz -o zync-0.2.0.tar.gz
tar -xzf zync-0.2.0.tar.gz
cd zync-0.2.0
./install.sh
export PATH="$HOME/.local/bin:$PATH"
zync --version
```

**pipx** — use the release wheel instead of running install.sh.

```sh
pipx install --force https://github.com/MMDBadCoder/zync/releases/download/v0.2.0/zync_calendar-0.2.0-py3-none-any.whl
zync --version
```

Check for `Zync 0.2.0` before restarting. If the shell still finds the old executable, check `type -a zync` and your PATH.

## 3. Start the same instance

For systemd, start the existing service and retrieve its new private dashboard link.

```sh
systemctl --user start zync.service
systemctl --user status zync.service --no-pager
zync dashboard
```

For foreground use, run `zync` or `zync run --port 9898` with your previous port. Open the full new URL from the terminal.

## 4. Check your settings

- Existing time zones are preserved. For local Iranian hours choose **Schedule → Asia/Tehran** and save. This changes scheduling and sync date boundaries too.
- Configure [Google SOCKS5](setup.md#google-socks5-proxy) if needed. Avoid system-wide proxy variables when only Google should use the proxy.
- Review the selected calendars. Check the planner, run `zync sync --dry-run` and resume scheduled sync if you paused it.

## Rollback

Stop the service or foreground process again. Reinstall the previous version with its original installer, then restart. Version 0.2.0 uses the existing SQLite schema. Older versions ignore the new proxy setting, so pause scheduled sync if Google must use SOCKS5. Restoring stale mappings after Google writes can cause conflicts. Keep the current database unless recovery is necessary.
