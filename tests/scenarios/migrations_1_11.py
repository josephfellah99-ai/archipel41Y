"""Audit 1.11 — chaîne complète des migrations, dans les deux sens, sur SQLite et PostgreSQL.

    .venv/bin/python tests/scenarios/migrations_1_11.py [URL_POSTGRESQL_DE_TEST_VIDE]

Base SQLite TEMPORAIRE, plus PostgreSQL si une URL de base de test VIDE est donnée (extensions déjà créées comme
database/init-extensions.sql). L'URL est imposée à Alembic, jamais lue dans alembic.ini : aucune base réelle n'est visée.

Vérifie, pour chaque moteur :
  1. montée de la base vide jusqu'à la dernière version (head) ;
  2. écart entre le schéma obtenu et les modèles de l'application (tables, colonnes, index manquants ou en trop) ;
  3. retour arrière étape par étape jusqu'à la base vide (aucune table applicative restante) ;
  4. nouvelle montée complète (la chaîne est rejouable).
Résultat : tests/reports/migrations_1_11.json
"""
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "web" / "backend")]


# Objets propres à PostgreSQL créés volontairement par la migration 0002 (PostGIS et index plein texte), hors modèles
PG_ATTENDUS = {"remove_column parcel_analyses.geom", "remove_column projects.geom", "remove_index ix_chunks_fts (document_chunks)",
               "remove_index ix_document_versions_fts (document_versions)", "remove_index ix_parcel_analyses_geom (parcel_analyses)",
               "remove_index ix_projects_geom (projects)", "remove_table spatial_ref_sys"}


def _ecarts(eng) -> list[str]:
    from app import models  # noqa: F401  (enregistre toutes les tables)
    from app.db import Base

    import warnings

    warnings.filterwarnings("ignore", message="Did not recognize type 'geometry'")
    with eng.connect() as c:
        diff = compare_metadata(MigrationContext.configure(c), Base.metadata)
    out = []
    for d in diff:
        d = d[0] if isinstance(d, list) else d
        kind = d[0]
        # seules comptent les structures absentes ou en trop ; les variations de type/commentaire propres au moteur sont ignorées
        if kind in ("add_table", "remove_table"):
            out.append(f"{kind} {d[1].name}")
        elif kind in ("add_column", "remove_column"):
            out.append(f"{kind} {d[2]}.{d[3].name}")
        elif kind in ("add_index", "remove_index"):
            out.append(f"{kind} {d[1].name} ({d[1].table.name})")
    return sorted(set(out) - PG_ATTENDUS) if eng.dialect.name == "postgresql" else sorted(out)


def check(url: str) -> dict:
    cfg = Config(str(ROOT / "database" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "database" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    script = ScriptDirectory.from_config(cfg)
    revs = [r.revision for r in script.walk_revisions("base", "heads")][::-1]
    eng = create_engine(url)
    out: dict = {"versions": revs, "etapes": []}

    def tables():
        return sorted(t for t in inspect(eng).get_table_names() if t not in ("alembic_version", "spatial_ref_sys"))

    try:
        command.upgrade(cfg, "head")
        n_head = len(tables())
        ecarts = _ecarts(eng)
        out["etapes"].append({"etape": "montée complète", "tables": n_head, "ecarts_modeles": ecarts})
        down_ok = True
        for r in revs[::-1]:
            try:
                command.downgrade(cfg, "-1")
            except Exception as exc:  # échec rapporté tel quel
                down_ok = False
                out["etapes"].append({"etape": f"retour arrière depuis {r}", "erreur": f"{type(exc).__name__}: {exc}"[:500]})
                break
        rest = tables()
        out["etapes"].append({"etape": "retour arrière complet", "ok": down_ok, "tables_restantes": rest})
        command.upgrade(cfg, "head")
        out["etapes"].append({"etape": "nouvelle montée", "tables": len(tables())})
        out["ok"] = down_ok and not rest and len(tables()) == n_head and not ecarts
    finally:
        eng.dispose()
    return out


def main():
    res = {"date": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with tempfile.TemporaryDirectory() as d:
        res["sqlite"] = check(f"sqlite:///{d}/migrations.db")
    if len(sys.argv) > 1:
        res["postgresql"] = check(sys.argv[1])
    else:
        res["postgresql"] = {"ok": None, "non_execute": "aucune URL de base PostgreSQL de test fournie"}
    p = ROOT / "tests" / "reports" / "migrations_1_11.json"
    p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    for k in ("sqlite", "postgresql"):
        print(k, "OK" if res[k].get("ok") else ("NON EXÉCUTÉ" if res[k].get("ok") is None else "ÉCHEC"))
    sys.exit(0 if all(res[k].get("ok") in (True, None) for k in ("sqlite", "postgresql")) else 1)


if __name__ == "__main__":
    main()
