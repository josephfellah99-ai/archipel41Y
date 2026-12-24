"""Configuration initiale, connexion et gestion des utilisateurs."""
from __future__ import annotations

import time
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..config import APP_VERSION, get_settings
from ..crud import audit, create_obj, get_owned, record_change, to_dict, update_obj
from ..db import get_db, utcnow
from ..models import Agency, GuestSession, User, UserSession
from ..schemas import LoginIn, SetupIn, UserCreate, UserUpdate
from ..security import (LEVEL_LABELS, MODULES, PERMISSIONS, ROLE_DEFAULT_LEVEL, ROLE_LABELS, ROLES, _extract_token,
                        create_access_token, create_media_token, decode_token, effective_permissions, get_current_user,
                        get_principal, hash_password, normalize_email, require, revoke_sessions, validate_password_strength, verify_password)
from ..services import crypto, totp
from ..services.journal import log_connection

router = APIRouter(prefix="/api", tags=["auth"])

_FAILS: dict[str, list[float]] = defaultdict(list)
MAX_FAILS, MAX_FAILS_IP, WINDOW = 5, 20, 300


PURGE_EVERY = 1000  # audit de mission S04 : une clé par adresse e-mail essayée — purge des clés échues


def _purge(store: dict, window: float, now: float) -> None:
    """Retire les clés dont tous les échecs sont plus vieux que la fenêtre (la table ne grossit plus sans fin)."""
    for k in [k for k, v in store.items() if not v or now - v[-1] >= window]:
        store.pop(k, None)


_DUMMY: list[str] = []


def _dummy_hash() -> str:
    if not _DUMMY:
        import secrets

        from ..security import hash_password

        _DUMMY.append(hash_password(secrets.token_urlsafe(24)))
    return _DUMMY[0]


def _throttle(*keys: str, limits: tuple[int, ...] | None = None) -> None:
    now = time.time()
    if len(_FAILS) >= PURGE_EVERY:
        _purge(_FAILS, WINDOW, now)
    for i, key in enumerate(keys):
        limit = (limits or (MAX_FAILS,) * len(keys))[i]
        _FAILS[key] = [t for t in _FAILS[key] if now - t < WINDOW]
        if len(_FAILS[key]) >= limit:
            raise HTTPException(429, "Trop de tentatives de connexion. Réessayez dans quelques minutes.")


def _fail(*keys: str) -> None:
    for k in keys:
        _FAILS[k].append(time.time())


def user_out(u: User) -> dict:
    d = to_dict(u)
    d["role_label"] = ROLE_LABELS.get(u.role, u.role)
    return d


@router.get("/setup/status")
def setup_status(db: Session = Depends(get_db)):
    s = get_settings()
    real = db.query(Agency).filter(Agency.is_demo.is_(False)).count()
    demo = db.query(Agency).filter(Agency.is_demo.is_(True)).count()
    hint = None
    if demo:  # adresse du compte administrateur de l'agence FICTIVE (jamais celle d'une agence réelle)
        a = db.query(Agency).filter(Agency.is_demo.is_(True)).order_by(Agency.created_at).first()
        u = db.query(User).filter(User.agency_id == a.id, User.role == "admin", User.active.is_(True)).order_by(User.created_at).first() if a else None
        hint = u.email if u else None
    return {"needs_setup": real == 0 and demo == 0, "has_real_agency": real > 0, "has_demo": demo > 0, "demo_login": hint,
            "demo_environment": s.demo_environment,
            "mode": s.mode, "version": APP_VERSION, "database": "sqlite" if s.is_sqlite else "postgresql"}


