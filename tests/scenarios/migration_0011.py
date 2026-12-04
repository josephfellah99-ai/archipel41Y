"""Contrôle de la migration 0011 (version validée) : montée jusqu'à 0011, retour arrière, nouvelle montée.

    .venv/bin/python tests/scenarios/migration_0011.py [URL_POSTGRESQL]

Toujours sur une base SQLite TEMPORAIRE ; en plus sur PostgreSQL si une URL est donnée (base de test vide, extensions
postgis et vector déjà créées par un superutilisateur, comme database/init-extensions.sql). Aucune base réelle n'est visée :
l'URL est imposée à Alembic, jamais lue dans alembic.ini. Résultat : tests/reports/migration_0011.json
"""
import json
import sys
import tempfile
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

ROOT = Path(__file__).resolve().parents[2]
COLS = ("validated_at", "validated_by")


def check(url: str) -> dict:
    cfg = Config(str(ROOT / "database" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "database" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)

    def state():
        eng = create_engine(url)
        try:
            with eng.connect() as c:
                v = c.execute(text("select version_num from alembic_version")).scalar()
            cols = [x["name"] for x in inspect(eng).get_columns("document_versions")]
            return {"version": v, "colonnes_0011": [c for c in COLS if c in cols], "colonnes_total": len(cols)}
        finally:
            eng.dispose()

    out = {}
    command.upgrade(cfg, "0011")
    out["montée (0011)"] = state()
    command.downgrade(cfg, "0010")
    out["retour arrière (0010)"] = state()
    command.upgrade(cfg, "0011")
    out["nouvelle montée (0011)"] = state()
    ok = (out["montée (0011)"]["version"] == "0011" and out["montée (0011)"]["colonnes_0011"] == list(COLS)
          and out["retour arrière (0010)"]["version"] == "0010" and not out["retour arrière (0010)"]["colonnes_0011"]
          and out["nouvelle montée (0011)"] == out["montée (0011)"])
    out["_ok"] = ok
    return out


def main() -> None:
    sys.path[:0] = [str(ROOT), str(ROOT / "web" / "backend")]
    report = {}
    with tempfile.TemporaryDirectory() as tmp:
        report["sqlite"] = check(f"sqlite:///{Path(tmp) / 'mig.db'}")
    if len(sys.argv) > 1:
        report["postgresql"] = check(sys.argv[1])
    dest = ROOT / "tests" / "reports" / "migration_0011.json"
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in report.items():
        print(f"{'✔' if v['_ok'] else '✘'} migration 0011 sur {k} : " + " → ".join(f"{s['version']}" for n, s in v.items() if not n.startswith("_")))
    sys.exit(0 if all(v["_ok"] for v in report.values()) else 1)


if __name__ == "__main__":
    main()
