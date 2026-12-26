# Codex Account Switcher for KDE Plasma

Requires Python 3.11+, PyQt6 (Kubuntu package `python3-pyqt6`) and Codex CLI with
file-backed ChatGPT authentication. Run `sh linux/install.sh` from the checkout
on the desktop machine. This installs a per-user launcher and a Plasma autostart
entry. Relaunch after updating. Open **Codex Account Switcher** from the app menu.

- Choose **Save current login** to enroll your existing local Codex login.
- Select an account for plan, remaining quota, reset times, notes, and login
  status. **Switch account** saves the previous login and checks the local T3
  server for active or queued work before replacing the live login. Already
  running clients may need a restart to see a change. A remote T3 host has its
  own credentials and activity database.
- Closing the window keeps the app in the tray. Reopen it from the icon or app
  menu. **Quit** stops the checks. Disable its entry under Plasma Autostart to
  stop launching at sign-in.

## Sign-in methods

Choose **Add account** or **Sign in again** on a saved inactive profile.
**Continue in browser** opens the local browser. **Use device code** displays a link
and a one-time code you can enter on another device. Device login may need to be
enabled in your ChatGPT security settings or by your workspace administrator.

The switcher uses a separate Codex process and temporary profile for each attempt.
Approving a sign-in saves the account without activating it. Reauthentication
requires the same account. Cancel to discard the pending attempt. Background
quota checks can continue while you wait. Use **Switch account** separately
once T3 is idle.

## Renewal and storage

On startup and every five minutes, the app checks each enrolled profile in turn
with Codex app-server. It asks Codex to renew when the previous refresh was
over three days ago or the access token has less than a day left. The active
account uses the live Codex home. Inactive accounts have separate Codex homes.
A failure on one profile is shown in the window and retried on subsequent checks.
Use **Sign in again** if a login is revoked. Automatic renewal requires a
running, connected computer and a valid refresh token. Avoid using copies of
the same login on different machines because Codex can rotate refresh tokens.

Profiles and notes are stored under `$XDG_DATA_HOME/codex-switcher` (default
`~/.local/share/codex-switcher`). The files contain sensitive plaintext logins
with user-only permissions. Removing a saved profile deletes its local copy.
This does not revoke the corresponding session. The switcher uses
`$CODEX_HOME` or `~/.codex` for live credentials and checks the default
`~/.t3` plus any `$T3CODE_HOME` inherited by the desktop.

## Tests

From this directory run `QT_QPA_PLATFORM=offscreen /usr/bin/python3 -m unittest -v`.
The optional `python3 probe.py` exercises the installed CLI with synthetic
profiles and a loopback token endpoint. It asserts persisted refresh-token
rotation only. The stub does not implement workspace discovery or live quota.

## Settings

Open **Settings** from the window or tray menu. Changes are saved immediately.
Choose tray-only startup, show remaining quota on the icon, select the five-hour
or weekly window, and toggle the five-hour meter. The reminder fires when the
active account crosses the selected percentage from above. Set it to Off to
disable alerts. The interface supports the system language, English, Simplified
Chinese and Italian.

**Use expiring reset credits** is off by default. Enabling it authorizes the
app to spend available Codex rate-limit reset credits across saved accounts.
It checks at 10, 5 and 1 minute before expiration while running and online.
Only a confirmed nothing-to-reset result permits a later attempt for that credit.
Open the reset log to inspect attempts. Authentication renewal runs independently
of this option.
