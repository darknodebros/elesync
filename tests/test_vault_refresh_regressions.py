"""Regressions for the 1.24.82 vault transaction layer.

* Windows refuses ``os.fsync`` on a read-only handle (EBADF). A project-scoped
  save used to fsync the note and manifest through ``open(path, "rb")``, fail,
  fail again in recovery, and leave a journal that locked every later call.
  ``_strict_fsync`` reproduces that rule on POSIX so CI catches it too.
* An encrypted vault used to decrypt and re-embed every note on *every* store
  call, and any unreadable note or sync-conflict copy made every call fail.
"""

from __future__ import annotations

import errno
import logging
import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from elesync import crypto
from elesync.models import MemoryItem
from elesync.service import MemoryService
from elesync.store import MemoryStore, VaultRecoveryRequired
from tests.test_encryption import _key, _run

_real_fsync = os.fsync


def _strict_fsync(fd):
    """Behave like Windows: fsync of a regular file needs a writable handle."""
    if not isinstance(fd, int):
        fd = fd.fileno()
    if os.name != "nt":
        import fcntl

        is_dir = stat.S_ISDIR(os.fstat(fd).st_mode)
        read_only = fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == os.O_RDONLY
        if read_only and not is_dir:
            raise OSError(errno.EBADF, "Bad file descriptor")
    return _real_fsync(fd)


class TestProjectWriteWithStrictFsync(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self.tmp.name)
        patcher = mock.patch("os.fsync", _strict_fsync)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_project_scoped_remember_keeps_the_vault_usable(self) -> None:
        store = MemoryStore(self.vault)
        try:
            project = store.create_project("Japan trip")
            svc = MemoryService(store, project_id=project["id"])

            self.assertIn("Saved", svc.remember("Book the Kyoto ryokan", source="claude"))

            self.assertFalse((self.vault / ".project-write.json").exists())
            self.assertEqual(store.count(), 1)
            contents = [item.content for item in store.project_memories(project["id"])]
            self.assertEqual(contents, ["Book the Kyoto ryokan"])
        finally:
            store.close()

        reopened = MemoryStore(self.vault)
        try:
            self.assertEqual(reopened.count(), 1)
        finally:
            reopened.close()

    def test_recovery_completes_an_attached_journalled_write(self) -> None:
        store = MemoryStore(self.vault)
        try:
            project = store.create_project("Japan trip")
            item = MemoryItem(content="Pack the rail pass", source="claude", type="fact")
            with store.project_write_lock():
                store._begin_project_write(item, project["id"])
                store.upsert_status(item)
                store.add_to_project(project["id"], item.id)
            # Crash before the files were synced and the journal cleared.
            self.assertTrue((self.vault / ".project-write.json").exists())
        finally:
            store.close()

        reopened = MemoryStore(self.vault)
        try:
            self.assertFalse((self.vault / ".project-write.json").exists())
            self.assertEqual(reopened.count(), 1)
            self.assertEqual(len(reopened.project_memories(project["id"])), 1)
        finally:
            reopened.close()


class CountingEmbedder:
    def __init__(self) -> None:
        self.calls = 0

    def embed_one(self, text: str) -> list[float]:
        self.calls += 1
        return [float(len(text) % 7), 1.0]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_one(text) for text in texts]