@router.post("/setup", status_code=201)
def setup(payload: SetupIn, request: Request, db: Session = Depends(get_db)):
    demo_env = get_settings().demo_environment
    if demo_env:
        # base de démonstration : seule une agence FICTIVE (préfixe [DÉMO], domaine .demo) peut y être créée, une seule fois
        fictive = payload.agency_name.strip().startswith("[DÉMO]") and payload.admin_email.lower().strip().endswith(".demo")
        if not fictive:
            raise HTTPException(403, "Environnement de démonstration : aucune agence réelle ne peut y être créée. "
                                     "Installez l'application sur la base de production de l'agence.")
        if db.query(Agency).count():
            raise HTTPException(409, "L'environnement de démonstration contient déjà son agence fictive.")
    if db.query(Agency).filter(Agency.is_demo.is_(False)).count():
        raise HTTPException(409, "L'application est déjà configurée.")
    validate_password_strength(payload.admin_password)
    admin_email = normalize_email(payload.admin_email)
    if db.query(User).filter(User.email == admin_email).first():
        raise HTTPException(409, "Cette adresse e-mail est déjà utilisée.")
    agency = Agency(name=payload.agency_name, siret=payload.agency_siret, address=payload.agency_address, is_demo=demo_env)
    db.add(agency)
    db.flush()
    admin = User(agency_id=agency.id, email=admin_email, full_name=payload.admin_name, role="admin",
                 password_hash=hash_password(payload.admin_password), color="#253A33")
    db.add(admin)
    db.flush()
    record_change(db, admin, "create", admin)
    audit(db, admin, "setup", "agencies", agency.id, f"Création de l'agence {agency.name}", request)
    admin.last_login_at = utcnow()
    log_connection(db, kind="admin", success=True, request=request, agency_id=agency.id, user_id=admin.id, identity=admin.email,
                   reason="création de l'agence")
    token = create_access_token(admin, db, request)
    db.commit()
    return {"token": token, "user": user_out(admin)}


@router.post("/auth/login")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "?"
    email = normalize_email(payload.email)
    key, ipkey = f"{email}|{ip}", f"ip|{ip}"
    kind = "admin" if payload.mode == "admin" else "collaborateur"
    try:
        _throttle(key, ipkey, limits=(MAX_FAILS, MAX_FAILS_IP))
    except HTTPException:
        log_connection(db, kind=kind, success=False, request=request, identity=email, reason="trop de tentatives",
                       security_event="limitation_tentatives")
        db.commit()
        raise
    user = db.query(User).filter(User.email == email, User.deleted.is_(False)).first()
    # audit de mission S10 : sans compte, le mot de passe est quand même vérifié (empreinte factice) — le temps de
    # réponse ne révèle plus si l'adresse existe
    password_ok = verify_password(payload.password, user.password_hash if user else _dummy_hash())
    if not user or not password_ok:
        _fail(key, ipkey)
        audit(db, user, "login_failed", "users", user.id if user else None, email[:120], request)
        log_connection(db, kind=kind, success=False, request=request, identity=email, agency_id=user.agency_id if user else None,
                       user_id=user.id if user else None, reason="identifiants incorrects",
                       security_event="echec_repete" if len(_FAILS[key]) >= 3 else None)
        db.commit()
        raise HTTPException(401, "Identifiants incorrects.")
    if not user.active:
        log_connection(db, kind=kind, success=False, request=request, identity=email, agency_id=user.agency_id, user_id=user.id,
                       reason="compte désactivé", security_event="compte_desactive")
        db.commit()
        raise HTTPException(403, "Ce compte est désactivé. Contactez l'administrateur.")
    if payload.mode is None:
        # écran de connexion unique (1.12) : le rôle vient du compte, pas d'un onglet choisi par la personne
        kind = "admin" if user.role == "admin" else "collaborateur"
    if payload.mode == "admin" and user.role != "admin":
        log_connection(db, kind=kind, success=False, request=request, identity=email, agency_id=user.agency_id, user_id=user.id,
                       reason="accès administrateur demandé sans droits d'administration")
        db.commit()
        raise HTTPException(403, "Ce compte n'a pas les droits d'administration : utilisez l'accès « Collaborateur ».")
    if totp_required(user):
        if not payload.totp:
            db.commit()
            raise HTTPException(401, {"code": "totp_requis", "message": "Saisissez le code à 6 chiffres de votre application d'authentification."})
        secret = crypto.decrypt(user.totp_secret or "")
        if not secret or not totp.verify(secret, payload.totp, user.id):
            _fail(key, ipkey)
            log_connection(db, kind=kind, success=False, request=request, identity=email, agency_id=user.agency_id, user_id=user.id,
                           reason="code de double authentification incorrect", security_event="echec_double_authentification")
            db.commit()
            raise HTTPException(401, {"code": "totp_invalide", "message": "Code de double authentification incorrect."})
    _FAILS.pop(key, None)
    user.last_login_at = utcnow()
    audit(db, user, "login", "users", user.id, f"poste synchronisé : {payload.device}" if payload.device else None, request)
    log_connection(db, kind=kind, success=True, request=request, identity=email, agency_id=user.agency_id, user_id=user.id,
                   reason="session « Rester connecté » (30 jours)" if payload.remember and not payload.device else None)
    token = create_access_token(user, db, request, device=payload.device, remember=payload.remember)
    db.commit()
    agency = db.get(Agency, user.agency_id)
    return {"token": token, "user": user_out(user),
            "agency": {"id": agency.id, "name": agency.name, "is_demo": agency.is_demo}}


