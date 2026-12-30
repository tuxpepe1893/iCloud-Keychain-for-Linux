"""KWallet-only profile. Use KDE's Secret Service and QtKeychain folder attributes."""
from __future__ import annotations

import base64
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

import nacl.utils
import secretstorage

from .auth import session

FOLDER = "iCloud Passwords"
MANAGED = {"application": "icp-kde", "server": FOLDER, "type": "plaintext",
           "xdg:schema": "org.qt.keychain"}
WALLET = "/org/freedesktop/secrets/collection/kdewallet"


@contextmanager
def unlocked():
    """Never create/unlock a collection or substitute another Secret Service."""
    try:
        pid = subprocess.check_output([
            "/usr/bin/busctl", "--user", "call", "org.freedesktop.DBus",
            "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetConnectionUnixProcessID",
            "s", "org.freedesktop.secrets",
        ], text=True, timeout=5, stderr=subprocess.DEVNULL).split()[1]
        if Path(f"/proc/{int(pid)}/exe").resolve() != Path("/usr/bin/ksecretd"):
            raise session.SessionError("KDE Secret Service is not active.")
        with closing(secretstorage.dbus_init()) as db:
            coll = secretstorage.get_collection_by_alias(db, "default")
            if coll.collection_path != WALLET or coll.is_locked():
                raise session.SessionError("Unlock the default kdewallet in KWallet Manager first.")
            yield coll
    except session.SessionError:
        raise
    except Exception as exc:
        raise session.SessionError(
            f"KWallet unavailable ({type(exc).__name__}). No file key will be used."
        ) from None


def wallet_key(*, create: bool) -> bytes:
    with unlocked() as coll:
        items = list(coll.search_items(session._ATTRS))
        if not items and create:
            key = nacl.utils.random(session._KEY_SIZE)
            coll.create_item(session._LABEL, session._ATTRS, base64.b64encode(key))
            items = list(coll.search_items(session._ATTRS))
            if len(items) == 1 and session._decode_key(items[0].get_secret()) == key:
                return key
        elif len(items) == 1:
            key = session._decode_key(items[0].get_secret())
            if key is not None:
                return key
        raise session.SessionError("Missing, ambiguous or unreadable KWallet vault key.")


def site_host(raw: str) -> str | None:
    """A bare DNS host or default-port HTTPS URL. Never infer a site from a label."""
    if not raw or any(ch.isspace() or ord(ch) < 32 or ch in "@\\%" for ch in raw):
        return None
    try:
        url = urlsplit(raw if "://" in raw else "https://" + raw)
        if url.scheme != "https" or not url.hostname or url.port not in (None, 443):
            return None
        # Compare the browser's ASCII hostname literally. Legacy IDNA mapping
        # can collapse distinct hostnames. Accept international sites in A-label form.
        if not url.hostname.isascii():
            return None
        host = url.hostname.lower()
    except ValueError:
        return None
    if len(host) > 253 or "." not in host or host.rsplit(".", 1)[1].isdigit():
        return None
    if not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s) for s in host.split(".")):
        return None
    return host


def websites(store):
    # Collapse duplicate records for the same account within one sharing group.
    rows = {}
    for c in store.all():
        host = site_host(c.domain) if c.website else None
        if not host or not c.password or "\0" in c.password or not (c.username + c.group).isprintable():
            continue
        identity = json.dumps([host, c.username, c.group], ensure_ascii=False)
        uid = hashlib.sha256(identity.encode()).hexdigest()
        if uid not in rows or c.mdat > rows[uid][1].mdat:
            rows[uid] = (host, c)
    return rows


def mirror(store, *, clear=False) -> int:
    """Update only our own items. A failed write cannot cause a prune."""
    wanted = {} if clear else websites(store)
    if not wanted and not clear:
        raise session.SessionError("No website passwords in this snapshot. Existing wallet copies kept.")
    with unlocked() as coll:
        existing = {}
        for item in coll.search_items(MANAGED):
            attrs = item.get_attributes()
            uid = attrs.get("icp-id", "")
            if not re.fullmatch("[a-f0-9]{64}", uid):
                continue
            if uid in existing:
                raise session.SessionError("Duplicate managed items in iCloud Passwords.")
            existing[uid] = item
        for uid, (host, c) in wanted.items():
            secret = c.password.encode()
            item = existing.pop(uid, None)
            if item is None:
                label = f"{host} — {c.username or '(no username)'}"
                if c.group:
                    label += f" [{c.group}]"
                attrs = {**MANAGED, "user": label, "icp-id": uid}
                if any(coll.search_items({"server": FOLDER, "user": label})):
                    raise session.SessionError("An unmanaged KWallet entry has the same name.")
                item = coll.create_item(f"{FOLDER}/{label}", attrs, secret, replace=False)
            elif item.get_secret() == secret:
                continue
            else:
                item.set_secret(secret)
            if item.get_secret() != secret:
                raise session.SessionError("KWallet could not verify a saved password.")
        for item in existing.values():
            item.delete()
    return len(wanted)
