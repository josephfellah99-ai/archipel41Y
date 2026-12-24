"""Configuration d'Archipel41.

Toutes les valeurs proviennent de variables d'environnement (ou d'un fichier .env).
Aucun secret n'est codé en dur : SECRET_KEY est généré et stocké dans le dossier
de données s'il n'est pas fourni.
"""
from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

APP_VERSION = "1.12.0"
ROOT_DIR = Path(__file__).resolve().parents[3]  # .../ARCHIPEL41


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARCHIPEL_", env_file=".env", extra="ignore")

    # "server" (base centrale partagée) ou "desktop" (base locale d'un poste)
    mode: str = "server"
    env: str = "development"  # development | production | test
    # Description publique de l'API (OpenAPI / Swagger) : désactivée par défaut (information utile à un attaquant)
    api_docs: bool = False
    data_dir: Path = Path(os.environ.get("ARCHIPEL_DATA_DIR", str(ROOT_DIR / "var")))
    database_url: str = ""
    secret_key: str = ""
    access_token_minutes: int = 60 * 12
    # Fermeture d'une session sans activité (minutes) ; postes synchronisés : durée et inactivité propres
    session_idle_minutes: int = 240
    device_session_days: int = 30
    # « Rester connecté sur ce poste » (case de l'écran de connexion, décision de l'agence du 16/12/2026)
    remember_session_days: int = 30
    device_idle_days: int = 14
    media_token_minutes: int = 15
    cors_origins: str = ""
    frontend_dist: Path = ROOT_DIR / "web" / "frontend" / "dist"
    host: str = "127.0.0.1"
    port: int = 8041
    # Adresses (ou réseaux CIDR) des proxys dont l'en-tête X-Forwarded-For / X-Forwarded-Proto est cru (audit de mission
    # S04) : sans cela, derrière le Caddy du docker-compose, toutes les requêtes portaient l'adresse du conteneur proxy
    # (limitation des tentatives commune à toute l'agence, journal des connexions faux, schéma http).
    trusted_proxies: str = "127.0.0.1,::1"
    max_upload_mb: int = 200
    # Taille maximale d'une requête (envoi de plusieurs fichiers compris), refusée AVANT lecture (audit 1.9) ;
    # la restauration d'une sauvegarde (administrateur) et la synchronisation n'y sont pas soumises
    max_request_mb: int = 1024
    tesseract_cmd: str = ""
    libreoffice_cmd: str = ""
    log_level: str = "INFO"

    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'archipel41.db').as_posix()}"

    @property
    def is_sqlite(self) -> bool:
        return self.resolved_database_url().startswith("sqlite")

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "files"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def demo_environment(self) -> bool:
        """Dossier de données de l'environnement de DÉMONSTRATION (marqueur posé par scripts/demo/demo_agence.py) :
        aucune agence réelle ne peut y être créée."""
        return (self.data_dir / ".archipel41-demo").is_file()


def _ensure_secret(s: Settings) -> Settings:
    s.data_dir.mkdir(parents=True, exist_ok=True)
    for d in (s.files_dir, s.backups_dir, s.logs_dir):
        d.mkdir(parents=True, exist_ok=True)
    if not s.secret_key:
        key_file = s.data_dir / ".secret_key"
        if key_file.exists():
            s.secret_key = key_file.read_text().strip()
        else:
            s.secret_key = secrets.token_urlsafe(48)
            key_file.write_text(s.secret_key)
            try:
                os.chmod(key_file, 0o600)
            except OSError:
                pass
    return s


@lru_cache
def get_settings() -> Settings:
    return _ensure_secret(Settings())


def reset_settings_cache() -> None:
    get_settings.cache_clear()
