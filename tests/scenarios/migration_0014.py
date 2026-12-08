"""Contrôle de la migration 0014 (1.10, refonte étape 1 : anti-doublon persistant) et de la chaîne 0011 → 0014.

    .venv/bin/python tests/scenarios/migration_0014.py [URL_POSTGRESQL]

Base SQLite TEMPORAIRE, plus PostgreSQL si une URL de base de test vide est donnée (extensions déjà créées, comme
database/init-extensions.sql). L'URL est imposée à Alembic, jamais lue dans alembic.ini : aucune base réelle n'est visée.
Vérifie : montée 0010 → 0014 étape par étape, données existantes intactes, table idempotency_keys créée puis utilisable,
retour arrière 0014 → 0010 étape par étape (table supprimée, données intactes), nouvelle montée.
Résultat : tests/reports/migration_0014.json
"""
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "web" / "backend")]


def check(url: str) -> dict:
    cfg = Config(str(ROOT / "database" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "database" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    eng = create_engine(url)
    out: dict = {"etapes": []}

    def state(label):
        with eng.connect() as c:
            v = c.execute(text("select version_num from alembic_version")).scalar()
            n = c.execute(text("select count(*) from projects where code = 'TST-14'")).scalar()
        has = "idempotency_keys" in inspect(eng).get_table_names()
        out["etapes"].append({"etape": label, "version": v, "projet_conserve": n == 1, "table_anti_doublon": has})
        return v, n == 1, has

    try:
        command.upgrade(cfg, "0010")
        with eng.begin() as c:
            t = datetime.now(timezone.utc)
            c.execute(text("insert into agencies (id, name, is_demo, created_at, version) values "
                           "('ag-tst-14', '[TEST] Agence 0014', false, :t, 1)"), {"t": t})
            c.execute(text("insert into projects (id, agency_id, code, name, status, phases, team, terrain, progress, confidential, "
                           "created_at, updated_at, version, deleted, dirty, base_version) values ('pr-tst-14', 'ag-tst-14', 'TST-14', "
                           "'[TEST] Opération', 'etude', '[]', '[]', '{}', 0, false, :t, :t, 1, false, false, 0)"), {"t": t})
        up = [state("0010")]
        for rev in ("0011", "0012", "0013", "0014"):
            command.upgrade(cfg, rev)
            up.append(state(rev))
        with eng.begin() as c:
            c.execute(text("insert into idempotency_keys (key, user_id, status, body, created_at) values "
                           "(:k, 'u-test', 201, '{}', :t)"), {"k": "a" * 64, "t": datetime.now(timezone.utc)})
            usable = c.execute(text("select count(*) from idempotency_keys")).scalar() == 1
        down = []
        for rev in ("0013", "0012", "0011", "0010"):
            command.downgrade(cfg, rev)
            down.append(state(rev))
        command.upgrade(cfg, "0014")
        again = state("0014 (nouvelle montée)")
    finally:
        eng.dispose()
    checks = {
        "montée étape par étape jusqu'à 0014": [s[0] for s in up] == ["0010", "0011", "0012", "0013", "0014"],
        "montée : données existantes intactes": all(s[1] for s in up),
        "0014 : table anti-doublon créée et utilisable": up[-1][2] and not up[-2][2] and usable,
        "retour arrière étape par étape jusqu'à 0010": [s[0] for s in down] == ["0013", "0012", "0011", "0010"],
        "retour : table supprimée, données intactes": not down[0][2] and all(s[1] for s in down),
        "nouvelle montée : table recréée, données intactes": again[0] == "0014" and again[1] and again[2],
    }
    out["controles"] = checks
    out["_ok"] = all(checks.values())
    return out


def main() -> None:
    report = {}
    with tempfile.TemporaryDirectory() as tmp:
        report["sqlite"] = check(f"sqlite:///{Path(tmp) / 'mig14.db'}")
    if len(sys.argv) > 1:
        report["postgresql"] = check(sys.argv[1])
    dest = ROOT / "tests" / "reports" / "migration_0014.json"
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    for k, v in report.items():
        print(f"{'✔' if v['_ok'] else '✘'} migrations 0011 → 0014 sur {k}")
        for c, ok in v["controles"].items():
            print(f"   {'✔' if ok else '✘'} {c}")
    sys.exit(0 if all(v["_ok"] for v in report.values()) else 1)


if __name__ == "__main__":
    main()
