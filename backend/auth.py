"""Small, stdlib-only account/session store for KODRIXA.

For production, place the app behind HTTPS and set KODRIXA_COOKIE_SECURE=1.
The SQLite database must live on persistent private storage, outside the web root.
"""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager

SCRYPT_N = 1 << 14
SCRYPT_R = 8
SCRYPT_P = 1
SESSION_TTL = 7 * 24 * 60 * 60
DUMMY_SALT = b"KODRIXA-DUMMY-SALT"
EMAIL_RE = re.compile(r"^[^\s@]{1,64}@[^\s@]{1,255}\.[^\s@]{2,63}$")


class AuthError(Exception):
    pass


class AuthStore:
    def __init__(self, path):
        self.path = path
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, mode=0o700, exist_ok=True)
        with self._db() as db:
            # WAL lets concurrent request threads read while a short write is active.
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    password_hash BLOB NOT NULL,
                    password_salt BLOB NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    csrf_token TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);
                CREATE INDEX IF NOT EXISTS sessions_user_created ON sessions(user_id, created_at DESC);
            """)
        try:
            os.chmod(self.path, 0o600)
            if os.name == "posix" and (os.stat(self.path).st_mode & 0o077):
                raise RuntimeError("KODRIXA database permissions are not private (expected mode 0600).")
        except OSError as exc:
            if os.name == "posix":
                raise RuntimeError("Cannot enforce private permissions on the KODRIXA database.") from exc

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 10000")
        # synchronous is connection-scoped in SQLite, so apply it to every
        # request connection rather than only the initialization connection.
        db.execute("PRAGMA synchronous = NORMAL")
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
    def _password(password, salt):
        return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N,
                              r=SCRYPT_R, p=SCRYPT_P, dklen=64)

    @staticmethod
    def validate_credentials(email, password):
        if not isinstance(email, str) or not EMAIL_RE.fullmatch(email.strip()):
            raise AuthError("Enter a valid email address.")
        if not isinstance(password, str) or len(password) < 12 or len(password) > 128:
            raise AuthError("Password must be between 12 and 128 characters.")
        if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
            raise AuthError("Password must contain at least one letter and one number.")
        return email.strip().lower()

    def register(self, email, password):
        email = self.validate_credentials(email, password)
        salt = secrets.token_bytes(16)
        digest = self._password(password, salt)
        try:
            with self._db() as db:
                cur = db.execute(
                    "INSERT INTO users(email,password_hash,password_salt,created_at) VALUES(?,?,?,?)",
                    (email, digest, salt, int(time.time())),
                )
                return {"id": cur.lastrowid, "email": email}
        except sqlite3.IntegrityError:
            raise AuthError("An account with this email already exists.")

    def authenticate(self, email, password):
        if not isinstance(email, str) or not isinstance(password, str):
            return None
        email = email.strip().lower()
        if not email or len(email) > 320 or len(password) > 128:
            return None
        with self._db() as db:
            row = db.execute("SELECT id,email,password_hash,password_salt FROM users WHERE email=?",
                             (email,)).fetchone()
        if row is None:
            # Perform comparable password work to reduce account-enumeration timing leaks.
            self._password(password, DUMMY_SALT)
            return None
        candidate = self._password(password, row["password_salt"])
        if not hmac.compare_digest(candidate, row["password_hash"]):
            return None
        return {"id": row["id"], "email": row["email"]}

    def create_session(self, user_id):
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        now = int(time.time())
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            # Bound session growth if a user repeatedly signs in on new devices.
            db.execute(
                "DELETE FROM sessions WHERE user_id=? AND token_hash IN ("
                "SELECT token_hash FROM sessions WHERE user_id=? "
                "ORDER BY created_at DESC LIMIT -1 OFFSET 9)",
                (user_id, user_id),
            )
            db.execute(
                "INSERT INTO sessions(token_hash,user_id,csrf_token,expires_at,created_at) VALUES(?,?,?,?,?)",
                (hashlib.sha256(token.encode()).hexdigest(), user_id, csrf, now + SESSION_TTL, now),
            )
        return token, csrf

    def get_session(self, token):
        if not token or len(token) > 256:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self._db() as db:
            row = db.execute(
                "SELECT users.id,users.email,sessions.csrf_token,sessions.expires_at "
                "FROM sessions JOIN users ON users.id=sessions.user_id "
                "WHERE sessions.token_hash=? AND sessions.expires_at>?",
                (digest, int(time.time())),
            ).fetchone()
        if row is None:
            return None
        return {"user": {"id": row["id"], "email": row["email"]},
                "csrf": row["csrf_token"], "expires_at": row["expires_at"]}

    def delete_session(self, token):
        if token:
            digest = hashlib.sha256(token.encode()).hexdigest()
            with self._db() as db:
                db.execute("DELETE FROM sessions WHERE token_hash=?", (digest,))
