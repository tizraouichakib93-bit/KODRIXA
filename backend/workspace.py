"""Per-user project and code persistence for KODRIXA (shares the auth SQLite DB)."""
import os
import sqlite3
import time
from contextlib import contextmanager

MAX_TITLE = 120
MAX_DESCRIPTION = 20000
MAX_CODE = 256 * 1024
MAX_PROJECTS = 200


class WorkspaceError(Exception):
    pass


class WorkspaceConflict(WorkspaceError):
    pass


class WorkspaceStore:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), mode=0o700, exist_ok=True)
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL,
                    code TEXT NOT NULL DEFAULT '',
                    version INTEGER NOT NULL DEFAULT 1,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS projects_user_updated
                    ON projects(user_id, updated_at DESC, id DESC);
                CREATE TABLE IF NOT EXISTS project_revisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    version INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    language TEXT NOT NULL,
                    code TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    UNIQUE(project_id, version)
                );
                CREATE INDEX IF NOT EXISTS project_revisions_project
                    ON project_revisions(project_id, version DESC);
            """)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA synchronous=NORMAL")
        return db

    @contextmanager
    def _db(self):
        db = self._connect()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _validate(title, description, language, code):
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > MAX_TITLE:
            raise WorkspaceError("Project title must contain 1–120 characters.")
        if not isinstance(description, str) or len(description) > MAX_DESCRIPTION:
            raise WorkspaceError("Project description is too long.")
        if not isinstance(language, str) or not language.strip() or len(language) > 40:
            raise WorkspaceError("A valid programming language is required.")
        if not isinstance(code, str) or len(code.encode("utf-8")) > MAX_CODE:
            raise WorkspaceError("Code is too large (256 KB maximum).")
        return title.strip(), description, language.strip().lower(), code

    @staticmethod
    def _project(row):
        if row is None:
            return None
        return {
            "id": row["id"], "title": row["title"], "description": row["description"],
            "language": row["language"], "code": row["code"], "version": row["version"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
        }

    def list_projects(self, user_id):
        with self._db() as db:
            rows = db.execute(
                "SELECT id,title,language,version,created_at,updated_at "
                "FROM projects WHERE user_id=? ORDER BY updated_at DESC,id DESC LIMIT ?",
                (user_id, MAX_PROJECTS),
            ).fetchall()
        return [{
            "id": row["id"], "title": row["title"], "language": row["language"],
            "version": row["version"], "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        } for row in rows]

    def get_project(self, user_id, project_id):
        with self._db() as db:
            row = db.execute(
                "SELECT id,title,description,language,code,version,created_at,updated_at "
                "FROM projects WHERE id=? AND user_id=?", (project_id, user_id)
            ).fetchone()
        return self._project(row)

    def save_project(self, user_id, payload):
        title, description, language, code = self._validate(
            payload.get("title"), payload.get("description", ""),
            payload.get("language"), payload.get("code", ""),
        )
        project_id = payload.get("id")
        expected = payload.get("version")
        now = int(time.time())
        with self._db() as db:
            if project_id is None:
                count = db.execute(
                    "SELECT COUNT(*) FROM projects WHERE user_id=?", (user_id,)
                ).fetchone()[0]
                if count >= MAX_PROJECTS:
                    raise WorkspaceError("Project limit reached.")
                cur = db.execute(
                    "INSERT INTO projects(user_id,title,description,language,code,version,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,1,?,?)",
                    (user_id, title, description, language, code, now, now),
                )
                project_id = cur.lastrowid
                version = 1
            else:
                if isinstance(project_id, bool) or not isinstance(project_id, int) or project_id <= 0:
                    raise WorkspaceError("Invalid project identifier.")
                if isinstance(expected, bool) or not isinstance(expected, int) or expected < 1:
                    raise WorkspaceError("A project version is required to prevent overwriting newer edits.")
                current = db.execute(
                    "SELECT version FROM projects WHERE id=? AND user_id=?", (project_id, user_id)
                ).fetchone()
                if current is None:
                    raise WorkspaceError("Project not found.")
                if current["version"] != expected:
                    raise WorkspaceConflict("This project changed elsewhere. Reload it before saving again.")
                version = expected + 1
                changed = db.execute(
                    "UPDATE projects SET title=?,description=?,language=?,code=?,version=?,updated_at=? "
                    "WHERE id=? AND user_id=? AND version=?",
                    (title, description, language, code, version, now, project_id, user_id, expected),
                ).rowcount
                if changed != 1:
                    raise WorkspaceConflict("This project changed elsewhere. Reload it before saving again.")
            db.execute(
                "INSERT INTO project_revisions(project_id,user_id,version,title,description,language,code,created_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (project_id, user_id, version, title, description, language, code, now),
            )
            db.execute(
                "DELETE FROM project_revisions WHERE project_id=? AND version <= "
                "(SELECT MAX(version)-100 FROM project_revisions WHERE project_id=?)",
                (project_id, project_id),
            )
            row = db.execute(
                "SELECT id,title,description,language,code,version,created_at,updated_at "
                "FROM projects WHERE id=? AND user_id=?", (project_id, user_id)
            ).fetchone()
        return self._project(row)

    def get_revision(self, user_id, project_id, version):
        with self._db() as db:
            row = db.execute(
                "SELECT r.version,r.title,r.description,r.language,r.code,r.created_at "
                "FROM project_revisions r JOIN projects p ON p.id=r.project_id "
                "WHERE r.project_id=? AND r.user_id=? AND p.user_id=? AND r.version=?",
                (project_id, user_id, user_id, version),
            ).fetchone()
        return dict(row) if row else None

    def delete_project(self, user_id, project_id):
        with self._db() as db:
            return db.execute(
                "DELETE FROM projects WHERE id=? AND user_id=?", (project_id, user_id)
            ).rowcount == 1

    def list_revisions(self, user_id, project_id):
        with self._db() as db:
            rows = db.execute(
                "SELECT r.version,r.title,r.language,r.created_at FROM project_revisions r "
                "JOIN projects p ON p.id=r.project_id "
                "WHERE r.project_id=? AND r.user_id=? AND p.user_id=? "
                "ORDER BY r.version DESC LIMIT 50",
                (project_id, user_id, user_id),
            ).fetchall()
        return [dict(row) for row in rows]
