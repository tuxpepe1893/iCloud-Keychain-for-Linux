"""No live D-Bus, Apple services or browser are needed."""
import json
import pytest

from icp import chrome, kde, kde_wallet as wallet, paths
from icp.auth import session
from icp.vault import store
from icp.vault.host import CredentialStore


@pytest.fixture
def logins():
    return CredentialStore.from_items([
        {"srvr": "login.example.com", "acct": "user", "v_Data": b"old", "mdat": 5},
        {"srvr": "login.example.com", "acct": "user", "v_Data": b"current", "mdat": 6},
        {"srvr": "www.example.com", "acct": "user", "v_Data": b"separate"},
        {"svce": "AirPort", "acct": "house", "v_Data": b"wifi"},
        {"svce": "login.example.com", "acct": "app", "v_Data": b"generic"},
        {"srvr": "login.example.com", "acct": "user", "agrp": "com.apple.password-manager",
         "v_Data": {"notes": "private"}},
    ])


@pytest.mark.parametrize("bad", ["http://test.com", "https://test.com:81", "test", "1.2.3.4",
                                  "a@host.com", "xn..com", "foo.com\\evil", "host.com.", "faß.de", ""])
def test_reject_non_web(bad):
    assert wallet.site_host(bad) is None


def test_minimal_messages(logins):
    origin = "https://login.example.com"
    brief = chrome.answer({"cmd": "list", "origin": origin}, logins)
    row, = brief["accounts"]
    assert set(row) == {"username", "group", "id"}
    request = {"cmd": "fill", "origin": origin, "id": row["id"]}
    assert chrome.answer(request, logins) == {"ok": True, "username": "user", "password": "current"}
    for bad in ["https://example.com", "http://login.example.com", "https://www.example.com",
                "https://login.example.com.attacker.test", origin + "/", origin + ":8080"]:
        assert not chrome.answer({**request, "origin": bad}, logins)["ok"]
    assert len(wallet.websites(logins)) == 2


class FakeItem:
    def __init__(self, db, attrs, secret):
        self.db, self.attrs, self.secret = db, attrs, secret

    def get_attributes(self):
        return self.attrs

    def get_secret(self):
        return self.secret

    def set_secret(self, value):
        self.secret = value

    def delete(self):
        self.db.remove(self)


class FakeWallet(list):
    def create_item(self, label, attrs, secret, replace=False):
        item = FakeItem(self, attrs, secret)
        self.append(item)
        return item

    def search_items(self, attrs):
        return (i for i in self if attrs.items() <= i.attrs.items())


@pytest.fixture
def db(monkeypatch, tmp_path):
    from contextlib import nullcontext
    items = FakeWallet()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("ICP_REQUIRE_KWALLET", "1")
    monkeypatch.setattr(wallet, "unlocked", lambda: nullcontext(items))
    return items


def test_mirror_and_key(db, logins):
    session.save({"test": True})
    store.save_vault(logins)
    assert session.load() == {"test": True}
    assert not paths.fallback_key_file().exists()
    assert wallet.mirror(store.load_vault(strict=True)) == 2
    assert wallet.mirror(logins) == 2
    assert len(db) == 3
    assert b"current" not in paths.vault_file().read_bytes()
    assert "current" not in json.dumps([i.attrs for i in db])
    other = db.create_item("unrelated", {"server": wallet.FOLDER, "user": "outside"}, b"else")
    assert wallet.mirror(CredentialStore.from_items([
        {"srvr": "login.example.com", "acct": "user", "v_Data": b"changed"}])) == 1
    row, = list(db.search_items(wallet.MANAGED))
    assert row.get_secret() == b"changed"
    with pytest.raises(session.SessionError):
        wallet.mirror(CredentialStore())
    assert row in db
    wallet.mirror(None, clear=True)
    assert len(db) == 2 and other in db
    assert session.load() == {"test": True}


def test_no_fallback_or_replacement(db):
    paths.fallback_key_file().write_bytes(b"X"*32)
    paths.session_file().write_bytes(b"already encrypted")
    with pytest.raises(session.SessionError):
        session._master_key()
    assert not db


def test_no_wallet_on_cancel(db, monkeypatch):
    from contextlib import nullcontext
    monkeypatch.setattr(kde, "local_helper", lambda: nullcontext(object()))
    monkeypatch.setattr(kde.sys, "stdin", type("TTY", (), {"isatty": lambda s: True})())
    monkeypatch.setattr(kde.sys, "stderr", kde.sys.stdin)
    def cancel(args, **kwargs):
        assert "--no-save-password" in args
        return 0
    monkeypatch.setattr(kde.app, "main", cancel)
    assert kde.run(["login"]) == 0
    assert not list(db.search_items(wallet.MANAGED))