@unittest.skipUnless(crypto.available(), "PyNaCl not installed")
class TestEncryptedVaultRefresh(unittest.TestCase):
    PASS = "correct horse battery staple"
    SEED = ("Alex lives in Westbrook", "Has a younger sister", "Runs the Helios project")

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self.tmp.name)
        seed = MemoryStore(self.vault)
        for content in self.SEED:
            seed.upsert(MemoryItem(content=content, source="claude", type="fact"))
        seed.close()
        self.assertEqual(_run(["--vault", str(self.vault), "encrypt"], self.PASS), 0)
        self.key = _key(self.vault, self.PASS)
        self.embedder = CountingEmbedder()
        self.store = MemoryStore(self.vault, embedder=self.embedder, key=self.key)

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def _notes(self) -> list[Path]:
        return sorted((self.vault / "notes").glob("*.md.enc"))

    def test_reads_do_not_re_embed_an_unchanged_vault(self) -> None:
        after_open = self.embedder.calls
        for _ in range(5):
            self.assertEqual(self.store.count(), len(self.SEED))
        self.store.search("Helios")
        self.assertEqual(self.embedder.calls - after_open, 1)  # the search query only

    def test_own_write_is_embedded_once(self) -> None:
        after_open = self.embedder.calls
        self.store.upsert(MemoryItem(content="Enjoys hiking", source="claude", type="fact"))
        self.assertEqual(self.store.count(), len(self.SEED) + 1)
        self.assertEqual(self.store.count(), len(self.SEED) + 1)
        self.assertEqual(self.embedder.calls - after_open, 1)

    def test_write_from_another_handle_is_picked_up(self) -> None:
        other = MemoryStore(self.vault, key=self.key)
        other.upsert(MemoryItem(content="Learning Japanese", source="claude", type="fact"))
        other.close()

        self.assertEqual(self.store.count(), len(self.SEED) + 1)
        found = [item.content for item in self.store.search("Japanese")]
        self.assertIn("Learning Japanese", found)

    def test_note_deleted_on_disk_leaves_the_index(self) -> None:
        self._notes()[0].unlink()
        self.assertEqual(self.store.count(), len(self.SEED) - 1)

    def test_one_unreadable_note_is_skipped_not_fatal(self) -> None:
        self._notes()[0].write_bytes(b"not a valid ciphertext")
        with self.assertLogs("elesync.store", level=logging.WARNING):
            self.assertEqual(self.store.count(), len(self.SEED) - 1)
        self.store.upsert(MemoryItem(content="Still writable", source="claude", type="fact"))
        self.assertEqual(self.store.count(), len(self.SEED))

    def test_sync_conflict_copy_is_skipped_not_fatal(self) -> None:
        original = self._notes()[0]
        shutil.copy(
            original, original.with_name(original.name.replace(".md.enc", " (conflict).md.enc"))
        )
        with self.assertLogs("elesync.store", level=logging.WARNING):
            self.assertEqual(self.store.count(), len(self.SEED))
        self.assertEqual(self.store.count(), len(self.SEED))

    def test_conflict_copy_takes_over_when_the_original_is_removed(self) -> None:
        original = self._notes()[0]
        copy = original.with_name(original.name.replace(".md.enc", " (conflict).md.enc"))
        shutil.copy(original, copy)
        with self.assertLogs("elesync.store", level=logging.WARNING):
            self.store.count()
        original.unlink()
        self.assertEqual(self.store.count(), len(self.SEED))

    def test_blocked_encrypted_vault_still_opens_for_reading(self) -> None:
        project = self.store.create_project("Japan trip")
        item = MemoryItem(content="Half-saved secret", source="claude", type="fact")
        with self.store.project_write_lock():
            self.store._begin_project_write(item, project["id"])
            self.store.upsert_status(item)
        note = self.store._note_path(item.id)
        self.store.close()
        text = crypto.decrypt(self.key, note.read_bytes()) + b" edited"
        note.write_bytes(crypto.encrypt(self.key, text))

        self.store = MemoryStore(self.vault, embedder=self.embedder, key=self.key)
        self.assertIsInstance(self.store.recovery_required, VaultRecoveryRequired)
        self.assertEqual(self.store.count(), len(self.SEED) + 1)
        self.assertEqual(self.store.count(), len(self.SEED) + 1)
        with self.assertRaises(VaultRecoveryRequired):
            self.store.upsert(MemoryItem(content="Blocked", source="claude", type="fact"))
        self.assertTrue(self.store._project_journal_path().exists())


