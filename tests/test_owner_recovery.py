from unittest.mock import patch

import pytest

from elesync import cli, crypto, first_run, recovery, web_auth
from elesync.commands.backup import _restore_items_from_archive
from elesync.store import MemoryStore

OLD = "test-initial-credential"
NEW = "test-second-credential"


def test_recover(tmp_path, monkeypatch):
    codes = []

    def save(code):
        codes.append(code)
        return code

    root = tmp_path / "owner"
    key = first_run.initialize(root, "jack", OLD, OLD, confirm_key=save)
    auth = web_auth.UserManager(root / ".web_auth")
    sessions = web_auth.SessionManager(root / ".web_auth", require_existing_user=True)
    cookie = sessions.create_session("jack")
    assert sessions.validate_session(cookie) == "jack"
    monkeypatch.setenv("ELESYNC_PASSPHRASE", OLD)
    args = ["--vault", str(root)]
    assert cli.main(args + ["add", "synthetic note"]) == 0
    with MemoryStore(root, key=key) as store:
        store.create_project("test-recovery-project")
    backup = str(tmp_path / "before.eleb")
    assert cli.main(args + ["backup", backup]) == 0
    files = {f: f.read_bytes() for f in root.rglob("*.enc")}
    assert files
    path = root / crypto.META_FILE
    before = path.read_bytes()
    with pytest.raises(PermissionError):
        recovery.change(root, "A" * 52, save, new_password=NEW, repeat=NEW)
    with pytest.raises(ValueError):
        recovery.change(root, codes[0], lambda _: "invalid", new_password=NEW, repeat=NEW)
    with patch("os.replace", side_effect=OSError("interrupted")), pytest.raises(RuntimeError):
        recovery.change(root, codes[0], save, new_password=NEW, repeat=NEW)
    assert path.read_bytes() == before
    assert auth.authenticate("jack", OLD)
    assert recovery.change(root, codes[0], save, new_password=NEW, repeat=NEW) == key
    assert all(f.read_bytes() == prior for f, prior in files.items())
    assert not auth.authenticate("jack", OLD)
    assert auth.authenticate("jack", NEW)
    assert sessions.validate_session(cookie) is None
    with pytest.raises(PermissionError):
        recovery.change(root, codes[0], save, new_password=OLD, repeat=OLD)
    assert cli.main(args + ["stats"]) != 0
    monkeypatch.setenv("ELESYNC_PASSPHRASE", NEW)
    assert cli.main(args + ["stats"]) == 0
    assert cli.main(args + ["restore", backup]) == 0
    newer = str(tmp_path / "after.eleb")
    assert cli.main(args + ["backup", newer]) == 0
    assert len(_restore_items_from_archive(newer)[0]) == 1
    assert recovery.change(root, NEW, save) == key
    assert recovery.change(root, codes[-1], save, new_password=OLD, repeat=OLD) == key
    for f in tmp_path.rglob("*"):
        if f.is_file():
            assert all(value.encode() not in f.read_bytes() for value in [OLD, NEW, *codes])


def test_cancel_before_publication(tmp_path):
    with pytest.raises(ValueError):
        first_run.initialize(tmp_path / "fresh", "jack", OLD, OLD, confirm_key=lambda _: "bad")
    assert not list(tmp_path.iterdir())


def test_desktop_recovery(tmp_path):
    saved = []
    root = tmp_path / "vault"
    key = first_run.initialize(
        root, "jack", OLD, OLD, confirm_key=lambda code: saved.append(code) or code
    )
    replies = iter(["incorrect", saved[0], NEW, NEW])

    def respond(title, label, **kwargs):
        if label.startswith("Re-enter"):
            return saved[-1]
        return next(replies)

    def remember(title, message, **kwargs):
        saved.append(message.split()[-1])

    with (
        patch("tkinter.Tk"),
        patch("tkinter.simpledialog.askstring", side_effect=respond),
        patch("tkinter.messagebox.askyesno", return_value=True),
        patch("tkinter.messagebox.showinfo", side_effect=remember),
    ):
        assert first_run.desktop_key(root, create=False) == key
    assert len(saved) == 2 and saved[0] != saved[1]
    assert web_auth.UserManager(root / ".web_auth").authenticate("jack", NEW)


def test_enroll_existing_owner(tmp_path):
    saved = []
    root = tmp_path / "vault"
    key = first_run.initialize(root, "jack", OLD, OLD)

    def confirm(code):
        saved.append(code)
        return code

    assert recovery.change(root, OLD, confirm) == key
    assert recovery.change(root, saved[0], confirm, new_password=NEW, repeat=NEW) == key
    assert web_auth.UserManager(root / ".web_auth").authenticate("jack", NEW)
