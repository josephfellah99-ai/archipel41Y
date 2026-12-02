#!/usr/bin/env python3
"""Environnement de DÉMONSTRATION d'ARCHIPEL41 : 20 opérations fictives dans une base SÉPARÉE.

    python scripts/demo/demo_agence.py creer           crée var-demo/ (base SQLite, fichiers, clé) et l'agence fictive
    python scripts/demo/demo_agence.py reinitialiser   efface var-demo/ (après contrôle : rien que du fictif) et recrée
    python scripts/demo/demo_agence.py etat            résume le contenu de la base de démonstration
    python scripts/demo/demo_agence.py serveur         lance l'application SUR la base de démonstration (port 8042)

Trois environnements, jamais mélangés :
  - Développement : var/ (ou ARCHIPEL_DATA_DIR) — modifications et corrections ;
  - Démonstration : var-demo/ — ce script, marqueur .archipel41-demo, agence « [DÉMO] … » marquée is_demo ;
  - Production   : la base de l'agence (ARCHIPEL_ENV=production, souvent PostgreSQL) — ce script refuse d'y toucher.

Garde-fous : refus si ARCHIPEL_ENV=production (environnement ou .env) ; refus si le dossier visé est le dossier de données
par défaut (var/) ou celui de l'environnement ; refus d'écrire dans un dossier non vide sans marqueur ; refus de réinitialiser
si la base contient une agence non fictive ou un compte hors des domaines de démonstration. La base est toujours un fichier
SQLite DANS le dossier de démonstration : aucune URL de base extérieure n'est utilisée.
Le mot de passe des comptes fictifs est tiré au hasard et écrit dans var-demo/IDENTIFIANTS-DEMO.txt (jamais versionné).
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import sqlite3
import string
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MARKER = ".archipel41-demo"
DEMO_DOMAINS = ("agence-demo.archipel41.demo", "archipel41.demo")


def fail(msg: str) -> None:
    print(f"REFUS : {msg}", file=sys.stderr)
    sys.exit(2)


def _dotenv(name: str) -> str | None:
    for f in (Path.cwd() / ".env", ROOT / ".env", ROOT / "web" / "backend" / ".env"):
        if f.is_file():
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.strip().startswith(f"{name}="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def guard_environment(target: Path) -> None:
    env = (os.environ.get("ARCHIPEL_ENV") or _dotenv("ARCHIPEL_ENV") or "").lower()
    if env == "production":
        fail("ARCHIPEL_ENV=production : la démonstration ne s'installe jamais sur un environnement de production.")
    forbidden = {(ROOT / "var").resolve()}
    for v in (os.environ.get("ARCHIPEL_DATA_DIR"), _dotenv("ARCHIPEL_DATA_DIR")):
        if v:
            forbidden.add(Path(v).resolve())
    if target.resolve() in forbidden:
        fail(f"{target} est le dossier de données de l'environnement courant (développement ou production).")


def password() -> str:
    alphabet = string.ascii_letters + string.digits
    core = "".join(secrets.choice(alphabet) for _ in range(14))
    return f"Demo-{core}#41"


def check_only_fictitious(target: Path) -> None:
    """Avant tout effacement : marqueur présent, aucune agence réelle, aucun compte hors domaine de démonstration."""
    if not (target / MARKER).is_file():
        fail(f"{target} ne porte pas le marqueur {MARKER} : ce n'est pas un environnement de démonstration, rien n'est effacé.")
    db = target / "archipel41.db"
    if not db.exists():
        return
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        real = con.execute("select count(*) from agencies where coalesce(is_demo,0)=0").fetchone()[0]
        users = [r[0] for r in con.execute("select email from users")]
    finally:
        con.close()
    if real:
        fail(f"la base {db} contient {real} agence(s) non fictive(s) : réinitialisation refusée.")
    odd = [u for u in users if not u.lower().endswith(DEMO_DOMAINS)]
    if odd:
        fail(f"la base contient {len(odd)} compte(s) hors des domaines de démonstration : réinitialisation refusée.")


def use_demo_env(target: Path) -> None:
    """Toutes les valeurs passent par l'environnement : elles priment sur un éventuel .env."""
    os.environ["ARCHIPEL_DATA_DIR"] = str(target.resolve())
    os.environ["ARCHIPEL_DATABASE_URL"] = f"sqlite:///{(target.resolve() / 'archipel41.db').as_posix()}"
    os.environ["ARCHIPEL_ENV"] = "development"
    os.environ["ARCHIPEL_MODE"] = "server"
    os.environ.pop("ARCHIPEL_SECRET_KEY", None)
    sys.path[:0] = [str(ROOT), str(ROOT / "web" / "backend"), str(ROOT / "database" / "seeds")]
    import logging

    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)


