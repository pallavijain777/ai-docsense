"""Demo sessions and workspace access.

- One-click demo login creates an anonymous demo user and a signed, httpOnly session cookie.
- Public demo workspaces are read-only for visitors (role 'viewer').
- A visitor's own uploads go to a private sandbox workspace they own; row-level security keeps it private.
"""

import hashlib
from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import text

from app.config import get_settings
from app.db.session import current_groups, platform_session

DEMO_LOGINS_PER_IP_PER_HOUR = 20
PERSONA_COOKIE = "docsense_persona"


@dataclass
class User:
    id: UUID
    display_name: str
    is_demo: bool
    email: str | None = None


@dataclass
class WorkspaceAccess:
    id: UUID
    slug: str
    name: str
    doc_type: str
    description: str
    is_public_demo: bool
    settings: dict
    role: str  # owner | editor | viewer
    persona: str | None = None
    groups: str = "*"

    @property
    def can_edit(self) -> bool:
        return self.role in ("owner", "editor")


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().session_secret, salt="docsense-session")


def client_ip(request: Request) -> str:
    """The visitor's IP. Proxies append to X-Forwarded-For, so earlier entries can be forged by the client:
    use the entry added by our own front proxy (the last one; Next.js passes the header through unchanged)."""
    parts = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if parts:
        return parts[-1]
    return request.client.host if request.client else ""


def ip_hash(request: Request) -> str:
    return hashlib.sha256(f"{get_settings().session_secret}:{client_ip(request)}".encode()).hexdigest()[:16]


def cookie_secure(request: Request) -> bool:
    """Behind the Next.js proxy the API sees plain http, so production forces Secure cookies via COOKIE_SECURE."""
    return get_settings().cookie_secure or request.url.scheme == "https"


def set_session_cookie(response: Response, user_id: UUID, secure: bool) -> None:
    s = get_settings()
    response.set_cookie(s.session_cookie, _serializer().dumps({"uid": str(user_id)}), max_age=s.session_max_age_s,
                        httponly=True, samesite="lax", secure=secure or s.cookie_secure, path="/")


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(get_settings().session_cookie, path="/")


async def optional_user(request: Request) -> User | None:
    s = get_settings()
    token = request.cookies.get(s.session_cookie)
    if not token:
        return None
    try:
        uid = UUID(_serializer().loads(token, max_age=s.session_max_age_s)["uid"])
    except (BadSignature, SignatureExpired, KeyError, ValueError):
        return None
    async with platform_session() as db:
        row = (await db.execute(text("SELECT id, display_name, is_demo, email FROM users WHERE id = :id"),
                                {"id": uid})).first()
    return User(row.id, row.display_name, row.is_demo, row.email) if row else None


async def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise HTTPException(401, "Start a demo session first.")
    return user


async def workspace_access(slug: str, request: Request, user: User = Depends(current_user)) -> WorkspaceAccess:
    async with platform_session() as db:
        row = (
            await db.execute(
                text(
                    """
                    SELECT w.id, w.slug, w.name, w.doc_type, w.description, w.is_public_demo, w.settings, m.role
                    FROM workspaces w
                    LEFT JOIN memberships m ON m.workspace_id = w.id AND m.user_id = :u
                    WHERE w.slug = :slug
                    """
                ),
                {"slug": slug, "u": user.id},
            )
        ).first()
    if row is None or (row.role is None and not row.is_public_demo):
        raise HTTPException(404, "Workspace not found")
    role = row.role or "viewer"
    settings = row.settings or {}
    personas: dict = settings.get("personas") or {}
    persona = None
    if role == "owner" or not personas:
        groups = "*"  # owners (sandboxes) and workspaces without restricted documents see everything
    else:
        # Demo stand-in for SSO groups: the visitor picks who they are viewing as. In production these groups
        # come from the identity provider (e.g. Entra ID group claims), never from the client.
        wanted = request.cookies.get(PERSONA_COOKIE, "")
        # default = least privilege (fewest groups); never rely on key order (Postgres jsonb sorts keys)
        least = min(personas, key=lambda k: (len(personas[k].get("groups", [])), k))
        persona = wanted if wanted in personas else least
        groups = ",".join(personas[persona].get("groups", []))
    current_groups.set(groups)
    return WorkspaceAccess(row.id, row.slug, row.name, row.doc_type, row.description, row.is_public_demo,
                           settings, role, persona, groups)


async def editable_workspace(ws: WorkspaceAccess = Depends(workspace_access)) -> WorkspaceAccess:
    if not ws.can_edit:
        raise HTTPException(403, "This sample workspace is read-only. Create your own sandbox to upload documents.")
    return ws
