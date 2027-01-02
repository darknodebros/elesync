import os
from unittest.mock import patch

import pytest

from elesync import archive, cli, crypto, first_run, web
from elesync.store import MemoryStore
from elesync.web_auth import UserManager

PASSWORD = "synthetic-only-peacock-57"
NOTE = "sapphire-lantern-9983"


def test_owner(tmp_path, monkeypatch):
    root = tmp_path / "new"
    key = first_run.initialize(root, "jack", PASSWORD, PASSWORD)
    auth = UserManager(root / ".web_auth")
    assert auth.authenticate("jack", PASSWORD)
    assert not auth.authenticate("jack", "incorrect")
    with pytest.raises(ValueError):
        auth.remove_user("jack")
    with pytest.raises(PermissionError):
        MemoryStore(root, key=os.urandom(32))
    with MemoryStore(root, key=key) as store:
        assert store.db_path == ":memory:"
        assert store.db.execute("PRAGMA temp_store").fetchone()[0] == 2
    monkeypatch.setenv("ELESYNC_PASSPHRASE", PASSWORD)
    args = ["--vault", str(root)]
    assert cli.main(args + ["add", NOTE]) == 0
    assert cli.main(args + ["search", "sapphire"]) == 0
    assert cli.main(args + ["backup", str(tmp_path / "backup.ele")]) == 0
    assert NOTE in str(archive.read(tmp_path / "backup.ele", key=key))
    with MemoryStore(root, key=key) as unlocked:
        with (
            patch.object(web._state, "store", unlocked),
            patch("elesync.backups.resolve_dir", return_value=tmp_path / "managed"),
        ):
            saved = web._api_backup_now()
            assert NOTE in str(archive.read(saved["path"], key=key))
    assert cli.main(args + ["decrypt"]) != 0
    assert list((root / "notes").glob("*.md.enc"))
    assert not list(root.glob("index.db*"))
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert NOTE.encode() not in path.read_bytes()
            assert PASSWORD.encode() not in path.read_bytes()
    (root / ".owner-vault").unlink()
    with pytest.raises(PermissionError):
        MemoryStore(root, key=key)
    assert cli.main(args + ["decrypt"]) != 0
    (root / ".owner-vault").touch()
    (root / crypto.META_FILE).unlink()
    with pytest.raises(PermissionError):
        MemoryStore(root)


def test_failed_creation(tmp_path):
    root = tmp_path / "new"
    with pytest.raises(ValueError):
        first_run.initialize(root, "jack", PASSWORD, "bad")
    with patch.object(crypto, "write_meta", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            first_run.initialize(root, "jack", PASSWORD, PASSWORD)
    assert not list(tmp_path.iterdir())
    root.mkdir()
    (root / "existing").write_text("unchanged")
    with pytest.raises(ValueError):
        first_run.initialize(root, "jack", PASSWORD, PASSWORD)
    assert (root / "existing").read_text() == "unchanged"


def test_desktop(tmp_path):
    with (
        patch("tkinter.Tk"),
        patch("tkinter.messagebox.showinfo"),
        patch("elesync.recovery.issue", return_value=os.urandom(32)),
        patch(
            "tkinter.simpledialog.askstring",
            side_effect=["owner", PASSWORD, PASSWORD, PASSWORD, None],
        ),
    ):
        key = first_run.desktop_key(tmp_path, create=True)
        assert first_run.desktop_key(tmp_path, create=False) == key
        with pytest.raises(InterruptedError):
            first_run.desktop_key(tmp_path, create=False)
