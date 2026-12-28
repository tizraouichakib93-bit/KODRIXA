"""Security primitives shared by KODRIXA's account and API layers.

Redis-backed limits are atomic across processes. TOTP secrets are encrypted at
rest with Fernet; only a one-time plaintext setup secret is returned to the user.
"""
import base64
import hashlib
import hmac
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from urllib.parse import quote, urlsplit

try:
    import redis
except ImportError:  # Development/test environments may use the local fallback.
    redis = None

_RATE_LIMIT_SCRIPT = """
local tm = redis.call('TIME')
local now = tonumber(tm[1]) * 1000 + math.floor(tonumber(tm[2]) / 1000)
local window_ms = tonumber(ARGV[1])
local limit = tonumber(ARGV[2])
local cutoff = now - window_ms
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', cutoff)
local count = redis.call('ZCARD', KEYS[1])
if count >= limit then
  local first = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  local retry = window_ms
  if first[2] then retry = math.max(1, window_ms - (now - tonumber(first[2]))) end
  return {0, retry}
end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('PEXPIRE', KEYS[1], window_ms + 1000)
return {1, 0}
"""


class RedisRateLimiter:
    """Atomic sliding-window limiter backed by one shared Redis deployment."""

    def __init__(self, url, secret, prefix="kodrixa:limits:"):
        if redis is None:
            raise RuntimeError("The redis package is required when KODRIXA_REDIS_URL is configured.")
        if not isinstance(secret, str) or len(secret.encode("utf-8")) < 32:
            raise RuntimeError("KODRIXA_RATE_LIMIT_SECRET must contain at least 32 bytes.")
        self.secret = secret.encode("utf-8")
        self.prefix = prefix
        self.client = redis.Redis.from_url(
            url, decode_responses=True, socket_connect_timeout=2,
            socket_timeout=2, health_check_interval=30,
        )
        # Fail closed during startup rather than silently reverting to local limits.
        self.client.ping()

    def allow(self, identity, scope, limit, window_seconds):
        identity_key = hmac.new(
            self.secret,
            (str(scope) + "\0" + str(identity)).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        key = self.prefix + identity_key
        result = self.client.eval(
            _RATE_LIMIT_SCRIPT, 1, key,
            int(window_seconds * 1000), int(limit), secrets.token_urlsafe(18),
        )
        return bool(int(result[0]))


def new_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def verify_totp(secret, submitted, now=None, minimum_counter=-1):
    """Return the matched RFC 6238 counter, or None; enforce monotonic use."""
    if not isinstance(submitted, str):
        return None
    code = submitted.replace(" ", "").replace("-", "")
    if len(code) != 6 or not code.isdigit():
        return None
    try:
        padded = secret.upper() + ("=" * ((8 - len(secret) % 8) % 8))
        key = base64.b32decode(padded, casefold=True)
    except (ValueError, TypeError):
        return None
    current = int((time.time() if now is None else now) // 30)
    for counter in (current - 1, current, current + 1):
        if counter <= minimum_counter or counter < 0:
            continue
        digest = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
        offset = digest[-1] & 0x0F
        binary = int.from_bytes(digest[offset:offset + 4], "big") & 0x7FFFFFFF
        expected = f"{binary % 1_000_000:06d}"
        if hmac.compare_digest(expected, code):
            return counter
    return None


def encrypt_totp_secret(secret, key):
    from cryptography.fernet import Fernet
    try:
        return Fernet(key.encode("ascii")).encrypt(secret.encode("ascii")).decode("ascii")
    except Exception as exc:
        raise RuntimeError("KODRIXA_MFA_ENCRYPTION_KEY is invalid.") from exc


def decrypt_totp_secret(ciphertext, key):
    from cryptography.fernet import Fernet, InvalidToken
    try:
        return Fernet(key.encode("ascii")).decrypt(ciphertext.encode("ascii")).decode("ascii")
    except (ValueError, UnicodeError, InvalidToken) as exc:
        raise RuntimeError("Unable to decrypt the stored MFA secret; check the configured encryption key.") from exc


def provisioning_uri(email, secret, issuer="KODRIXA"):
    label = quote(issuer + ":" + email, safe="")
    return (
        "otpauth://totp/" + label + "?secret=" + secret
        + "&issuer=" + quote(issuer, safe="")
        + "&algorithm=SHA1&digits=6&period=30"
    )


def send_password_reset_email(email, token, public_url):
    """Deliver a short-lived reset link using authenticated TLS SMTP."""
    import os

    parsed = urlsplit(public_url or "")
    try:
        port = parsed.port
    except ValueError as exc:
        raise RuntimeError("KODRIXA_PUBLIC_URL contains an invalid port.") from exc
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or
            parsed.password or parsed.query or parsed.fragment or
            port not in (None, 443) or parsed.path not in ("", "/")):
        raise RuntimeError("KODRIXA_PUBLIC_URL must be the HTTPS origin without credentials, query or non-standard port.")
    host = os.environ.get("KODRIXA_SMTP_HOST", "").strip()
    sender = os.environ.get("KODRIXA_SMTP_FROM", "").strip()
    username = os.environ.get("KODRIXA_SMTP_USER", "")
    password = os.environ.get("KODRIXA_SMTP_PASSWORD", "")
    port = int(os.environ.get("KODRIXA_SMTP_PORT", "587"))
    if not host or not sender or not username or not password:
        raise RuntimeError("Secure SMTP settings are incomplete.")
    base_path = parsed.path.rstrip("/")
    reset_url = (
        parsed.scheme + "://" + parsed.netloc + base_path
        + "/account.html?reset=" + quote(token, safe="")
    )
    message = EmailMessage()
    message["Subject"] = "Reset your KODRIXA password"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        "A password reset was requested for your KODRIXA account.\n\n"
        "Use this one-time link within 30 minutes:\n" + reset_url
        + "\n\nIf you did not request this, ignore this message. Your password will not change."
    )
    context = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=10, context=context) as server:
            server.login(username, password)
            server.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=10) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(username, password)
            server.send_message(message)
