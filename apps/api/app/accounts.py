"""Free accounts: registration, sign-in and the guest-to-account upgrade.

- Passwords are hashed with Argon2id (argon2-cffi defaults); plaintext is never stored or logged.
- Sign-in failures are rate-limited per network and per email, and the error never says which part was wrong.
- When the email doesn't exist we still verify against a dummy hash, so response time doesn't reveal accounts.
- Registering from a guest (demo) session upgrades that same user, so their private workspaces are kept.
"""

import re
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import text

from app.db.session import platform_session

_ph = PasswordHasher()
_DUMMY_HASH = _ph.hash("not-a-real-password-just-for-timing")
EMAIL_RX = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")
COMMON = {"password", "password1", "password123", "1234567890", "qwertyuiop", "letmein123", "iloveyou12",
          "welcome123", "admin12345", "abc1234567"}
MAX_FAILED_LOGINS = 5  # per email or network, per 15 minutes
MAX_REGISTRATIONS_PER_HOUR = 5  # per network


class AccountError(ValueError):
    """Safe-to-show message."""


def normalise_email(email: str) -> str:
    email = email.strip().lower()
    if not EMAIL_RX.match(email):
        raise AccountError("Enter a valid email address.")
    return email


def check_password(password: str, email: str) -> None:
    if len(password) < 10:
        raise AccountError("Use at least 10 characters for your password.")
    if len(password) > 128:
        raise AccountError("Passwords can be up to 128 characters.")
    lowered = password.lower()
    if lowered in COMMON or len(set(password)) < 4 or email.split("@")[0] in lowered:
        raise AccountError("That password is too easy to guess. Try a longer phrase.")


async def _recent(action: str, *, ip: str | None = None, email: str | None = None, minutes: int) -> int:
    clauses, params = ["action = :a", "created_at > now() - make_interval(mins => :m)"], {"a": action, "m": minutes}
    if ip:
        clauses.append("details->>'ip' = :ip")
        params["ip"] = ip
    if email:
        clauses.append("details->>'email' = :email")
        params["email"] = email
    async with platform_session() as db:
        return (await db.execute(text(f"SELECT count(*) FROM audit_log WHERE {' AND '.join(clauses)}"),
                                 params)).scalar_one()


async def register(email: str, password: str, display_name: str, *, ip: str,
                   current_user_id: UUID | None, current_is_demo: bool) -> dict:
    email = normalise_email(email)
    check_password(password, email)
    name = re.sub(r"\s+", " ", display_name).strip()[:60] or email.split("@")[0]
    if await _recent("register", ip=ip, minutes=60) >= MAX_REGISTRATIONS_PER_HOUR:
        raise AccountError("Too many sign-ups from this network. Please try again later.")
    pw_hash = _ph.hash(password)
    async with platform_session() as db:
        taken = (await db.execute(text("SELECT 1 FROM users WHERE lower(email) = :e"), {"e": email})).first()
        if taken:
            raise AccountError("An account with this email already exists. Sign in instead.")
        if current_user_id and current_is_demo:  # upgrade the guest: keeps their private workspaces
            row = (await db.execute(text(
                "UPDATE users SET email = :e, password_hash = :h, display_name = :n, is_demo = false, "
                "last_login_at = now() WHERE id = :id RETURNING id"),
                {"e": email, "h": pw_hash, "n": name, "id": current_user_id})).one()
            upgraded = True
        else:
            row = (await db.execute(text(
                "INSERT INTO users (email, password_hash, display_name, is_demo, last_login_at) "
                "VALUES (:e, :h, :n, false, now()) RETURNING id"), {"e": email, "h": pw_hash, "n": name})).one()
            upgraded = False
    return {"id": row.id, "email": email, "display_name": name, "is_demo": False, "upgraded_guest": upgraded}


async def authenticate(email: str, password: str, *, ip: str) -> dict:
    try:
        email = normalise_email(email)
    except AccountError:
        raise AccountError("Email or password is incorrect.") from None
    if (await _recent("login_failed", email=email, minutes=15) >= MAX_FAILED_LOGINS
            or await _recent("login_failed", ip=ip, minutes=15) >= MAX_FAILED_LOGINS * 4):
        raise AccountError("Too many attempts. Please wait 15 minutes and try again.")
    async with platform_session() as db:
        row = (await db.execute(text(
            "SELECT id, email, display_name, password_hash FROM users WHERE lower(email) = :e"), {"e": email})).first()
    try:
        _ph.verify(row.password_hash if row and row.password_hash else _DUMMY_HASH, password)
        ok = row is not None and row.password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        ok = False
    if not ok:
        from app.audit import audit

        await audit("login_failed", details={"email": email, "ip": ip})
        raise AccountError("Email or password is incorrect.")
    async with platform_session() as db:
        await db.execute(text("UPDATE users SET last_login_at = now() WHERE id = :id"), {"id": row.id})
        if _ph.check_needs_rehash(row.password_hash):
            await db.execute(text("UPDATE users SET password_hash = :h WHERE id = :id"),
                             {"h": _ph.hash(password), "id": row.id})
    return {"id": row.id, "email": row.email, "display_name": row.display_name, "is_demo": False}