def totp_required(user: User) -> bool:
    """La double authentification ne s'applique qu'au serveur central (le secret ne quitte jamais le serveur)."""
    return bool(user.totp_enabled and user.totp_secret) and get_settings().mode == "server"


def _current_sid(request: Request) -> str | None:
    t = _extract_token(request)
    try:
        return decode_token(t).get("sid") if t else None
    except HTTPException:
        return None


@router.post("/auth/media-token")
def media_token(request: Request, user: User = Depends(get_current_user)):
    """Jeton court, lecture seule, pour les images et aperçus affichés par le navigateur (balises <img>)."""
    payload = decode_token(_extract_token(request))
    return {"token": create_media_token(payload), "expires_in": get_settings().media_token_minutes * 60}


@router.get("/auth/sessions")
def my_sessions(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _sessions_out(db, user.id, _current_sid(request))


def _sessions_out(db: Session, user_id: str, current: str | None = None) -> list[dict]:
    rows = db.query(UserSession).filter(UserSession.user_id == user_id).order_by(UserSession.created_at.desc()).limit(50)
    return [{"id": r.id, "created_at": r.created_at.isoformat(), "last_seen_at": r.last_seen_at.isoformat(),
             "expires_at": r.expires_at.isoformat(), "revoked_at": r.revoked_at.isoformat() if r.revoked_at else None,
             "revoked_reason": r.revoked_reason, "ip": r.ip, "user_agent": r.user_agent, "current": r.id == current}
            for r in rows]


@router.get("/users/{user_id}/sessions")
def user_sessions(user_id: str, admin: User = Depends(require("admin")), db: Session = Depends(get_db)):
    target = get_owned(db, User, user_id, admin)
    return _sessions_out(db, target.id)


@router.post("/users/{user_id}/sessions/revoke")
def revoke_user_sessions(user_id: str, request: Request, admin: User = Depends(require("admin")), db: Session = Depends(get_db)):
    """Ferme immédiatement toutes les sessions d'un collaborateur (postes synchronisés compris)."""
    target = get_owned(db, User, user_id, admin)
    n = revoke_sessions(db, target.id, "revoquee_par_admin", except_session=_current_sid(request) if target.id == admin.id else None)
    audit(db, admin, "sessions_revoked", "users", target.id, f"{n} session(s) fermée(s) – {target.full_name}", request)
    db.commit()
    return {"ok": True, "revoked": n}


# ------------------------------------------------------------------ double authentification (TOTP)
@router.post("/auth/totp/setup")
def totp_setup(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Prépare l'activation : le secret n'est actif qu'après confirmation par un code valide."""
    if get_settings().mode != "server":
        raise HTTPException(409, "La double authentification se règle sur le serveur central.")
    if user.totp_enabled:
        raise HTTPException(409, "La double authentification est déjà active.")
    secret = totp.new_secret()
    user.totp_secret = crypto.encrypt(secret)
    db.commit()
    return {"secret": secret, "uri": totp.provisioning_uri(secret, user.email)}


@router.post("/auth/totp/enable")
def totp_enable(payload: dict, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    secret = crypto.decrypt(user.totp_secret or "")
    if not secret or not totp.verify(secret, str(payload.get("code", "")), user.id):
        raise HTTPException(422, "Code incorrect : vérifiez l'heure de votre téléphone et saisissez le code affiché.")
    user.totp_enabled = True
    audit(db, user, "totp_enabled", "users", user.id, "Double authentification activée", request)
    db.commit()
    return {"ok": True}


@router.post("/auth/totp/disable")
def totp_disable(payload: dict, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(str(payload.get("password", "")), user.password_hash):
        raise HTTPException(403, "Mot de passe incorrect.")
    secret = crypto.decrypt(user.totp_secret or "")
    if user.totp_enabled and (not secret or not totp.verify(secret, str(payload.get("code", "")), user.id)):
        raise HTTPException(403, "Code de double authentification incorrect.")
    user.totp_enabled, user.totp_secret = False, None
    audit(db, user, "totp_disabled", "users", user.id, "Double authentification désactivée", request)
    db.commit()
    return {"ok": True}


@router.post("/users/{user_id}/totp/reset")
def totp_reset(user_id: str, request: Request, admin: User = Depends(require("admin")), db: Session = Depends(get_db)):
    """Téléphone perdu : un administrateur désactive la double authentification d'un compte (tracé)."""
    target = get_owned(db, User, user_id, admin)
    target.totp_enabled, target.totp_secret = False, None
    revoke_sessions(db, target.id, "totp_reinitialise")
    audit(db, admin, "totp_reset", "users", target.id, f"Double authentification réinitialisée – {target.full_name}", request)
    db.commit()
    return {"ok": True}


@router.get("/auth/me")
def me(principal=Depends(get_principal), db: Session = Depends(get_db)):
    agency = db.get(Agency, principal.agency_id)
    ag = {"id": agency.id, "name": agency.name, "is_demo": agency.is_demo, "siret": agency.siret, "address": agency.address,
          "email": agency.email, "phone": agency.phone}
    if principal.role == "guest":
        from .guest import guest_scope

        return {"user": {"id": principal.id, "full_name": principal.full_name, "email": principal.email, "role": "guest",
                         "role_label": "Invité", "version": 0},
                "agency": {"id": agency.id, "name": agency.name, "is_demo": agency.is_demo},
                "permissions": {"read": False, "write": False, "delete": False, "validate": False, "admin": False, "modules": {}},
                "guest": guest_scope(db, principal), "mode": get_settings().mode}
    return {"user": user_out(principal) | {"totp_enabled": bool(principal.totp_enabled)}, "agency": ag,
            "permissions": effective_permissions(principal), "mode": get_settings().mode,
            "session_idle_minutes": get_settings().session_idle_minutes}


@router.post("/auth/logout")
def logout(request: Request, principal=Depends(get_principal), db: Session = Depends(get_db)):
    if principal.role == "guest":
        sess = db.get(GuestSession, principal.session_id)
        if sess and not sess.revoked_at:
            sess.revoked_at = utcnow()
        log_connection(db, kind="deconnexion", success=True, request=request, agency_id=principal.agency_id,
                       identity=f"invité · {principal.invitation.label}", session_id=principal.session_id)
    else:
        sid = _current_sid(request)
        sess = db.get(UserSession, sid) if sid else None
        if sess and not sess.revoked_at:
            sess.revoked_at, sess.revoked_reason = utcnow(), "deconnexion"
        log_connection(db, kind="deconnexion", success=True, request=request, agency_id=principal.agency_id,
                       user_id=principal.id, identity=principal.email)
    db.commit()
    return {"ok": True}


@router.post("/auth/change-password")
def change_password(payload: dict, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    current, new = payload.get("current_password", ""), payload.get("new_password", "")
    if not isinstance(current, str) or not verify_password(current, user.password_hash):
        raise HTTPException(403, "Mot de passe actuel incorrect.")
    if not isinstance(new, str):  # audit de mission B08 : une valeur non textuelle provoquait une erreur serveur
        raise HTTPException(422, "Nouveau mot de passe : texte attendu.")
    validate_password_strength(new)
    user.password_hash = hash_password(payload["new_password"])
    user.must_change_password = False
    user.version += 1
    record_change(db, user, "update", user, {"password": "modifié"})
    n = revoke_sessions(db, user.id, "mot_de_passe_modifie", except_session=_current_sid(request))
    audit(db, user, "password_change", "users", user.id, f"{n} autre(s) session(s) fermée(s)" if n else None, request)
    db.commit()
    return {"ok": True}


@router.put("/agency")
def update_agency(payload: dict, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    a = db.get(Agency, user.agency_id)
    from ..validation import text

    for k, n in (("name", 200), ("siret", 20), ("address", 300), ("email", 200), ("phone", 50)):
        if k in payload:
            v = text(payload[k], {"name": "Nom de l'agence", "siret": "SIRET", "address": "Adresse", "email": "E-mail", "phone": "Téléphone"}[k], max_len=n)
            if k == "name" and not v:
                raise HTTPException(422, "Le nom de l'agence est obligatoire.")
            setattr(a, k, v)
    a.version += 1
    audit(db, user, "update", "agencies", a.id, "Coordonnées de l'agence")
    db.commit()
    return {"id": a.id, "name": a.name, "siret": a.siret, "address": a.address, "email": a.email, "phone": a.phone}


# ------------------------------------------------------------------ utilisateurs
@router.get("/users")
def list_users(user: User = Depends(require("read")), db: Session = Depends(get_db)):
    rows = db.query(User).filter(User.agency_id == user.agency_id, User.deleted.is_(False)).order_by(User.full_name).all()
    return [user_out(u) for u in rows]


@router.get("/roles")
def roles(user: User = Depends(get_current_user)):
    return [{"code": r, "label": ROLE_LABELS[r], "permissions": [p for p, rs in PERMISSIONS.items() if r in rs],
             "default_level": ROLE_DEFAULT_LEVEL[r]} for r in ROLES]


@router.get("/permissions/catalog")
def permissions_catalog(user: User = Depends(get_current_user)):
    return {"modules": [{"code": k, "label": v} for k, v in MODULES.items()],
            "levels": [{"code": k, "label": v} for k, v in LEVEL_LABELS.items()],
            "project_levels": [{"code": k, "label": LEVEL_LABELS[k]} for k in ("none", "read", "write")]}


@router.post("/users", status_code=201)
def create_user(payload: UserCreate, request: Request, admin: User = Depends(require("admin")), db: Session = Depends(get_db)):
    validate_password_strength(payload.password)
    email = normalize_email(payload.email)
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "Cette adresse e-mail est déjà utilisée.")
    data = payload.model_dump()
    data["email"] = email
    data["password_hash"] = hash_password(data.pop("password"))
    data["permissions"] = data.get("permissions") or {}
    u = create_obj(db, User, data, admin, request)
    u.password_hash = data["password_hash"]
    db.commit()
    return user_out(u)


@router.delete("/users/{user_id}")
def delete_user(user_id: str, request: Request, admin: User = Depends(require("admin")), db: Session = Depends(get_db)):
    """Suppression d'un compte : l'historique (journaux, auteurs) est conservé ; le compte ne peut plus se connecter."""
    target = get_owned(db, User, user_id, admin)
    if target.id == admin.id:
        raise HTTPException(409, "Vous ne pouvez pas supprimer votre propre compte.")
    if target.role == "admin":
        admins = db.query(User).filter(User.agency_id == admin.agency_id, User.role == "admin", User.active.is_(True),
                                       User.deleted.is_(False)).count()
        if admins <= 1:
            raise HTTPException(409, "Impossible de supprimer le dernier administrateur.")
    from ..crud import delete_obj

    target.active = False
    revoke_sessions(db, target.id, "compte_supprime")
    old_email = target.email
    target.email = f"supprime-{target.id[:8]}-{old_email}"[:200]  # libère l'adresse pour un nouveau compte
    delete_obj(db, target, admin, request)
    db.commit()
    return {"ok": True, "message": f"Compte de {target.full_name} supprimé ({old_email})."}


@router.put("/users/{user_id}")
def update_user(user_id: str, payload: UserUpdate, request: Request, current: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    target = get_owned(db, User, user_id, current)
    is_admin = current.role == "admin"
    if not is_admin and target.id != current.id:
        raise HTTPException(403, "Seul un administrateur peut modifier un autre utilisateur.")
    data = payload.model_dump(exclude_unset=True)
    version = data.pop("version", None)
    if not is_admin:
        for forbidden in ("role", "active", "permissions", "position", "weekly_hours"):
            data.pop(forbidden, None)
    if target.id == current.id and (data.get("role") not in (None, "admin") or data.get("active") is False):
        admins = db.query(User).filter(User.agency_id == current.agency_id, User.role == "admin", User.active.is_(True),
                                       User.deleted.is_(False)).count()
        if admins <= 1:
            raise HTTPException(409, "Impossible de retirer les droits du dernier administrateur.")
    pw = data.pop("password", None)
    if pw and target.id == current.id:
        # audit de mission B02 : changer SON mot de passe exige le mot de passe actuel et ferme les autres sessions ;
        # seule la route prévue le fait. Ici, une session volée suffisait à prendre le compte.
        raise HTTPException(422, "Pour changer votre propre mot de passe, utilisez « Mon compte › Mot de passe » : "
                                 "le mot de passe actuel y est demandé et vos autres sessions sont fermées.")
    was_active, old_role = target.active, target.role
    update_obj(db, target, data, current, version, request)
    if pw:
        validate_password_strength(pw)
        target.password_hash = hash_password(pw)
        if target.id != current.id:  # mot de passe connu de l'administrateur : la personne devra le changer
            target.must_change_password = True
        target.version += 1
        record_change(db, target, "update", current, {"password": "modifié"})
    if (was_active and not target.active) or (pw and target.id != current.id):
        revoke_sessions(db, target.id, "compte_desactive" if not target.active else "mot_de_passe_reinitialise")
    if old_role != target.role:
        audit(db, current, "role_change", "users", target.id, f"{target.full_name} : {ROLE_LABELS.get(old_role, old_role)} → "
              f"{ROLE_LABELS.get(target.role, target.role)}", request)
    db.commit()
    return user_out(target)
