# Codex Account Switcher for KDE Plasma

Requires Python 3.11+, PyQt6 (Kubuntu package `python3-pyqt6`) and Codex CLI with
file-backed ChatGPT authentication. Run `sh linux/install.sh` from the checkout
on the desktop machine. This installs a per-user launcher and a Plasma autostart
entry. Relaunch after updating. Open **Codex Account Switcher** from the app menu.

- Choose **Save current login** to enroll your existing local Codex login.
  Use **Add account** to sign into additional profiles in your browser.
- Select an account for plan, remaining quota, reset times, notes, and login
  status. **Switch account** saves the previous login and checks the local T3
  server for active or queued work before replacing the live login. Already
  running clients may need a restart to see a change. A remote T3 host has its
  own credentials and activity database.
- Closing the window keeps the app in the tray. Reopen it from the icon or app
  menu. **Quit** stops the checks. Disable its entry under Plasma Autostart to
  stop launching at sign-in.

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
