"""One request per Chrome popup operation. No ambient site access or background sync."""
import os
import sys

from . import paths
from .kde_wallet import site_host, websites
from .vault.host import read_message, write_message
from .vault.store import load_vault


def answer(request, store):
    origin = request.get("origin", "")
    host = site_host(origin)
    if not host or origin != "https://" + host:
        return {"ok": False, "error": "Use an exact HTTPS origin."}
    matches = {uid: c for uid, (name, c) in websites(store).items() if name == host}
    if request.get("cmd") == "list":
        return {"ok": True, "accounts": [
            {"id": uid, "username": c.username, "group": c.group}
            for uid, c in matches.items()
        ]}
    if request.get("cmd") == "fill" and request.get("id") in matches:
        c = matches[request["id"]]
        return {"ok": True, "username": c.username, "password": c.password}
    return {"ok": False, "error": "Select a matching login."}


def main():
    os.environ["ICP_REQUIRE_KWALLET"] = "1"
    try:
        request = read_message()
        if request is None:
            return
        if not paths.vault_file().is_file() or not paths.session_file().is_file():
            response = {"ok": False, "error": "Sign in using icp login in your terminal."}
        else:
            response = answer(request, load_vault(strict=True))
    except Exception:
        response = {"ok": False, "error": "Cannot open the vault. Check KWallet and icp status."}
    write_message(response)


if __name__ == "__main__":
    main()
