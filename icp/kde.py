"""Desktop entry point for the local, KWallet-only installation."""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time

import requests

from . import paths
from .auth import session
from .auth.anisette import Anisette, AnisetteError
from .cli import app, ui
from .kde_wallet import mirror, unlocked
from .vault.store import load_vault


@contextmanager
def local_helper():
    """Start the authenticated Mac helper just for this command."""
    helper = Path(sys.prefix) / "bin/keychain-anisette-mac"
    state = Path.home() / ".local/state/icp/anisette"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    nonce = secrets.token_hex(32)
    with requests.Session() as http:
        http.trust_env = False
        http.headers["Authorization"] = "Bearer " + nonce
        client = Anisette(f"http://127.0.0.1:{port}", local_http=http)
        child = subprocess.Popen(
            [str(helper), "--adi-path", str(state), "--port", str(port)],
            env={"KEYCHAIN_ANISETTE_NONCE": nonce, "PATH": "/usr/bin:/bin"},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 15
            while child.poll() is None and time.monotonic() < deadline:
                try:
                    _ = client.client_info
                except AnisetteError as exc:
                    if not isinstance(exc.__cause__, requests.ConnectionError):
                        raise
                    time.sleep(0.1)
                    continue
                if child.poll() is None:
                    yield client
                    return
            raise AnisetteError("Local Mac helper could not start. Check its setup and profile lock.")
        finally:
            child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def update_wallet():
    count = mirror(load_vault(strict=True))
    ui.out(f"Updated {count} site login(s) in KWallet → iCloud Passwords.")
    return 0


def run(args):
    if not args or args[0] in ("-h", "--help"):
        ui.out("icp login | show [query] | sync [--background] | status [--json] | doctor | wallet | logout")
        ui.out("KWallet only. The Apple Account password is never saved. Use wallet to retry local copying.")
        return 0
    cmd = args[0]
    if cmd == "open":
        if not paths.vault_file().exists():
            rc = run(["login"])
            if rc or not paths.vault_file().exists():
                if sys.stdin.isatty():
                    ui.ask("Press Enter to close.")
                return rc
        return run(["show"])
    if cmd in ("show", "status"):
        return app.main(args)
    if cmd not in ("doctor", "login", "sync", "wallet", "logout"):
        ui.err("Unknown command. Run icp --help.")
        return 2
    if cmd == "login" and not (sys.stdin.isatty() and sys.stderr.isatty()):
        ui.err("Sign in from a private interactive terminal.")
        return 2
    if cmd == "login" and args[1:] not in ([], ["--no-save-password"], ["--help"], ["-h"]):
        ui.err("Run icp login and enter your Apple Account details only at the prompts.")
        return 2
    if cmd in ("wallet", "doctor") and len(args) != 1:
        return 2
    with (paths.config_dir() / "desktop.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            ui.err("Another iCloud Passwords command is running.")
            return app.EXIT_SKIPPED
        if cmd == "doctor":
            with unlocked():
                ui.out("Default KDE wallet is unlocked. File fallback is disabled.")
            with local_helper() as helper:
                helper.headers()
                _ = helper.platform
                ui.out("Authenticated local Mac helper ready. No Apple login attempted.")
            return 0
        if cmd == "wallet":
            return update_wallet()
        if cmd == "logout":
            if args[1:] not in ([], ["--wipe-device"]):
                return 2
            mirror(None, clear=True)
            return app.main(args)
        if cmd == "sync" and not paths.vault_file().exists() and "--background" in args:
            return app.EXIT_SKIPPED
        if cmd == "login":
            if "--no-save-password" not in args:
                args = [*args, "--no-save-password"]
        if "--help" in args or "-h" in args:
            return app.main(args)
        # Verify key access before any account operation, including escrow.
        if cmd == "sync" and not paths.session_file().is_file():
            ui.err("Sign in first with icp login.")
            return 1
        session._master_key(create=cmd == "login")
        vault = paths.vault_file()
        before = vault.stat().st_ino if vault.exists() else None
        with local_helper() as helper:
            rc = app.main(args, managed_helper=helper)
        # Cancelling the interactive join can also return 0 without a sync.
        if rc == 0 and vault.exists() and vault.stat().st_ino != before:
            return update_wallet()
        return rc


def main():
    os.umask(0o077)
    os.environ["ICP_REQUIRE_KWALLET"] = "1"
    try:
        return run(sys.argv[1:])
    except (session.SessionError, AnisetteError) as exc:
        ui.err(str(exc))
    except KeyboardInterrupt:
        ui.err("Aborted.")
    except Exception as exc:
        ui.err(f"Operation stopped ({type(exc).__name__}). Check icp status before retrying.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
