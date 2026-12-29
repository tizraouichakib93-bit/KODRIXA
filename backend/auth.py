"""Account, MFA, password-recovery and session storage for KODRIXA.

Passwords and one-time recovery values are never stored in plaintext. TOTP
secrets are encrypted with a dedicated Fernet key held outside the database.
"""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager

try:
    from .security_features import (
        decrypt_totp_secret, encrypt_totp_secret, new_totp_secret, verify_totp,
    )
except ImportError:
    from security_features import (
        decrypt_totp_secret, encrypt_totp_secret, new_totp_secret, verify_totp,
    )

SCRYPT_N = 1 << 14
SCRYPT_R = 8
SCRYPT_P = 1
SESSION_TTL = 7 * 24 * 60 * 60
MFA_CHALLENGE_TTL = 5 * 60
PASSWORD_RESET_TTL = 30 * 60
DUMMY_SALT = b"KODRIXA-DUMMY-SALT"
EMAIL_RE = re.compile(r"^[^\s@]{1,64}@[^\s@]{1,255}\.[^\s@]{2,63}$")


class AuthError(Exception):
    pass


class AuthStore:
    def __init__(self, path):
        self.path = path
        parent = os.path.dirname(os.path.abspath(path))
        # SQLite WAL/SHM sidecars can contain account and project data.
        # A restrictive umask protects their creation without changing the
        # permissions of an existing source-code or home directory.
        if os.name == "posix":
            os.umask(0o077)
        os.makedirs(parent, mode=0o700, exist_ok=True)
        if os.name == "posix":
            parent_stat = os.stat(parent)
            if parent_stat.st_mode & 0o022 and not parent_stat.st_mode & 0o1000:
                raise RuntimeError("KODRIXA database directory must not be group/world writable unless it is sticky.")
            # Correct permissions on an existing database and sidecars before
            # SQLite opens them, not only after schema initialization.
            for suffix in ("", "-wal", "-shm"):
                candidate = self.path + suffix
                if os.path.exists(candidate):
                    os.chmod(candidate, 0o600)
        with self._db() as db:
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
                CREATE TABLE IF NOT EXISTS mfa_challenges (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS mfa_challenges_expiry ON mfa_challenges(expires_at);
                CREATE TABLE IF NOT EXISTS mfa_backup_codes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    code_salt BLOB NOT NULL,
                    code_hash BLOB NOT NULL,
                    used_at INTEGER,
                    created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS mfa_backup_user ON mfa_backup_codes(user_id, used_at);
                CREATE TABLE IF NOT EXISTS password_reset_tokens (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS password_reset_expiry ON password_reset_tokens(expires_at);
            """)
            # In-place, backwards-compatible migration for existing accounts.
            columns = {row["name"] for row in db.execute("PRAGMA table_info(users)").fetchall()}
            if "mfa_secret_encrypted" not in columns:
                db.execute("ALTER TABLE users ADD COLUMN mfa_secret_encrypted TEXT")
            if "mfa_enabled" not in columns:
                db.execute("ALTER TABLE users ADD COLUMN mfa_enabled INTEGER NOT NULL DEFAULT 0")
            if "mfa_last_counter" not in columns:
                db.execute("ALTER TABLE users ADD COLUMN mfa_last_counter INTEGER NOT NULL DEFAULT -1")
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
        return hashlib.scrypt(
            password.encode("utf-8"), salt=salt,
            n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=64,
        )

    @staticmethod
    def validate_password(password):
        if not isinstance(password, str) or len(password) < 12 or len(password) > 128:
            raise AuthError("Password must be between 12 and 128 characters.")
        if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
            raise AuthError("Password must contain at least one letter and one number.")

    @classmethod
    def validate_credentials(cls, email, password):
        if not isinstance(email, str) or not EMAIL_RE.fullmatch(email.strip()):
            raise AuthError("Enter a valid email address.")
        cls.validate_password(password)
        return email.strip().lower()

    @staticmethod
    def _token_hash(token):
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _normalized_backup_code(code):
        if not isinstance(code, str):
            return ""
        return re.sub(r"[^A-Z0-9]", "", code.upper())

    @classmethod
    def _backup_digest(cls, code, salt):
        normalized = cls._normalized_backup_code(code)
        return hashlib.scrypt(
            normalized.encode("ascii", "ignore"), salt=salt,
            n=1 << 12, r=8, p=1, dklen=32,
        )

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
                return {"id": cur.lastrowid, "email": email, "mfa_enabled": False}
        except sqlite3.IntegrityError:
            raise AuthError("An account with this email already exists.")

    def authenticate(self, email, password):
        if not isinstance(email, str) or not isinstance(password, str):
            return None
        email = email.strip().lower()
        if not email or len(email) > 320 or len(password) > 128:
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT id,email,password_hash,password_salt,mfa_enabled FROM users WHERE email=?",
                (email,),
            ).fetchone()
        if row is None:
            self._password(password, DUMMY_SALT)
            return None
        candidate = self._password(password, row["password_salt"])
        if not hmac.compare_digest(candidate, row["password_hash"]):
            return None
        return {
            "id": row["id"], "email": row["email"],
            "mfa_enabled": bool(row["mfa_enabled"]),
        }

    def create_session(self, user_id):
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        now = int(time.time())
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            db.execute(
                "DELETE FROM sessions WHERE user_id=? AND token_hash IN ("
                "SELECT token_hash FROM sessions WHERE user_id=? "
                "ORDER BY created_at DESC LIMIT -1 OFFSET 9)",
                (user_id, user_id),
            )
            db.execute(
                "INSERT INTO sessions(token_hash,user_id,csrf_token,expires_at,created_at) VALUES(?,?,?,?,?)",
                (self._token_hash(token), user_id, csrf, now + SESSION_TTL, now),
            )
        return token, csrf

    def get_session(self, token):
        if not token or len(token) > 256:
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT users.id,users.email,users.mfa_enabled,sessions.csrf_token,sessions.expires_at "
                "FROM sessions JOIN users ON users.id=sessions.user_id "
                "WHERE sessions.token_hash=? AND sessions.expires_at>?",
                (self._token_hash(token), int(time.time())),
            ).fetchone()
        if row is None:
            return None
        return {
            "user": {
                "id": row["id"], "email": row["email"],
                "mfa_enabled": bool(row["mfa_enabled"]),
            },
            "csrf": row["csrf_token"], "expires_at": row["expires_at"],
        }

    def delete_session(self, token):
        if token:
            with self._db() as db:
                db.execute("DELETE FROM sessions WHERE token_hash=?", (self._token_hash(token),))

    def start_mfa_setup(self, user_id, encryption_key):
        secret = new_totp_secret()
        encrypted = encrypt_totp_secret(secret, encryption_key)
        with self._db() as db:
            row = db.execute("SELECT mfa_enabled FROM users WHERE id=?", (user_id,)).fetchone()
            if row is None:
                raise AuthError("Account not found.")
            if row["mfa_enabled"]:
                raise AuthError("Authenticator MFA is already enabled. Disable it before replacing the device.")
            db.execute(
                "UPDATE users SET mfa_secret_encrypted=?,mfa_last_counter=-1 WHERE id=?",
                (encrypted, user_id),
            )
        return secret

    def confirm_mfa_setup(self, user_id, code, encryption_key):
        with self._db() as db:
            row = db.execute(
                "SELECT mfa_secret_encrypted,mfa_enabled FROM users WHERE id=?", (user_id,)
            ).fetchone()
            if row is None or not row["mfa_secret_encrypted"] or row["mfa_enabled"]:
                raise AuthError("Start authenticator setup again.")
            secret = decrypt_totp_secret(row["mfa_secret_encrypted"], encryption_key)
            counter = verify_totp(secret, code)
            if counter is None:
                raise AuthError("The authenticator code is invalid or expired.")
            db.execute("DELETE FROM mfa_backup_codes WHERE user_id=?", (user_id,))
            codes = []
            now = int(time.time())
            for _ in range(10):
                raw = secrets.token_hex(16).upper()
                display = "-".join(raw[index:index + 4] for index in range(0, len(raw), 4))
                salt = secrets.token_bytes(16)
                db.execute(
                    "INSERT INTO mfa_backup_codes(user_id,code_salt,code_hash,created_at) VALUES(?,?,?,?)",
                    (user_id, salt, self._backup_digest(display, salt), now),
                )
                codes.append(display)
            db.execute(
                "UPDATE users SET mfa_enabled=1,mfa_last_counter=? WHERE id=?",
                (counter, user_id),
            )
            return codes

    def _verify_mfa_in_db(self, db, user_id, code, encryption_key):
        user = db.execute(
            "SELECT mfa_secret_encrypted,mfa_enabled,mfa_last_counter FROM users WHERE id=?",
            (user_id,),
        ).fetchone()
        if user is None or not user["mfa_enabled"] or not user["mfa_secret_encrypted"]:
            return False
        secret = decrypt_totp_secret(user["mfa_secret_encrypted"], encryption_key)
        counter = verify_totp(secret, code, minimum_counter=user["mfa_last_counter"])
        if counter is not None:
            changed = db.execute(
                "UPDATE users SET mfa_last_counter=? WHERE id=? AND mfa_enabled=1 AND mfa_last_counter<?",
                (counter, user_id, counter),
            ).rowcount
            return changed == 1

        normalized = self._normalized_backup_code(code)
        if len(normalized) != 32:
            return False
        rows = db.execute(
            "SELECT id,code_salt,code_hash FROM mfa_backup_codes WHERE user_id=? AND used_at IS NULL",
            (user_id,),
        ).fetchall()
        for backup in rows:
            candidate = self._backup_digest(normalized, backup["code_salt"])
            if hmac.compare_digest(candidate, backup["code_hash"]):
                changed = db.execute(
                    "UPDATE mfa_backup_codes SET used_at=? WHERE id=? AND used_at IS NULL",
                    (int(time.time()), backup["id"]),
                ).rowcount
                return changed == 1
        return False

    def verify_mfa(self, user_id, code, encryption_key):
        with self._db() as db:
            return self._verify_mfa_in_db(db, user_id, code, encryption_key)

    def create_mfa_challenge(self, user_id):
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with self._db() as db:
            db.execute("DELETE FROM mfa_challenges WHERE expires_at<=?", (now,))
            db.execute("DELETE FROM mfa_challenges WHERE user_id=?", (user_id,))
            db.execute(
                "INSERT INTO mfa_challenges(token_hash,user_id,expires_at,attempts,created_at) VALUES(?,?,?,?,?)",
                (self._token_hash(token), user_id, now + MFA_CHALLENGE_TTL, 0, now),
            )
        return token

    def complete_mfa_challenge(self, token, code, encryption_key):
        if not token or len(token) > 256:
            return None
        now = int(time.time())
        with self._db() as db:
            challenge = db.execute(
                "SELECT user_id,expires_at,attempts FROM mfa_challenges WHERE token_hash=?",
                (self._token_hash(token),),
            ).fetchone()
            if challenge is None or challenge["expires_at"] <= now or challenge["attempts"] >= 5:
                if challenge is not None:
                    db.execute("DELETE FROM mfa_challenges WHERE token_hash=?", (self._token_hash(token),))
                return None
            user_id = challenge["user_id"]
            db.execute(
                "UPDATE mfa_challenges SET attempts=attempts+1 WHERE token_hash=?",
                (self._token_hash(token),),
            )
            if not self._verify_mfa_in_db(db, user_id, code, encryption_key):
                return None
            row = db.execute("SELECT id,email,mfa_enabled FROM users WHERE id=?", (user_id,)).fetchone()
            db.execute("DELETE FROM mfa_challenges WHERE token_hash=?", (self._token_hash(token),))
            if row is None or not row["mfa_enabled"]:
                return None
            return {"id": row["id"], "email": row["email"], "mfa_enabled": True}

    def disable_mfa(self, user_id, password, code, encryption_key, current_session_token):
        with self._db() as db:
            row = db.execute(
                "SELECT password_hash,password_salt,mfa_enabled FROM users WHERE id=?", (user_id,)
            ).fetchone()
            if row is None or not row["mfa_enabled"] or not isinstance(password, str):
                return False
            if len(password) > 128:
                return False
            candidate = self._password(password, row["password_salt"])
            if not hmac.compare_digest(candidate, row["password_hash"]):
                return False
            if not self._verify_mfa_in_db(db, user_id, code, encryption_key):
                return False
            db.execute(
                "UPDATE users SET mfa_enabled=0,mfa_secret_encrypted=NULL,mfa_last_counter=-1 WHERE id=?",
                (user_id,),
            )
            db.execute("DELETE FROM mfa_backup_codes WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM mfa_challenges WHERE user_id=?", (user_id,))
            current_hash = self._token_hash(current_session_token) if current_session_token else ""
            db.execute("DELETE FROM sessions WHERE user_id=? AND token_hash<>?", (user_id, current_hash))
            return True

    def create_password_reset(self, email):
        if not isinstance(email, str) or len(email) > 320 or not EMAIL_RE.fullmatch(email.strip()):
            return None
        email = email.strip().lower()
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with self._db() as db:
            db.execute("DELETE FROM password_reset_tokens WHERE expires_at<=?", (now,))
            row = db.execute("SELECT id,email FROM users WHERE email=?", (email,)).fetchone()
            if row is None:
                return None
            db.execute("DELETE FROM password_reset_tokens WHERE user_id=?", (row["id"],))
            db.execute(
                "INSERT INTO password_reset_tokens(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)",
                (self._token_hash(token), row["id"], now + PASSWORD_RESET_TTL, now),
            )
            return row["email"], token

    def consume_password_reset(self, token, new_password):
        self.validate_password(new_password)
        if not isinstance(token, str) or len(token) < 32 or len(token) > 256:
            return False
        digest = self._token_hash(token)
        salt = secrets.token_bytes(16)
        password_hash = self._password(new_password, salt)
        now = int(time.time())
        with self._db() as db:
            row = db.execute(
                "SELECT user_id,expires_at FROM password_reset_tokens WHERE token_hash=?",
                (digest,),
            ).fetchone()
            if row is None or row["expires_at"] <= now:
                db.execute("DELETE FROM password_reset_tokens WHERE token_hash=?", (digest,))
                return False
            user_id = row["user_id"]
            db.execute(
                "UPDATE users SET password_hash=?,password_salt=? WHERE id=?",
                (password_hash, salt, user_id),
            )
            db.execute("DELETE FROM password_reset_tokens WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM mfa_challenges WHERE user_id=?", (user_id,))
            return True
