# Update a running Zync installation to 0.3.2

Use the same Linux user, installation method and XDG directories as before. Wait for any active sync to finish. Zync keeps configuration, tokens, history and event mappings outside the source directory. **Keep the state directory and existing Google connection.** A new authorization is unnecessary.

**Important change from 0.2.0** — the service now runs a worker without a dashboard. Reinstall the unit with `zync enable` after updating. A restart of the old unit alone launches only the dashboard. For a first review, pause automatic sync before updating and resume after checking settings and the secure-word dictionary.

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

For exactly 0.3.2, use the tagged archive below instead. If Git reports local changes, save your work before updating. Pulling source alone leaves the installed executable unchanged.

**Source archive with install.sh** — extract a fresh copy without overwriting your previous source tree.

```sh
curl -fL https://github.com/MMDBadCoder/zync/archive/refs/tags/v0.3.2.tar.gz -o zync-0.3.2.tar.gz
tar -xzf zync-0.3.2.tar.gz
cd zync-0.3.2
./install.sh
export PATH="$HOME/.local/bin:$PATH"
zync --version
```

**pipx** — use the release wheel instead of running install.sh.

```sh
pipx install --force https://github.com/MMDBadCoder/zync/releases/download/v0.3.2/zync_calendar-0.3.2-py3-none-any.whl
zync --version
```

Check for `Zync 0.3.2` before restarting. If the shell still finds the old executable, check `type -a zync` and your PATH.

## 3. Replace the old unit and open the dashboard

If you stopped a working 0.3.x systemd worker, run `systemctl --user start zync.service` and then `zync`. Your existing unit and lingering preference carry over.

For upgrades from 0.2.0 or earlier, run the following even if the previous service was already enabled.

```sh
zync enable
systemctl --user status zync.service --no-pager
zync status
zync
```

For operation across logout, replace `zync enable` with `zync enable --linger`. See [user-wide effects of lingering](setup.md#cli-and-background-operation). Without systemd, keep `zync worker` running under your process manager.

Run `zync` separately to open http://127.0.0.1:8787/. The URL has no key. Users and programs on this computer can access it while running. Use `zync run --port 9898` for a different port or `zync --no-browser` for a headless session. Stop the dashboard with Ctrl+C when finished. The worker remains active.

## 4. Check your settings

- Existing time zones are preserved. For local Iranian hours choose **Settings → Asia/Tehran** and save. This changes scheduling and sync date boundaries too.
- Configure [Google SOCKS5](setup.md#google-socks5-proxy) if needed. Avoid system-wide proxy variables when only Google should use the proxy.
- Review the selected calendars. Check the planner, run `zync sync --dry-run` and resume scheduled sync if you paused it.

## Rollback

Stop the service or foreground process again. Reinstall the previous version with its original installer, then restart. Version 0.3.2 uses the existing SQLite schema. Versions before 0.3.0 do not mask secure words and require reinstalling their service unit. Keep scheduled sync off when rolling back and review privacy before syncing again. Restoring stale mappings after Google writes can cause conflicts. Keep the current database unless recovery is necessary.