def create(target: Path, volume: int) -> None:
    guard_environment(target)
    if target.exists() and any(target.iterdir()):
        if (target / MARKER).is_file():
            fail(f"{target} contient déjà une démonstration : utilisez « reinitialiser ».")
        fail(f"{target} n'est pas vide et n'est pas un environnement de démonstration.")
    target.mkdir(parents=True, exist_ok=True)
    (target / MARKER).write_text(json.dumps({"cree_le": time.strftime("%Y-%m-%d %H:%M:%S"), "outil": "scripts/demo/demo_agence.py",
                                             "contenu": "données FICTIVES de démonstration"}, ensure_ascii=False), encoding="utf-8")
    use_demo_env(target)
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import create_app

    s = get_settings()
    assert s.data_dir.resolve() == target.resolve() and s.is_sqlite, "configuration inattendue : arrêt"
    import agence_demo

    pw = password()
    t0 = time.perf_counter()
    import logging

    app = create_app()
    logging.getLogger("archipel41").setLevel(logging.WARNING)  # pas de trace de chaque requête de construction
    with TestClient(app, base_url="http://demo.local") as client:
        info = agence_demo.build(client, pw, log=lambda m: print(f"  · {m}"), volume_docs=volume)
    from app.db import SessionLocal
    from app.models import Agency

    db = SessionLocal()
    for a in db.query(Agency).all():  # base neuve : la seule agence est l'agence fictive
        a.is_demo = True
    db.commit()
    db.close()
    lines = ["ARCHIPEL41 — ENVIRONNEMENT DE DÉMONSTRATION (données fictives)", "",
             f"Mot de passe commun des comptes fictifs : {pw}", "Ce fichier reste dans var-demo/ ; il n'est jamais versionné.", "",
             "Comptes :"]
    lines += [f"  {k}@{info['domain']}" for k in info["users"]]
    lines += ["", "Codes invités temporaires :"] + [f"  {c['code']}  — {c['invite']} ({c['operation']}), expire {c['expire']}" for c in info["invitations"]]
    ident = target / "IDENTIFIANTS-DEMO.txt"
    ident.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(ident, 0o600)
    st = info["stats"]
    (target / "resume-demo.json").write_text(json.dumps({"stats": st, "duree_s": round(time.perf_counter() - t0, 1),
                                                         "operations": info["projects"]}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Démonstration créée en {time.perf_counter() - t0:.0f} s dans {target}")
    print(json.dumps({k: v for k, v in st.items() if k != "erreurs"}, ensure_ascii=False))
    print(f"Identifiants : {ident}  (mot de passe non affiché ici)")


def reset(target: Path, volume: int) -> None:
    guard_environment(target)
    if target.exists():
        check_only_fictitious(target)
        shutil.rmtree(target)
    create(target, volume)


def state(target: Path) -> None:
    check_only_fictitious(target)
    con = sqlite3.connect(f"file:{target / 'archipel41.db'}?mode=ro", uri=True)
    q = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    print(json.dumps({"agences": q("select count(*) from agencies"), "operations": q("select count(*) from projects"),
                      "comptes": q("select count(*) from users"), "documents": q("select count(*) from documents"),
                      "statuts": dict(con.execute("select status, count(*) from projects group by status").fetchall())},
                     ensure_ascii=False, indent=1))
    con.close()


def serve(target: Path, port: int) -> None:
    guard_environment(target)
    check_only_fictitious(target)
    use_demo_env(target)
    os.environ["ARCHIPEL_PORT"] = str(port)
    os.chdir(ROOT / "web" / "backend")
    print(f"Démonstration : http://127.0.0.1:{port}  (base {target / 'archipel41.db'})")
    os.execv(sys.executable, [sys.executable, "-m", "app"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["creer", "reinitialiser", "etat", "serveur"])
    ap.add_argument("--dossier", default=str(ROOT / "var-demo"), help="dossier de l'environnement de démonstration")
    ap.add_argument("--volume", type=int, default=300, help="pièces supplémentaires sur l'opération à gros volume (0 : aucune)")
    ap.add_argument("--port", type=int, default=8042)
    a = ap.parse_args()
    target = Path(a.dossier)
    {"creer": lambda: create(target, a.volume), "reinitialiser": lambda: reset(target, a.volume),
     "etat": lambda: state(target), "serveur": lambda: serve(target, a.port)}[a.action]()


if __name__ == "__main__":
    main()