class TestFailedJournalRecoveryGuide(unittest.TestCase):
    """A journal that fails closed points at docs/vault-recovery.md, and its steps work."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name)
        store = MemoryStore(self.vault)
        try:
            self.project = store.create_project("Japan trip")
            self.item = MemoryItem(content="Half-saved project note", source="claude", type="fact")
            with store.project_write_lock():
                store._begin_project_write(self.item, self.project["id"])
                store.upsert_status(self.item)
            self.note = store._note_path(self.item.id)
            self.journal = store._project_journal_path()
        finally:
            store.close()
        # Edited in Obsidian before recovery ran: EleSync must not guess.
        self.note.write_text(self.note.read_text(encoding="utf-8") + "\nedited", encoding="utf-8")

    def test_reads_continue_and_writes_link_the_recovery_guide(self) -> None:
        store = MemoryStore(self.vault)
        try:
            self.assertIsInstance(store.recovery_required, VaultRecoveryRequired)
            self.assertEqual(store.count(), 1)
            # Served from the index as it was; the edit shows after step 8 (reindex).
            self.assertEqual(store.get(self.item.id).content, self.item.content)
            self.assertEqual([p["id"] for p in store.projects()], [self.project["id"]])
            self.assertTrue(store.project_snapshot()["projects"])  # backups still work

            with self.assertRaises(VaultRecoveryRequired) as caught:
                store.upsert(MemoryItem(content="Blocked save", source="claude", type="fact"))
            message = str(caught.exception)
            self.assertIn("journalled note changed", message)
            self.assertIn("docs/vault-recovery.md", message)
            self.assertIsInstance(caught.exception, RuntimeError)
            self.assertIsInstance(caught.exception, ValueError)
            with self.assertRaises(VaultRecoveryRequired):
                MemoryService(store, project_id=self.project["id"]).remember("Blocked too")
            self.assertEqual(store.count(), 1)
        finally:
            store.close()
        self.assertTrue(self.journal.exists())
        self.assertTrue(self.note.exists())

    def test_saves_resume_once_the_journal_is_moved_aside(self) -> None:
        store = MemoryStore(self.vault)
        try:
            self.assertIsNotNone(store.recovery_required)
            self.journal.rename(Path(self.tmp.name + "-journal-aside.json"))
            self.addCleanup(Path(self.tmp.name + "-journal-aside.json").unlink, True)

            store.upsert(MemoryItem(content="Saved after recovery", source="claude", type="fact"))

            self.assertIsNone(store.recovery_required)
            self.assertEqual(store.count(), 2)
        finally:
            store.close()

    def test_read_only_methods_exist(self) -> None:
        from elesync.store import READ_ONLY_METHODS

        missing = sorted(name for name in READ_ONLY_METHODS if not hasattr(MemoryStore, name))
        self.assertEqual(missing, [])

    def test_guide_steps_keep_the_memory_and_reopen_the_vault(self) -> None:
        aside = Path(self.tmp.name + "-aside")
        aside.mkdir()
        self.addCleanup(shutil.rmtree, aside, True)
        shutil.move(str(self.journal), str(aside / self.journal.name))  # step 6

        store = MemoryStore(self.vault)
        try:
            store.reindex()  # step 8
            self.assertEqual(store.count(), 1)
            self.assertIn("edited", store.get(self.item.id).content)
            store.add_to_project(self.project["id"], self.item.id)  # step 9
            self.assertEqual(len(store.project_memories(self.project["id"])), 1)
        finally:
            store.close()


class TestRecoveryNeedsAValidManifest(unittest.TestCase):
    """Read-only mode must never let recovery act on project tables it cannot trust.

    With a pending journal and no readable manifest, recovery would see no
    project membership, treat the half-saved note as unattached and delete it.
    """

    PASS = "correct horse battery staple"

    def _half_saved_vault(self, encrypted: bool):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        vault = Path(tmp.name)
        key = None
        if encrypted:
            seed = MemoryStore(vault)
            seed.upsert(MemoryItem(content="Seed memory", source="claude", type="fact"))
            seed.close()
            self.assertEqual(_run(["--vault", str(vault), "encrypt"], self.PASS), 0)
            key = _key(vault, self.PASS)
        store = MemoryStore(vault, key=key)
        try:
            project = store.create_project("Japan trip")
            item = MemoryItem(content="Unchanged half-saved note", source="claude", type="fact")
            with store.project_write_lock():
                store._begin_project_write(item, project["id"])
                store.upsert_status(item)
            paths = (store._note_path(item.id), store._project_journal_path())
            manifest = store._projects_path()
        finally:
            store.close()
        return vault, key, paths, manifest

    def _assert_reads_never_recover(self, vault, key, note, journal) -> None:
        store = MemoryStore(vault, key=key)
        try:
            self.assertIsInstance(store.recovery_required, VaultRecoveryRequired)
            for _ in range(3):
                store.count()
                store.projects()
            self.assertIn("manifest", str(store.recovery_required))
        finally:
            store.close()
        self.assertTrue(note.exists(), "recovery deleted the half-saved note")
        self.assertTrue(journal.exists())

    def test_missing_manifest_keeps_the_note(self) -> None:
        vault, key, (note, journal), manifest = self._half_saved_vault(encrypted=False)
        manifest.unlink()
        self._assert_reads_never_recover(vault, key, note, journal)
        self.assertFalse(manifest.exists())  # no empty manifest written either

    def test_damaged_manifest_keeps_the_note(self) -> None:
        vault, key, (note, journal), manifest = self._half_saved_vault(encrypted=False)
        manifest.write_text("{not json", encoding="utf-8")
        self._assert_reads_never_recover(vault, key, note, journal)

    @unittest.skipUnless(crypto.available(), "PyNaCl not installed")
    def test_encrypted_missing_manifest_keeps_the_note(self) -> None:
        vault, key, (note, journal), manifest = self._half_saved_vault(encrypted=True)
        manifest.unlink()
        self._assert_reads_never_recover(vault, key, note, journal)
        self.assertFalse(manifest.exists())

    @unittest.skipUnless(crypto.available(), "PyNaCl not installed")
    def test_encrypted_damaged_manifest_keeps_the_note(self) -> None:
        vault, key, (note, journal), manifest = self._half_saved_vault(encrypted=True)
        manifest.write_bytes(b"not a valid ciphertext")
        self._assert_reads_never_recover(vault, key, note, journal)


if __name__ == "__main__":
    unittest.main()
