# Codex Account Switcher for Windows

Windows is the native WPF window application in this repository, released alongside macOS under one version. Both macOS and Windows use the **same Swift `SwitcherCore`** for accounts, login, switching, settings, usage, cache and recovery. The C# project contains presentation DTOs, a private stdio transport and Windows system adapters; it does not implement account policy. See [shared-core design](../docs/shared-core.md).

## Interface

The Windows app follows the Linux account manager layout using native WPF controls.

- Select an account on the left to inspect its plan and remaining quota on the right. The accent stripe identifies the active login. Use Switch to review the confirmation before changing accounts.
- The toolbar provides registration, sign-in, refresh, account management and settings. Use Manage to reorder accounts by dragging their handles.
- Settings apply immediately. They control launch at login, the tray percentage and its quota window, the five-hour meter, language, low-quota reminders and optional use of expiring reset credits.
- Usage refreshes at startup, when opening the window, and every five minutes. Failed refreshes retain the last good value.
- Download new Windows builds from [the fork’s GitHub Releases page](https://github.com/rikka-chunibyo/codex-account-switcher-t3/releases). This build has automatic updates disabled.

The app opens a centered Windows window with a standard title bar, minimize and close controls, and a taskbar entry. It stays visible when focus moves to another app or the browser. When tray percentage is enabled and usage is available, the tray icon itself shows the selected usage window's remaining percentage as a number; the hover tooltip includes the account name and `%` value. Otherwise the tray uses the original transparent logo. The icon follows the taskbar theme independently of the app theme. It is an additional entry point; reopening the EXE brings the existing window forward. The title-bar Close button hides the window while the tray icon and background work remain active. Left-click the tray icon to reopen the window; right-click it and choose Quit to exit. Active account operations must finish before quitting.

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

## Switching with T3 Code

When T3 uses the shared Codex CLI login, you can leave T3 open and switch while it is idle. The switcher checks local T3 runs before closing Codex Desktop and again just before replacing `auth.json` in the existing `CODEX_HOME`. Queued runs and runs waiting for answers, approvals, or subagents count as active. Wait for them to finish or stop them, then retry the switch.

The Windows check reads the live T3 database under `%USERPROFILE%\.t3\userdata` and also honors `T3CODE_HOME` for a custom base directory. It covers local T3 servers with the V2 run projection. T3 stores its favorites and thread settings separately from the Codex login.

Check the selected account's plan and remaining quota on the confirmation screen. OpenAI reports monthly windows for some plans and 5-hour or weekly windows for others. The model picker displays favorites that the selected account can use. Register the intended Codex login if the confirmation shows a different account or workspace.

## Shared logic and native boundaries

`Sources/SwitcherCore` owns the ordered handoff: close Desktop, verify and save the current login, activate and verify the target, and commit the selection. A verification or commit failure triggers recovery on both platforms. On Windows, reopen Codex Desktop manually if you need it.

macOS calls the module directly through its SwiftUI model. Windows starts a bundled `SwitcherHost.exe` child and receives presentation snapshots. Credentials never cross that UI protocol. Windows adapters implement file ACLs and atomic replacement, Desktop discovery and closure, browser opening, tray and startup integration.

Desktop is located from the `OpenAI.Codex` Store manifest (its executable can be `ChatGPT.exe`) and common per-user installation paths. Each switch rediscovers the installation. Matching uses the stable Store application identity or the full executable path. After the user confirms switching, Windows forcibly terminates the matched Desktop processes and their descendants, then waits up to 30 seconds for exit before changing credentials. This works for background, minimized and tray-hidden processes without activating windows or simulating keyboard input. Child processes such as Desktop's app-server are included. Independently started CLI sessions and same-named executables at unrelated paths remain running. Inspection, termination or exit-wait failures stop the switch before credentials change.

The Windows confirmation explains that forced termination interrupts running tasks and may lose unsaved state. Finish or stop Desktop tasks before switching. macOS retains its normal quit flow.

## Storage

| Purpose | Location |
| --- | --- |
| Accounts, settings and usage cache | `%LOCALAPPDATA%\Codex Account Switcher\` |
| Saved credentials | `accounts\<uuid>\auth.json` below that directory |
| Active Codex home | `CODEX_HOME`, otherwise `%USERPROFILE%\.codex` |
| Bundled Swift runtime cache | `%LOCALAPPDATA%\Codex Account Switcher Runtime\<payload-hash>\` |

Both Desktop and Switcher must use the same active Codex home. Saved file credentials are protected by a current-user ACL. Windows credential writes use a private temporary file, flush and same-directory replacement. Symbolic links and junctions in credential paths are rejected. Settings and startup integration remain local.

## Develop

Install [Swift for Windows](https://www.swift.org/install/windows/) and its C++/Windows SDK dependencies, plus the [.NET 10 SDK](https://learn.microsoft.com/en-us/dotnet/core/install/windows).

```powershell
swift test
swift build -c release --product SwitcherHost
$bin = swift build -c release --show-bin-path
dotnet run --project windows/CodexAccountSwitcher.Checks -c Release -- "$bin/SwitcherHost.exe"
dotnet run --project windows/CodexAccountSwitcher.UiChecks -c Release
$env:CODEX_SWITCHER_HOST_PATH = "$bin/SwitcherHost.exe"
dotnet run --project windows/CodexAccountSwitcher -c Release
```

The native integration checks use a fresh temporary active home and storage directory. UI checks use fictional presentation data. Neither test operates the user's Desktop or actual credentials.

Run the isolated process-termination regression checks on Windows:

```powershell
dotnet build windows/CodexAccountSwitcher.CloseFixture -c Release
dotnet run --project windows/CodexAccountSwitcher.Checks -c Release -- desktop-close "$pwd/windows/CodexAccountSwitcher.CloseFixture/bin/Release/net10.0-windows/ChatGPT.exe"
```

The fixture hides on window close. Checks cover visible, background, tray-hidden, minimized, headless and unresponsive processes, child/grandchild termination, independent CLI and same-name process isolation, pre-cancellation and Store path rediscovery. Process termination does not depend on an unlocked desktop or foreground input. Fixtures never terminate the user's actual Codex process or change real credentials.

## Package and release

Build with `./scripts/package-windows.ps1`. The downloadable artifact is a portable, self-contained `Codex-Account-Switcher-windows-x64.exe`, including .NET and the Swift host/runtime. End users do not need either SDK. A private toolchain's runtime directory can be supplied with `-SwiftRuntimeDirectory`; a private .NET SDK can be supplied with `-Dotnet`.

The EXE's `--self-test` mode validates its bundled host against an isolated temporary Codex home. CI runs it with SDK/runtime paths removed. The EXE is unsigned and is not an installer.

Windows versions come from `windows/Directory.Build.props` and must match the macOS version sources. A single `v<major>.<minor>.<patch>` tag tests and builds both platforms, then publishes their packages together. See [release management](../docs/platform-releases.md). Windows 0.1.11 preview requires one manual upgrade to enter the unified update channel.

Each release rebuilds and tests both platforms from the same tag, then publishes one Latest release containing the DMG, EXE, and checksums. The MVP does not reuse previous packages or build caches across runs. Local packaging alone does not publish a release.

Icon resources can be regenerated from the existing artwork with `python scripts/generate-windows-icons.py` (Pillow required). Application artwork and transparent tray artwork are packaged separately.
