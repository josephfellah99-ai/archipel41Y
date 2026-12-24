"""Point d'entrée FastAPI d'Archipel41 (serveur central et moteur local du mode bureau)."""
from __future__ import annotations

import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import APP_VERSION, ROOT_DIR, get_settings

if str(ROOT_DIR) not in sys.path:  # rend le paquet `ai` importable
    sys.path.insert(0, str(ROOT_DIR))

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from pydantic import ValidationError as PydanticValidationError  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from starlette.middleware.base import BaseHTTPMiddleware  # noqa: E402

from .routers import accueil, agenda, analysis, assistant, auth, calendar, collab, commercial, coordination, documents, economics, entities, fees, geo, guest, history, insights, mission, planning, quotes, reports, system, timesheets, urbanisme  # noqa: E402

log = logging.getLogger("archipel41")


def setup_logging() -> None:
    s = get_settings()
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s – %(message)s")
    root = logging.getLogger()
    root.setLevel(s.log_level)
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        fh = RotatingFileHandler(s.logs_dir / "archipel41.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)


class IdempotencyStore:
    """Réponses déjà données aux créations portant un identifiant client : mémoire du processus (rapide) puis base
    (table idempotency_keys, 24 h), pour que le rejeu ne crée pas de doublon même après un redémarrage du serveur.
    L'écriture en base se fait APRÈS l'exécution de la route, dans une transaction courte, sur une connexion qui lui est
    propre (hors de la réserve de connexions des routes). Constat du test de charge REL-02 : la route garde sa connexion
    jusqu'à l'envoi de la réponse ; puiser une seconde connexion dans la même réserve bloquait le serveur dès que toutes
    les connexions étaient prises par des créations simultanées (interblocage, probable cause de l'échec 1.7).
    Si la base refuse l'écriture, la réponse reste en mémoire et l'incident est consigné : rien n'est masqué."""

    TTL, MAX = 24 * 3600, 10_000

    def __init__(self):
        import threading
        from collections import OrderedDict

        self.memory: OrderedDict = OrderedDict()
        self._lock = threading.Lock()
        self._writes = 0
        self._engine = None
        self._url = None

    def _session(self):
        """Session sur une connexion ouverte pour l'occasion puis refermée (NullPool) : jamais prise sur la réserve des
        routes, donc jamais en attente d'une connexion qu'une route garde."""
        from sqlalchemy import create_engine, event
        from sqlalchemy.orm import Session
        from sqlalchemy.pool import NullPool

        url = get_settings().resolved_database_url()
        if self._engine is None or self._url != url:
            sqlite = url.startswith("sqlite")
            eng = create_engine(url, poolclass=NullPool, future=True,
                                connect_args={"check_same_thread": False, "timeout": 30} if sqlite else {})
            if sqlite:
                @event.listens_for(eng, "connect")
                def _pragmas(dbapi_conn, _):
                    cur = dbapi_conn.cursor()
                    cur.execute("PRAGMA busy_timeout=30000")
                    cur.close()
            self._engine, self._url = eng, url
        return Session(bind=self._engine, autoflush=False, expire_on_commit=False)

    def get(self, key: str):
        now = time.time()
        with self._lock:
            hit = self.memory.get(key)
        if hit and now - hit[0] < self.TTL:
            return hit[1], hit[2]
        from datetime import datetime, timedelta, timezone

        from .models import IdempotencyKey

        try:
            with self._session() as db:
                row = db.get(IdempotencyKey, key)
                if row and row.created_at >= datetime.now(timezone.utc) - timedelta(seconds=self.TTL):
                    return row.status, row.body.encode()
        except Exception:  # noqa: BLE001 — table absente (base non migrée) : la mémoire seule s'applique
            log.warning("anti-doublon : lecture en base impossible", exc_info=True)
        return None

    def put(self, key: str, user_id: str, status: int, body: bytes) -> None:
        with self._lock:
            self.memory[key] = (time.time(), status, body)
            while len(self.memory) > self.MAX:
                self.memory.popitem(last=False)
            self._writes += 1
            purge = self._writes % 200 == 1
        from datetime import datetime, timedelta, timezone

        from .models import IdempotencyKey

        try:
            with self._session() as db:
                if not db.get(IdempotencyKey, key):
                    db.add(IdempotencyKey(key=key, user_id=user_id, status=status, body=body.decode("utf-8", "replace")))
                if purge:
                    db.query(IdempotencyKey).filter(
                        IdempotencyKey.created_at < datetime.now(timezone.utc) - timedelta(seconds=self.TTL)).delete()
                db.commit()
        except Exception:  # noqa: BLE001 — consigné, la mémoire du processus continue de protéger
            log.warning("anti-doublon : écriture en base impossible, protection limitée à la mémoire", exc_info=True)


IDEMPOTENCY = IdempotencyStore()


def _session_still_valid(payload: dict) -> bool:
    """Le jeton d'une réponse rejouée doit encore ouvrir une session valide (non fermée, non expirée, compte actif)."""
    from fastapi import HTTPException as _HTTPException

    from .db import SessionLocal
    from .models import User
    from .security import _check_session

    if payload.get("typ") != "access":
        return False
    db = SessionLocal()
    try:
        _check_session(db, payload)
        user = db.get(User, payload.get("sub"))
        return bool(user and user.active and not user.deleted and user.agency_id == payload.get("agency")
                    and not getattr(user, "must_change_password", False))
    except _HTTPException:
        return False
    finally:
        db.close()


class Idempotency(BaseHTTPMiddleware):
    """Rejeu sans doublon des créations (POST) portant un identifiant client X-Client-Id : si la même personne renvoie la
    même création (coupure réseau, file hors connexion), la réponse déjà obtenue est renvoyée et rien n'est recréé.
    Couvre toutes les routes de création, pas seulement les routes génériques (audit 1.7). Persistant depuis 1.10 :
    voir IdempotencyStore."""

    SKIP = ("/api/auth/", "/api/setup", "/api/guest/", "/api/sync/", "/api/demo", "/api/share/")

    async def dispatch(self, request: Request, call_next):
        cid = request.headers.get("x-client-id", "")
        path = request.url.path
        if request.method != "POST" or len(cid) != 36 or not path.startswith("/api/") or path.startswith(self.SKIP):
            return await call_next(request)
        import hashlib

        from starlette.concurrency import run_in_threadpool
        from starlette.responses import Response

        from .security import decode_token

        auth = request.headers.get("authorization", "")
        try:
            payload = decode_token(auth.split(" ", 1)[1]) if auth.lower().startswith("bearer ") else {}
        except Exception:  # noqa: BLE001 — jeton invalide : la route le refusera elle-même
            payload = {}
        sub = payload.get("sub")
        if not sub:
            return await call_next(request)
        key = hashlib.sha256(f"{sub}|{cid}|{path}".encode()).hexdigest()
        hit = await run_in_threadpool(IDEMPOTENCY.get, key)
        if hit and not await run_in_threadpool(_session_still_valid, payload):
            # audit de mission S09 : session fermée, expirée ou compte désactivé → pas de rejeu ; la route répond 401/403
            return await call_next(request)
        if hit:
            return Response(content=hit[1], status_code=hit[0], media_type="application/json", headers={"X-Idempotent-Replay": "1"})
        response = await call_next(request)
        if 200 <= response.status_code < 300 and (response.headers.get("content-type") or "").startswith("application/json"):
            body = b"".join([chunk async for chunk in response.body_iterator])
            if len(body) < 2_000_000:
                # enregistré AVANT de répondre : si la réponse se perd, le rejeu retrouvera la création
                await run_in_threadpool(IDEMPOTENCY.put, key, str(sub), response.status_code, body)
            headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
            return Response(content=body, status_code=response.status_code, headers=headers, media_type=response.media_type)
        return response


ACTIVE_TYPES = {"image/svg+xml", "text/html", "application/xhtml+xml", "text/xml", "application/xml", "text/javascript",
                "application/javascript", "text/xsl"}


class BodyLimit:
    """Refuse (413) une requête dont la taille annoncée dépasse ARCHIPEL_MAX_REQUEST_MB, avant d'en lire le contenu :
    un envoi démesuré ne remplit plus la mémoire du serveur (audit 1.9). Restauration d'une sauvegarde et synchronisation
    (administrateur) exclues : une sauvegarde complète peut être plus volumineuse."""

    EXEMPT = ("/api/restore", "/api/backups/inspect", "/api/sync/")

    def __init__(self, app, limit_mb: int):
        self.app, self.limit = app, limit_mb * 1024 * 1024

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not scope.get("path", "").startswith(self.EXEMPT):
            raw = dict(scope.get("headers") or []).get(b"content-length")
            try:
                size = int(raw) if raw is not None else 0
            except ValueError:
                size = -1
            if size < 0 or size > self.limit:
                msg = (self._too_large() if size > 0 else "Taille de la requête invalide.")
                await JSONResponse({"detail": msg}, status_code=413 if size > 0 else 400)(scope, receive, send)
                return
            if raw is None:
                # audit de mission S07 : sans Content-Length (envoi « chunked »), la taille n'est connue qu'en lisant :
                # les octets reçus sont comptés et la lecture s'arrête (413) dès que la limite est dépassée
                await self._counted(scope, receive, send)
                return
        await self.app(scope, receive, send)

    def _too_large(self) -> str:
        return (f"Envoi trop volumineux (maximum {self.limit // (1024 * 1024)} Mo par envoi) : rien n'a été enregistré. "
                "Envoyez les fichiers en plusieurs fois.")

    async def _counted(self, scope, receive, send):
        from starlette.exceptions import HTTPException as StarletteHTTPException

        limit, state = self.limit, {"bytes": 0, "over": False, "started": False, "replaced": False}
        too_large = self._too_large()

        async def limited_receive():
            message = await receive()
            if message.get("type") == "http.request":
                state["bytes"] += len(message.get("body") or b"")
                if state["bytes"] > limit:
                    state["over"] = True
                    raise StarletteHTTPException(413, too_large)  # arrête la lecture ; la réponse est remplacée ci-dessous
            return message

        async def answer_413():
            state["started"] = state["replaced"] = True
            await JSONResponse({"detail": too_large}, status_code=413)(scope, receive, send)

        async def tracked_send(message):
            if state["replaced"]:
                return  # réponse de l'application (souvent 400 « corps illisible ») remplacée par le 413
            if message.get("type") == "http.response.start":
                if state["over"]:
                    await answer_413()
                    return
                state["started"] = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except Exception:
            if not state["over"] or state["started"]:
                raise
            await answer_413()


OAUTH_RETURN_PAGE = "/api/calendar/oauth/callback"


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start = time.time()
        response = await call_next(request)
        h = response.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "SAMEORIGIN")
        h.setdefault("Referrer-Policy", "same-origin")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(self)")
        if request.url.path.startswith("/api/"):
            h.setdefault("Cache-Control", "no-store")
            # audit 1.9 : un fichier servi par l'API qui peut contenir du script (SVG, HTML, XML) est isolé, quel que soit
            # le point d'accès (lien de partage, invité, photo de réserve…) : il ne peut rien exécuter sur l'application
            ctype = (h.get("content-type") or "").split(";")[0].strip().lower()
            if request.url.path == OAUTH_RETURN_PAGE and ctype == "text/html":
                # page de fin de connexion d'un agenda (HTML entièrement produit et échappé par le serveur) : aucun script,
                # aucun contenu externe ; pas de « sandbox », qui empêcherait le retour automatique (audit de mission S11)
                h["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
            elif ctype in ACTIVE_TYPES or ctype.endswith("+xml"):
                h["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'"
        elif not request.url.path.startswith("/assets/"):
            h.setdefault("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data: blob: https:; "  # fonds de carte et services cartographiques (images uniquement)
                         "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-src 'self' blob:; "
                         "object-src 'self' blob:; font-src 'self' data:; worker-src 'self'")
        if request.url.scheme == "https":
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.url.path.startswith("/api/") and request.method != "GET":
            log.info("%s %s → %s (%.0f ms)", request.method, request.url.path, response.status_code, (time.time() - start) * 1000)
        return response


def run_migrations() -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT_DIR / "database" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT_DIR / "database" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", get_settings().resolved_database_url().replace("%", "%%"))
    backup_before_migration(cfg)
    command.upgrade(cfg, "head")


def backup_before_migration(cfg) -> str | None:
    """Sauvegarde de la base avant toute migration de schéma (base existante seulement).
    SQLite : copie cohérente du fichier ; PostgreSQL : pg_dump si l'outil est disponible (image Docker du serveur).
    Retourne le chemin de la sauvegarde, ou None si aucune migration n'est en attente."""
    import shutil
    import sqlite3
    import subprocess
    from datetime import datetime

    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine

    s = get_settings()
    url = s.resolved_database_url()
    head = ScriptDirectory.from_config(cfg).get_current_head()
    eng = create_engine(url)
    try:
        with eng.connect() as conn:
            current = MigrationContext.configure(conn).get_current_revision()
    finally:
        eng.dispose()
    if current is None or current == head:
        return None  # base neuve ou déjà à jour
    target = s.backups_dir / "_avant_migration"
    target.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if s.is_sqlite:
        src = url.split("sqlite:///", 1)[1]
        out = target / f"base_{current}_vers_{head}_{stamp}.db"
        with sqlite3.connect(src) as a, sqlite3.connect(out) as b:
            a.backup(b)
        log.info("Sauvegarde avant migration %s → %s : %s", current, head, out)
        return str(out)
    if shutil.which("pg_dump"):
        out = target / f"base_{current}_vers_{head}_{stamp}.dump"
        import os

        from sqlalchemy.engine import make_url

        u = make_url(url)
        env = {**os.environ, "PGPASSWORD": u.password or ""}  # jamais en ligne de commande ni dans un journal
        args = ["pg_dump", "-Fc", "-f", str(out), "-h", u.host or "localhost", "-p", str(u.port or 5432),
                "-U", u.username or "", u.database or ""]
        r = subprocess.run(args, capture_output=True, timeout=3600, env=env)
        if r.returncode == 0:
            log.info("Sauvegarde avant migration %s → %s : %s", current, head, out)
            return str(out)
        log.error("Sauvegarde avant migration impossible (pg_dump, code %s) : migration interrompue.", r.returncode)
        raise RuntimeError("Sauvegarde avant migration impossible : la base n'a pas été modifiée.")
    log.warning("pg_dump introuvable : sauvegardez la base PostgreSQL avant la mise à jour (guide d'hébergement).")
    return None


def create_app(migrate: bool = True) -> FastAPI:
    s = get_settings()
    setup_logging()
    if migrate:
        run_migrations()
    app = FastAPI(title="Archipel41 API", version=APP_VERSION,
                  description="API REST d'Archipel41 – gestion intelligente d'une agence d'architecture.",
                  docs_url="/api/docs" if s.api_docs else None, redoc_url="/api/redoc" if s.api_docs else None,
                  openapi_url="/api/openapi.json" if s.api_docs else None)
    app.add_middleware(Idempotency)
    app.add_middleware(SecurityHeaders)
    app.add_middleware(BodyLimit, limit_mb=s.max_request_mb)
    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in s.cors_origins.split(",")],
                           allow_credentials=False, allow_methods=["*"], allow_headers=["*"])

    def _validation_response(raw_errors) -> JSONResponse:
        errors, details = [], []
        for e in raw_errors:
            loc = ".".join(str(x) for x in e.get("loc", []) if x not in ("body", "query"))
            msg = e.get("msg", "").replace("Value error, ", "")
            errors.append(f"{loc} : {msg}" if loc else msg)
            details.append({"loc": [str(x) for x in e.get("loc", [])], "msg": msg, "type": e.get("type")})
        return JSONResponse(status_code=422, content={"detail": "Données invalides – " + " ; ".join(errors), "errors": details})

    def _log_validation(request: Request, raw_errors) -> None:
        """Problèmes de validation des formulaires : consignés (champ et motif, jamais la valeur saisie)."""
        from .security import module_for_path
        from .services.journal import log_error_isolated

        user = getattr(request.state, "user", None)
        fields = [{"champ": ".".join(str(x) for x in e.get("loc", []) if x not in ("body", "query")), "motif": e.get("msg", "")[:200]} for e in raw_errors][:20]
        log_error_isolated(source="validation", severity="avertissement", module=module_for_path(request.url.path),
                           message="Formulaire refusé : " + ", ".join(f["champ"] or "?" for f in fields), path=f"{request.method} {request.url.path}",
                           agency_id=getattr(user, "agency_id", None),
                           user_id=None if str(getattr(user, "id", "")).startswith("guest:") else getattr(user, "id", None), context={"champs": fields})

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        _log_validation(request, exc.errors())
        return _validation_response(exc.errors())

    @app.exception_handler(PydanticValidationError)
    async def model_validation_handler(request: Request, exc: PydanticValidationError):
        _log_validation(request, exc.errors())
        return _validation_response(exc.errors())

    from .services.exports import UnsupportedFormat

    @app.exception_handler(UnsupportedFormat)
    async def export_format_handler(request: Request, exc: UnsupportedFormat):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(Exception)
    async def crash_handler(request: Request, exc: Exception):
        log.exception("Erreur non gérée sur %s %s", request.method, request.url.path)
        from sqlalchemy.exc import SQLAlchemyError

        from .security import module_for_path
        from .services.journal import log_error_isolated

        user = getattr(request.state, "user", None)

        def _attr(name):  # l'utilisateur peut être détaché de sa session après une erreur de base : ne jamais relancer d'erreur ici
            try:
                return getattr(user, name, None)
            except Exception:  # noqa: BLE001
                return None
        uid, aid = _attr("id"), _attr("agency_id")
        source = "base" if isinstance(exc, SQLAlchemyError) else "python"
        ref = log_error_isolated(source=source, severity="critique" if source == "base" else "erreur", module=module_for_path(request.url.path),
                                 message=f"{type(exc).__name__} : {str(exc)[:2000]}", path=f"{request.method} {request.url.path}",
                                 agency_id=aid, user_id=None if str(uid or "").startswith("guest:") else uid,
                                 context={"exception": type(exc).__name__, "trace": "".join(__import__("traceback").format_exception(exc))[-3500:]})
        msg = "Erreur interne : l'incident a été consigné dans le journal" + (f" (référence {ref})." if ref else ".")
        return JSONResponse(status_code=500, content={"detail": msg, "ref": ref})

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": APP_VERSION, "mode": s.mode}

    # Les routes spécifiques précèdent les routes CRUD génériques (/{id})
    for r in (auth.router, guest.router, accueil.router, collab.router, history.router, calendar.router, geo.router, documents.router, quotes.router, analysis.router, agenda.router, planning.router, urbanisme.router,
              assistant.router, insights.router, reports.router, system.router, coordination.router, coordination.public, mission.router, fees.router, timesheets.router, economics.router, commercial.router, entities.extra, *entities.routers):
        app.include_router(r)

    dist = Path(s.frontend_dist)
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": "Ressource API introuvable."}, status_code=404)
            target = (dist / path).resolve()
            if path and target.is_file() and dist.resolve() in target.parents:
                return FileResponse(target)
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    if s.mode == "desktop":
        from .services import sync

        sync.start_background()
    if os.environ.get("ARCHIPEL_ENV") != "test":
        from .services import calendar_sync

        calendar_sync.start_background()
    log.info("Archipel41 %s démarré (mode %s, base %s)", APP_VERSION, s.mode, "SQLite" if s.is_sqlite else "PostgreSQL")
    return app
