"""Autenticación: registro, inicio/cierre de sesión, sesión actual y organización activa."""

import hashlib
import secrets
from datetime import timedelta
from typing import cast

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import accounts, audit
from app.api.deps import AuthContext, client_ip, get_auth
from app.api.serializers import org_out, user_out
from app.config import get_settings
from app.db import get_db, set_tenant_context
from app.errors import ApiError, conflict, forbidden
from app.models import MfaChallenge, Organization, OrganizationMember, User
from app.schemas import (
    LoginIn,
    MembershipOut,
    RegisterIn,
    RoleCode,
    SessionOut,
    SwitchOrgIn,
    UpdateMeIn,
)
from app.security.passwords import hash_password, needs_rehash, verify_password
from app.security.rate_limit import RateLimiter
from app.services import create_organization, create_session, memberships_of, now, organizations_by_id

router = APIRouter(prefix="/api/auth", tags=["auth"])

_settings = get_settings()
login_limiter = RateLimiter(_settings.login_rate_limit, _settings.login_rate_window_seconds)
register_limiter = RateLimiter(_settings.login_rate_limit, _settings.login_rate_window_seconds)
login_account_limiter = RateLimiter(_settings.login_account_rate_limit, _settings.login_account_rate_window_seconds)
mfa_limiter = RateLimiter(_settings.mfa_rate_limit, _settings.mfa_rate_window_seconds)


def _set_session_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        s.session_cookie_name,
        token,
        max_age=s.session_ttl_hours * 3600,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        path="/",
    )


def _validate_password(password: str, email: str) -> None:
    s = get_settings()
    if len(password) < s.password_min_length:
        raise ApiError(
            422,
            "auth.password_too_short",
            f"La contraseña debe tener al menos {s.password_min_length} caracteres.",
            {"min_length": s.password_min_length},
        )
    if password.strip().lower() == email.lower():
        raise ApiError(422, "auth.password_weak", "La contraseña no puede ser igual al correo.")


def build_session_out(db: Session, ctx: AuthContext) -> SessionOut:
    members = memberships_of(db, ctx.user.id)
    orgs = organizations_by_id(db, [m.organization_id for m in members])
    return SessionOut(
        user=user_out(ctx.user),
        active_organization=org_out(ctx.organization) if ctx.organization else None,
        role=cast(RoleCode, ctx.membership.role.code) if ctx.membership else None,
        permissions=sorted(ctx.permissions),
        memberships=[
            MembershipOut(organization=org_out(orgs[m.organization_id]), role=cast(RoleCode, m.role.code))
            for m in members
            if m.organization_id in orgs
        ],
        csrf_token=ctx.session.csrf_token,
    )


def send_verification(db: Session, user: User, background: BackgroundTasks) -> None:
    from app.api.account import send_verification as _send

    _send(db, user, background)


@router.post("/register", response_model=SessionOut, status_code=201)
def register(
    body: RegisterIn,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    db: Session = Depends(get_db, scope="function"),
) -> SessionOut:
    ip = client_ip(request)
    if not register_limiter.hit(f"register:{ip}"):
        raise ApiError(429, "auth.rate_limited", "Demasiados intentos. Espera un momento.")
    _validate_password(body.password, str(body.email))
    if db.execute(select(User.id).where(User.email == str(body.email))).first():
        raise conflict("auth.email_taken", "Ya existe una cuenta con ese correo.")

    user = User(
        email=str(body.email),
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        preferred_language=body.preferred_language,
    )
    if not body.invite_token and not body.organization_name:
        raise ApiError(422, "request.invalid", "Escribe el nombre de tu negocio.")
    db.add(user)
    db.flush()
    org_id = accounts.accept_invitation(db, body.invite_token, user.id) if body.invite_token else None
    if body.invite_token and org_id is None:
        raise ApiError(400, "invitation.invalid", "La invitación no es válida, ya caducó o es para otro correo.")
    if org_id is not None:
        user.email_verified_at = now()  # la invitación llegó a este correo: ya está verificado
        set_tenant_context(db, user_id=user.id, org_id=org_id)
        org = db.get(Organization, org_id)
        assert org is not None
    else:
        org = create_organization(db, user, body.organization_name or "", ip=ip)
        send_verification(db, user, background)
    set_tenant_context(db, user_id=user.id, org_id=org.id)
    audit.record(db, "auth.register", organization_id=org.id, user_id=user.id, ip=ip)
    token, session = create_session(db, user, org.id, ip, request.headers.get("user-agent"))
    _set_session_cookie(response, token)

    set_tenant_context(db, user_id=user.id, org_id=org.id)
    membership = db.query(OrganizationMember).filter_by(organization_id=org.id, user_id=user.id).one()
    ctx = AuthContext(
        user=user,
        session=session,
        organization=org,
        membership=membership,
        permissions=frozenset(p.code for p in membership.role.permissions),
    )
    return build_session_out(db, ctx)


