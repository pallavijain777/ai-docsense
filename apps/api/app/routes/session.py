import json
import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.accounts import AccountError, authenticate, register
from app.audit import audit
from app.auth import (DEMO_LOGINS_PER_IP_PER_HOUR, PERSONA_COOKIE, User, clear_session_cookie, cookie_secure,
                      current_user, ip_hash, optional_user, set_session_cookie)
from app.db.session import platform_session
from app.sandbox import copy_samples

router = APIRouter(tags=["session"])


@router.post("/auth/demo-login")
async def demo_login(request: Request, response: Response, existing: User | None = Depends(optional_user)):
    if existing:
        return {"user": existing.__dict__}
    ih = ip_hash(request)
    async with platform_session() as db:
        recent = (await db.execute(
            text("SELECT count(*) FROM audit_log WHERE action = 'demo_login' AND details->>'ip' = :ip "
                 "AND created_at > now() - interval '1 hour'"), {"ip": ih})).scalar_one()
        if recent >= DEMO_LOGINS_PER_IP_PER_HOUR:
            raise HTTPException(429, "Too many demo sessions from this network. Please try again later.")
        name = f"Visitor {secrets.token_hex(2).upper()}"
        uid = (await db.execute(text("INSERT INTO users (display_name, is_demo) VALUES (:n, true) RETURNING id"),
                                {"n": name})).scalar_one()
    await audit("demo_login", actor_id=uid, details={"ip": ih})
    set_session_cookie(response, uid, secure=cookie_secure(request))
    return {"user": {"id": uid, "display_name": name, "is_demo": True}}


class RegisterIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)
    display_name: str = Field(default="", max_length=60)


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


@router.post("/auth/register")
async def register_account(body: RegisterIn, request: Request, response: Response,
                           existing: User | None = Depends(optional_user)):
    ih = ip_hash(request)
    try:
        user = await register(body.email, body.password, body.display_name, ip=ih,
                              current_user_id=existing.id if existing else None,
                              current_is_demo=bool(existing and existing.is_demo))
    except AccountError as exc:
        raise HTTPException(422, str(exc)) from exc
    await audit("register", actor_id=user["id"], details={"ip": ih, "upgraded_guest": user["upgraded_guest"]})
    set_session_cookie(response, user["id"], secure=cookie_secure(request))
    return {"user": user}


@router.post("/auth/login")
async def login(body: LoginIn, request: Request, response: Response):
    ih = ip_hash(request)
    try:
        user = await authenticate(body.email, body.password, ip=ih)
    except AccountError as exc:
        status = 429 if "Too many" in str(exc) else 401
        raise HTTPException(status, str(exc)) from exc
    await audit("login", actor_id=user["id"], details={"ip": ih})
    set_session_cookie(response, user["id"], secure=cookie_secure(request))
    return {"user": user}


@router.post("/auth/logout")
async def logout(response: Response):
    clear_session_cookie(response)
    response.delete_cookie(PERSONA_COOKIE, path="/")
    return {"ok": True}


class PersonaIn(BaseModel):
    persona: str


@router.post("/persona")
async def set_persona(body: PersonaIn, request: Request, response: Response, _: User = Depends(current_user)):
    """Demo only: choose which team you are 'viewing as'. Real deployments take groups from SSO claims."""
    if not body.persona.isalnum() or len(body.persona) > 30:
        raise HTTPException(422, "Unknown persona")
    response.set_cookie(PERSONA_COOKIE, body.persona, httponly=True, samesite="lax", path="/",
                        secure=cookie_secure(request), max_age=60 * 60 * 24)
    return {"persona": body.persona}


@router.get("/me")
async def me(user: User | None = Depends(optional_user)):
    return {"user": user.__dict__ if user else None}


@router.get("/workspaces")
async def list_workspaces(user: User | None = Depends(optional_user)):
    async with platform_session() as db:
        rows = await db.execute(
            text(
                """
                SELECT w.slug, w.name, w.doc_type, w.description, w.is_public_demo, m.role, w.created_at,
                       w.settings->>'template' AS template
                FROM workspaces w
                LEFT JOIN memberships m ON m.workspace_id = w.id AND m.user_id = :u
                WHERE w.is_public_demo OR m.user_id IS NOT NULL
                ORDER BY w.is_public_demo DESC, w.created_at
                """
            ),
            {"u": user.id if user else None},
        )
        return {"workspaces": [dict(r._mapping) | {"role": r.role or "viewer"} for r in rows]}


@router.delete("/workspaces/{slug}")
async def delete_workspace(slug: str, user: User = Depends(current_user)):
    """Owners can delete their own private workspaces (never the shared samples)."""
    async with platform_session() as db:
        ws = (await db.execute(text(
            "SELECT w.id FROM workspaces w JOIN memberships m ON m.workspace_id = w.id "
            "WHERE w.slug = :s AND m.user_id = :u AND m.role = 'owner' AND NOT w.is_public_demo"),
            {"s": slug, "u": user.id})).first()
        if ws is None:
            raise HTTPException(404, "Workspace not found")
        await db.execute(text("DELETE FROM workspaces WHERE id = :id"), {"id": ws.id})
    await audit("workspace_delete", actor_id=user.id, details={"slug": slug})
    return {"deleted": slug}


class SandboxIn(BaseModel):
    template: str = "contracts"
    with_samples: bool = False  # copy the sample documents (and their extracted values) into the sandbox
    name: str | None = Field(default=None, max_length=60)  # set = always create a new, named workspace
    doc_type: str | None = Field(default=None, max_length=60)  # template "custom": what kind of documents


