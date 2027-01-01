"""Regression checks for encrypted-vault side files and credential handling."""

import base64
import io
import json
import zipfile
from unittest.mock import patch

import pytest

from elesync import auth, cli, first_run, normalize, templates, web
from elesync.service import MemoryService
from elesync.store import MemoryStore


def test_imports_stay_in_memory(tmp_path, monkeypatch):
    vault = tmp_path / "owner"
    password = "only-for-local-tests"
    key = first_run.initialize(vault, "owner", password, password, confirm_key=lambda code: code)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("nested.md", "synthetic nested payload")
    with MemoryStore(vault, key=key) as store:
        monkeypatch.setattr(web._state, "store", store)
        with (
            patch("tempfile.NamedTemporaryFile", side_effect=AssertionError),
            patch("tempfile.TemporaryDirectory", side_effect=AssertionError),
        ):
            web._api_import({"raw_text": "synthetic upload payload", "filename": "test.md"})
            web._api_import(
                {"filename": "test.zip", "raw_base64": base64.b64encode(buf.getvalue()).decode()}
            )
            assert store.stats()["total"] == 2
            with patch.object(normalize, "MAX_ARCHIVE_TOTAL_BYTES", 1), pytest.raises(ValueError):
                normalize.normalize_bytes("test.zip", buf.getvalue())
    assert all(b"synthetic" not in p.read_bytes() for p in vault.rglob("*") if p.is_file())


def test_encrypted_template_roundtrip(tmp_path, monkeypatch):
    vault = tmp_path / "vault"
    password = "synthetic-owner-credentials"
    key = first_run.initialize(vault, "user", password, password, confirm_key=lambda code: code)
    monkeypatch.setenv("ELESYNC_PASSPHRASE", password)
    args = ["--vault", str(vault)]
    assert cli.main(args + ["template", "new", "privateprobe", "--body", "secretprobe {who}"]) == 0
    path = templates.template_path(vault, "privateprobe", key)
    assert "privateprobe" not in path.name
    assert b"secretprobe" not in path.read_bytes()
    with pytest.raises(templates.TemplateError):
        templates.save(vault, templates.Template("wrong"))
    with MemoryStore(vault, key=key) as store:
        assert "privateprobe" in MemoryService(store).templates()
    backup = str(tmp_path / "sample.eleb")
    assert cli.main(args + ["backup", backup]) == 0
    assert cli.main(args + ["template", "remove", "privateprobe"]) == 0
    assert not path.exists()
    assert cli.main(args + ["restore", backup]) == 0
    assert templates.get(vault, "privateprobe", key).render({"who": "A"}) == "secretprobe A"
    assert not list(path.parent.glob("*.json"))
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(templates.TemplateError):
        templates.user_defined(vault, key)


def test_verifier_only(monkeypatch):
    monkeypatch.delenv("ELESYNC_TOKEN", raising=False)
    cfg = {}

    def save(data):
        cfg.update(data)
        return True

    raw = auth.issue_token(cfg, save)
    assert raw not in json.dumps(cfg)
    verifier = auth.get_configured_token(cfg)
    assert auth.verify_token(raw, verifier)
    assert not auth.verify_token(verifier.digest, verifier)
    changed = auth.issue_token(cfg, save, force=True)
    assert not auth.verify_token(raw, auth.get_configured_token(cfg))
    assert auth.verify_token(changed, auth.get_configured_token(cfg))
    with pytest.raises(OSError):
        auth.issue_token(cfg, lambda data: False, force=True)
    assert auth.verify_token(changed, auth.get_configured_token(cfg))