@router.post("/login", response_model=SessionOut)
def login(
    body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db, scope="function")
) -> SessionOut:
    ip = client_ip(request)
    email = str(body.email).lower()
    if not login_limiter.hit(f"login:{ip}:{email}") or not login_account_limiter.hit(f"login-account:{email}"):
        audit.record_and_commit(db, "auth.login_rate_limited", ip=ip, details={"email_domain": email.split("@")[-1]})
        raise ApiError(429, "auth.rate_limited", "Demasiados intentos. Espera un momento.")

    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    # Se verifica siempre (hash ficticio si no existe) para no revelar qué correos existen.
    if not verify_password(user.password_hash if user else None, body.password) or user is None or not user.is_active:
        audit.record_and_commit(db, "auth.login_failed", user_id=user.id if user else None, ip=ip)
        raise ApiError(401, "auth.invalid_credentials", "Correo o contraseña incorrectos.")

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    login_limiter.reset(f"login:{ip}:{email}")
    login_account_limiter.reset(f"login-account:{email}")
    if user.totp_enabled_at:
        # Segundo paso: aún NO hay sesión; se entrega un token de un solo uso válido 5 minutos.
        raw = secrets.token_urlsafe(32)
        db.add(
            MfaChallenge(
                token_hash=hashlib.sha256(raw.encode()).digest(),
                user_id=user.id,
                expires_at=now() + timedelta(minutes=5),
            )
        )
        audit.record(db, "auth.mfa_challenge", user_id=user.id, ip=ip)
        db.flush()
        return JSONResponse({"mfa_required": True, "mfa_token": raw}, status_code=202)  # type: ignore[return-value]
    return _complete_login(db, user, request, response, ip)


def _complete_login(db: Session, user: User, request: Request, response: Response, ip: str | None) -> SessionOut:
    set_tenant_context(db, user_id=user.id, org_id=None)
    members = memberships_of(db, user.id)
    active_org_id = members[0].organization_id if members else None
    token, session = create_session(db, user, active_org_id, ip, request.headers.get("user-agent"))
    _set_session_cookie(response, token)
    set_tenant_context(db, user_id=user.id, org_id=active_org_id)
    audit.record(db, "auth.login", organization_id=active_org_id, user_id=user.id, ip=ip)

    ctx = AuthContext(user=user, session=session)
    if members:
        m = members[0]
        ctx.membership = m
        ctx.organization = organizations_by_id(db, [m.organization_id])[m.organization_id]
        ctx.permissions = frozenset(p.code for p in m.role.permissions)
    return build_session_out(db, ctx)


class MfaLoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mfa_token: str = Field(min_length=20, max_length=200)
    code: str = Field(min_length=6, max_length=12)


@router.post("/login/mfa", response_model=SessionOut)
def login_mfa(
    body: MfaLoginIn, request: Request, response: Response, db: Session = Depends(get_db, scope="function")
) -> SessionOut:
    from app.api.account import check_second_factor

    ip = client_ip(request)
    ch = db.execute(
        select(MfaChallenge)
        .where(MfaChallenge.token_hash == hashlib.sha256(body.mfa_token.encode()).digest())
        .with_for_update()
    ).scalar_one_or_none()
    if ch is None or ch.expires_at < now() or ch.attempts >= 5:
        raise ApiError(401, "auth.mfa_expired", "El inicio de sesión caducó. Vuelve a escribir tu contraseña.")
    # Tope por persona: pedir desafíos nuevos no da más oportunidades de adivinar el código.
    if not mfa_limiter.hit(f"mfa:{ch.user_id}"):
        audit.record_and_commit(db, "auth.mfa_rate_limited", user_id=ch.user_id, ip=ip)
        raise ApiError(429, "auth.rate_limited", "Demasiados intentos. Espera un momento.")
    ch.attempts += 1
    user = db.get(User, ch.user_id)
    if user is None or not user.is_active or not check_second_factor(user, body.code):
        audit.record_and_commit(db, "auth.mfa_failed", user_id=ch.user_id, ip=ip)
        raise ApiError(401, "mfa.invalid_code", "El código no es correcto.")
    db.delete(ch)
    mfa_limiter.reset(f"mfa:{ch.user_id}")
    return _complete_login(db, user, request, response, ip)


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db, scope="function"),
) -> Response:
    audit.record(
        db,
        "auth.logout",
        organization_id=ctx.session.active_organization_id,
        user_id=ctx.user.id,
        ip=client_ip(request),
    )
    db.delete(ctx.session)
    response.status_code = 204
    response.delete_cookie(get_settings().session_cookie_name, path="/")
    return response


@router.get("/me", response_model=SessionOut)
def me(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db, scope="function")) -> SessionOut:
    return build_session_out(db, ctx)


@router.patch("/me", response_model=SessionOut)
def update_me(
    body: UpdateMeIn, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db, scope="function")
) -> SessionOut:
    if body.full_name is not None:
        ctx.user.full_name = body.full_name
    if body.preferred_language is not None:
        ctx.user.preferred_language = body.preferred_language
    db.flush()
    return build_session_out(db, ctx)


@router.post("/switch-organization", response_model=SessionOut)
def switch_organization(
    body: SwitchOrgIn,
    request: Request,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db, scope="function"),
) -> SessionOut:
    membership = (
        db.query(OrganizationMember).filter_by(organization_id=body.organization_id, user_id=ctx.user.id).one_or_none()
    )
    if membership is None:
        # Misma respuesta exista o no la organización: no se revela su existencia.
        raise forbidden("org.not_member", "No perteneces a esa organización.")
    ctx.session.active_organization_id = membership.organization_id
    set_tenant_context(db, user_id=ctx.user.id, org_id=membership.organization_id)
    ctx.membership = membership
    ctx.organization = organizations_by_id(db, [membership.organization_id])[membership.organization_id]
    ctx.permissions = frozenset(p.code for p in membership.role.permissions)
    audit.record(
        db, "org.switch", organization_id=membership.organization_id, user_id=ctx.user.id, ip=client_ip(request)
    )
    db.flush()
    return build_session_out(db, ctx)