MAX_OWNED_WORKSPACES = {"guest": 3, "account": 10}


@router.post("/sandbox")
async def create_sandbox(body: SandboxIn, user: User = Depends(current_user)):
    """A private workspace for the visitor's own documents, with the template's field schema.

    template "custom" starts empty: the owner defines the fields and rules (or has them suggested from a sample
    document) on the workspace's Fields & rules page.
    """
    async with platform_session() as db:
        if not body.name and body.template != "custom":
            existing = (await db.execute(
                text("SELECT w.slug FROM workspaces w JOIN memberships m ON m.workspace_id = w.id "
                     "WHERE m.user_id = :u AND m.role = 'owner' AND w.settings->>'template' = :t "
                     "AND COALESCE((w.settings->>'with_samples')::boolean, false) = :ws "
                     "AND w.settings->>'custom_name' IS NULL"),
                {"u": user.id, "t": body.template, "ws": body.with_samples})).scalar()
            if existing:
                return {"slug": existing, "created": False}
        owned = (await db.execute(text("SELECT count(*) FROM memberships WHERE user_id = :u AND role = 'owner'"),
                                  {"u": user.id})).scalar_one()
        limit = MAX_OWNED_WORKSPACES["guest" if user.is_demo else "account"]
        if owned >= limit:
            raise HTTPException(429, f"You can have up to {limit} workspaces"
                                + (". Create a free account for more." if user.is_demo else ". Delete one to add another."))
        if body.template == "custom":
            doc_type = re.sub(r"\s+", " ", body.doc_type or "").strip() or "Documents"
            name = re.sub(r"\s+", " ", body.name or "").strip() or doc_type
            slug = f"my-custom-{secrets.token_hex(3)}"
            settings = {"template": "custom", "sandbox": True, "with_samples": False, "custom_name": name,
                        "checks": [], "agents": []}
            ws_id = (await db.execute(
                text("INSERT INTO workspaces (slug, name, doc_type, description, is_public_demo, settings) "
                     "VALUES (:s, :n, :d, :desc, false, CAST(:st AS jsonb)) RETURNING id"),
                {"s": slug, "n": name, "d": doc_type, "st": json.dumps(settings),
                 "desc": "Your private workspace with your own fields. Only you can see these documents."},
            )).scalar_one()
            await db.execute(text("INSERT INTO memberships (user_id, workspace_id, role) VALUES (:u, :w, 'owner')"),
                             {"u": user.id, "w": ws_id})
    if body.template == "custom":
        await audit("sandbox_create", actor_id=user.id, workspace_id=ws_id, details={"template": "custom"})
        return {"slug": slug, "created": True, "sample_documents": 0}
    async with platform_session() as db:
        tpl = (await db.execute(
            text("SELECT id, name, doc_type, description, settings FROM workspaces "
                 "WHERE slug = :t AND is_public_demo"), {"t": body.template})).first()
        if tpl is None:
            raise HTTPException(404, "Unknown template")
        slug = f"my-{body.template}-{secrets.token_hex(3)}"
        custom = re.sub(r"\s+", " ", body.name or "").strip() or None
        settings = (tpl.settings or {}) | {"template": body.template, "sandbox": True,
                                           "with_samples": body.with_samples, "custom_name": custom}
        default_name = f"My {tpl.name.lower()}" + (" (sample copy)" if body.with_samples else "")
        ws_id = (await db.execute(
            text("INSERT INTO workspaces (slug, name, doc_type, description, is_public_demo, settings) "
                 "VALUES (:s, :n, :d, :desc, false, CAST(:st AS jsonb)) RETURNING id"),
            {"s": slug, "n": custom or default_name,
             "d": tpl.doc_type, "st": json.dumps(settings),
             "desc": ("Your private copy of the sample documents. Review, correct and export freely; only you can "
                      "see it." if body.with_samples else "Your private workspace. Only you can see these documents.")},
        )).scalar_one()
        await db.execute(text("INSERT INTO memberships (user_id, workspace_id, role) VALUES (:u, :w, 'owner')"),
                         {"u": user.id, "w": ws_id})
        # copy the field schema (needs the new workspace in scope for row-level security)
        await db.execute(text("SELECT set_config('app.workspace_id', :w, true)"), {"w": str(tpl.id)})
        fields = list(await db.execute(text(
            "SELECT key, label, type, instructions, required, enum_values, meta, position FROM field_definitions")))
        await db.execute(text("SELECT set_config('app.workspace_id', :w, true)"), {"w": str(ws_id)})
        for f in fields:
            await db.execute(
                text("INSERT INTO field_definitions (workspace_id, key, label, type, instructions, required, "
                     "enum_values, meta, position) VALUES (:w, :key, :label, :type, :instructions, :required, "
                     "CAST(:enum_values AS jsonb), CAST(:meta AS jsonb), :position)"),
                dict(f._mapping) | {"w": ws_id, "enum_values": json.dumps(f.enum_values) if f.enum_values else None,
                                    "meta": json.dumps(f.meta or {})},
            )
    copied = await copy_samples(tpl.id, ws_id) if body.with_samples else 0
    await audit("sandbox_create", actor_id=user.id, workspace_id=ws_id,
                details={"template": body.template, "sample_documents": copied})
    return {"slug": slug, "created": True, "sample_documents": copied}
