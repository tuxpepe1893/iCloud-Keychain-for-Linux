# iCloud Passwords on this KDE installation

Use `~/.local/bin/icp` or **iCloud Passwords** in the application launcher.
This profile uses a separate, installed copy of the Python client. Running
`python -m icp` from the repository uses the upstream command path and defaults.

## First use

1. Unlock **kdewallet** in KDE Wallet Manager. Run `icp doctor` to check the
   wallet and the local Mac helper. This makes no Apple Account sign-in attempt.
2. Run `icp login` in a private terminal. Enter the Apple Account and the
   verification code only in the local prompts. The client uses a generated
   Mac device identity, so the model Apple displays can differ from the actual Mac.
3. Check the device listed for recovery. Continue only if you recognize it
   and know its exact passcode. Press Enter at the confirmation to decline.
   [Apple limits recovery attempts](https://support.apple.com/guide/security/escrow-security-for-icloud-keychain-sec3e341e75d/web).
   Stop on an unexpected error. Do not guess or repeat recovery attempts.
4. The first completed sync creates individual site passwords in
   **kdewallet → iCloud Passwords**. Open `icp show` to browse the encrypted
   snapshot. The terminal can reveal or copy credentials, and KDE clipboard
   history may retain a copy if you use those shortcuts.
5. In Chrome, open `chrome://extensions`, enable **Developer mode**, select
   **Load unpacked** and choose `~/.local/lib/icp/chrome`. Press Ctrl+L in
   the file picker to paste a folder path. Pin the extension. Open a login
   page and select the toolbar button, then choose a login. The installed
   native messaging manifest allows only the ID of this installed folder's
   public key. The repository's original extension uses a different protocol.

The popup uses Chrome's [activeTab permission](https://developer.chrome.com/docs/extensions/develop/concepts/activeTab).
It only fills the active top-level document on the exact HTTPS host, on
the default port. It does not run a persistent content script, submit a form,
or offer verification codes. Some sites with embedded or unusual forms need
manual entry.

## Data and trust

This is an unofficial client. Signing in enrolls a trusted peer and uses
keychain recovery. The encrypted session retains access tokens and private
device key material, including the recovered sponsor encryption key. The
Apple Account password supplied to login is excluded from the session.
This disables Hide My Email refresh and means you may need to sign in again
when tokens expire. Advanced Data Protection is unverified upstream.

The vault and session live under `~/.config/icp`. The master key is in KDE
Wallet. New reads fail if the default KDE wallet is locked or unavailable.
Locking the wallet does not clear an already open terminal view or a filled page.
The separate website copies are readable by applications with sufficient wallet
access. Site, username and group labels can appear in locally stored wallet
metadata. The mirror excludes Wi-Fi, generic services, notes and OTP seeds.
Duplicate entries for the same host, username and group use the latest
modification date. Sync is one way. A refreshed snapshot can replace edits
and remove managed copies absent from that snapshot. An empty website list
leaves the old copies intact and reports an error.

## Operation

- `icp status` reports local sync state. Session presence alone does not prove
  a successful trust join. Check for a completed sync and a vault timestamp.
- `icp sync` refreshes the snapshot and copies. `icp wallet` retries just the
  local mirror if saving in KWallet failed.
- `systemctl --user list-timers icp-sync.timer` shows the six-hour schedule.
  The timer requires both an encrypted session and a vault. It cannot perform
  account login or escrow. Disable it with `systemctl --user disable --now icp-sync.timer`.
- `icp logout` clears the session and managed site copies and archives the
  encrypted vault locally. The wallet key and helper identity remain.
  Local logout does not revoke trust at Apple. Review trusted devices in
  Apple Account settings separately.

## Installed components and review scope

The starting tree matched [upstream a33be79](https://github.com/Sank6/iCloud-Keychain-for-Linux/commit/a33be795ae9badb32ba5199c9d7c079a86c85b54).
GitHub reported a verified signature. The embedded Apple Root CA matched
[Apple's PKI download](https://www.apple.com/certificateauthority/).
Inspection of packaging, network destinations, persistence, CLI and browser
data paths found no apparent unrelated collection or covert uploads. This
review cannot establish that every dependency or future update is safe.
The installed profile avoids the original file-key fallback, password retention
and broad browser matching. Requests identify this client by name following
[upstream's December compatibility report](https://github.com/Sank6/iCloud-Keychain-for-Linux/issues/36).
Account-specific compatibility is unverified.

The on-demand [Mac helper](https://github.com/cameroncooper/keychain/tree/4119c9f953a6d6cd6247f82d72ec46e6f776b6e4/helpers/mac-anisette)
was built with its locked dependencies. Its pinned dependency is
[os-findmy-e d4d2a83](https://github.com/sacca97/os-findmy-e/tree/d4d2a832baf47d1cf43d989879950ac2aec45f47).
The helper runs a hash-checked CoreADI image from Apple's iTunes 12.8.3 download.
The profile uses an authenticated, temporary loopback connection and ignores
the old system-wide ICP_ANISETTE_URL. It uses no public helper or Windows PC.
Keep `~/.local/state/icp/anisette` private. Never send that directory, account
files, recovery codes, or sign-in logs to anyone.

The installed environment is `~/.local/lib/icp`. Its `requirements.lock`
records the Python dependency versions and hashes. Changes in this checkout
do not automatically update the installed code. The user units are in
`~/.config/systemd/user`. Chrome registration is in
`~/.config/google-chrome/NativeMessagingHosts/org.icp.kde.json`.
