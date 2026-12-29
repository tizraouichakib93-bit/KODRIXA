import os
import pathlib
import sqlite3
import tempfile
import unittest

from backend.auth import AuthStore
from backend.workspace import WorkspaceConflict, WorkspaceError, WorkspaceStore


class WorkspaceStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        path = str(pathlib.Path(self.temp.name) / "kodrixa.sqlite3")
        self.auth = AuthStore(path)
        self.store = WorkspaceStore(path)
        self.alice = self.auth.register("alice@example.com", "SecurePassword123")
        self.bob = self.auth.register("bob@example.com", "SecurePassword123")

    def tearDown(self):
        self.temp.cleanup()

    def payload(self, **extra):
        value = {"title": "My project", "description": "A demo", "language": "python", "code": "print('hi')"}
        value.update(extra)
        return value

    def test_project_and_revisions_are_saved_for_owner(self):
        project = self.store.save_project(self.alice["id"], self.payload())
        self.assertEqual(project["version"], 1)
        updated = self.store.save_project(
            self.alice["id"], self.payload(id=project["id"], version=1, code="print('hello')")
        )
        self.assertEqual(updated["version"], 2)
        self.assertEqual(self.store.get_project(self.alice["id"], project["id"])["code"], "print('hello')")
        self.assertEqual([r["version"] for r in self.store.list_revisions(self.alice["id"], project["id"])], [2, 1])
        summary = self.store.list_projects(self.alice["id"])[0]
        self.assertNotIn("code", summary)
        self.assertEqual(summary["version"], 2)
        self.assertEqual(self.store.get_revision(self.alice["id"], project["id"], 1)["code"], "print('hi')")
        self.assertIsNone(self.store.get_revision(self.bob["id"], project["id"], 1))

    def test_users_cannot_read_update_or_delete_another_users_project(self):
        project = self.store.save_project(self.alice["id"], self.payload())
        self.assertIsNone(self.store.get_project(self.bob["id"], project["id"]))
        self.assertFalse(self.store.delete_project(self.bob["id"], project["id"]))
        with self.assertRaises(WorkspaceError):
            self.store.save_project(self.bob["id"], self.payload(id=project["id"], version=1))

    def test_stale_version_is_rejected(self):
        project = self.store.save_project(self.alice["id"], self.payload())
        self.store.save_project(self.alice["id"], self.payload(id=project["id"], version=1, code="new"))
        with self.assertRaises(WorkspaceConflict):
            self.store.save_project(self.alice["id"], self.payload(id=project["id"], version=1, code="stale"))

    def test_limits_are_validated(self):
        with self.assertRaises(WorkspaceError):
            self.store.save_project(self.alice["id"], self.payload(title=" "))
        with self.assertRaises(WorkspaceError):
            self.store.save_project(self.alice["id"], self.payload(code="x" * (256 * 1024 + 1)))

    @unittest.skipUnless(os.name == "posix", "POSIX file permissions are required")
    def test_auth_database_files_are_private_without_changing_parent_directory(self):
        parent = pathlib.Path(self.temp.name) / "app-data"
        parent.mkdir(mode=0o755)
        parent.chmod(0o755)
        path = str(parent / "private.sqlite3")
        AuthStore(path)
        self.assertEqual(parent.stat().st_mode & 0o777, 0o755)
        self.assertEqual(pathlib.Path(path).stat().st_mode & 0o777, 0o600)
        db = sqlite3.connect(path)
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE sidecar_check (value TEXT)")
            db.execute("INSERT INTO sidecar_check VALUES ('private')")
            for suffix in ("-wal", "-shm"):
                sidecar = pathlib.Path(path + suffix)
                if sidecar.exists():
                    self.assertEqual(sidecar.stat().st_mode & 0o777, 0o600)
        finally:
            db.close()

    @unittest.skipUnless(os.name == "posix", "POSIX file permissions are required")
    def test_auth_rejects_non_sticky_group_writable_database_directory(self):
        parent = pathlib.Path(self.temp.name) / "shared-writable"
        parent.mkdir(mode=0o775)
        parent.chmod(0o775)
        with self.assertRaisesRegex(RuntimeError, "group/world writable"):
            AuthStore(str(parent / "private.sqlite3"))


if __name__ == "__main__":
    unittest.main()
