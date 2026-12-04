"""Contrôle de la migration 0013 (référentiel v7, arbitrage A6 du 04/12/2026) sur des pièces de test.

    .venv/bin/python tests/scenarios/migration_0013.py [URL_POSTGRESQL]

Base SQLite TEMPORAIRE, plus PostgreSQL si une URL de base de test vide est donnée (extensions déjà créées, comme
database/init-extensions.sql). L'URL est imposée à Alembic, jamais lue dans alembic.ini : aucune base réelle n'est visée.
Vérifie : pièces de 15_Communication passées en 14_Communication sans perte, dossiers voisins intacts, journal scellé
intact (une entrée par déplacement, aucune entrée existante modifiée), retour arrière fidèle.
Résultat : tests/reports/migration_0013.json
"""
import json
import sys
import tempfile
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "web" / "backend")]

DOCS = {  # nom → dossier avant migration (état 0012)
    "Dossier de publication.pdf": "1-Administration/15_Communication",
    "Communiqué de presse 241204.pdf": "1-Administration/15_Communication/Presse",
    "Étiquettes classeurs.pdf": "1-Administration/13_Classement",
    "Rapport de visite.pdf": "2-Conception/01_Données d'entrée/Existant-Relevé",
    "Sans dossier.pdf": None,
    "Faux ami.pdf": "1-Administration/15_Communication-bis",   # préfixe proche : ne doit pas bouger
}
EXPECTED = dict(DOCS, **{"Dossier de publication.pdf": "1-Administration/14_Communication",
                         "Communiqué de presse 241204.pdf": "1-Administration/14_Communication/Presse"})


def check(url: str) -> dict:
    from app import crud
    from app.models import Agency, Document, MissionPhase, Project
    from app.services.journal import verify_chain

    cfg = Config(str(ROOT / "database" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "database" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    eng = create_engine(url)
    out = {}

    def state(label):
        with Session(eng, autoflush=False) as db:
            docs = {d.name: d.folder for d in db.query(Document).all()}
            ph = {p.label: p.folder for p in db.query(MissionPhase).all()}
            chain = verify_chain(db, agency_id)
        with eng.connect() as c:
            v = c.execute(text("select version_num from alembic_version")).scalar()
            n_mig = c.execute(text("select count(*) from audit_logs where summary like 'Migration 0013%'")).scalar()
        out[label] = {"version": v, "documents": docs, "phases": ph, "journal": chain, "entrees_migration": n_mig}
        return out[label]

    try:
        command.upgrade(cfg, "0012")
        with Session(eng, autoflush=False) as db:
            ag = Agency(name="[TEST] Agence migration")
            db.add(ag)
            db.flush()
            agency_id = ag.id
            pr = Project(agency_id=agency_id, code="TST-13", name="[TEST] Opération migration")
            db.add(pr)
            db.flush()
            for n, f in DOCS.items():
                d = Document(agency_id=agency_id, project_id=pr.id, name=n, folder=f)
                db.add(d)
                db.flush()
                crud.audit(db, SimpleUser(agency_id), "create", "documents", d.id, f"Ajout de « {n} »", project_id=pr.id)
            db.add(MissionPhase(agency_id=agency_id, project_id=pr.id, code="ADM", label="Phase classement",
                                folder="1-Administration/15_Communication"))
            db.commit()
        avant = state("avant (0012)")
        command.upgrade(cfg, "0013")
        up = state("montée (0013)")
        command.downgrade(cfg, "0012")
        down = state("retour arrière (0012)")
        command.upgrade(cfg, "0013")
        up2 = state("nouvelle montée (0013)")
    finally:
        eng.dispose()

    moved = sum(1 for n in DOCS if DOCS[n] != EXPECTED[n]) + 1  # + la phase
    checks = {
        "montée : dossiers attendus": up["documents"] == EXPECTED,
        "montée : phase renumérotée": up["phases"] == {"Phase classement": "1-Administration/14_Communication"},
        "montée : aucune pièce perdue": len(up["documents"]) == len(avant["documents"]),
        "montée : une entrée de journal par déplacement": up["entrees_migration"] == moved,
        "montée : journal intact": up["journal"]["intact"] and up["journal"]["entries"] == avant["journal"]["entries"] + moved,
        "retour : dossiers d'origine": down["documents"] == DOCS,
        "retour : phase rétablie": down["phases"] == {"Phase classement": "1-Administration/15_Communication"},
        "retour : journal intact": down["journal"]["intact"],
        "nouvelle montée : dossiers attendus": up2["documents"] == EXPECTED,
        "nouvelle montée : journal intact": up2["journal"]["intact"],
    }
    out["controles"] = checks
    out["_ok"] = all(checks.values()) and up["version"] == "0013" and down["version"] == "0012"
    return out


class SimpleUser:
    """Auteur fictif des entrées « avant migration » (aucun compte réel)."""

    def __init__(self, agency_id):
        self.agency_id, self.id, self.full_name = agency_id, "test-user", "[TEST] Utilisateur"


def main() -> None:
    report = {}
    with tempfile.TemporaryDirectory() as tmp:
        report["sqlite"] = check(f"sqlite:///{Path(tmp) / 'mig13.db'}")
    if len(sys.argv) > 1:
        report["postgresql"] = check(sys.argv[1])
    dest = ROOT / "tests" / "reports" / "migration_0013.json"
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    for k, v in report.items():
        print(f"{'✔' if v['_ok'] else '✘'} migration 0013 sur {k}")
        for c, ok in v["controles"].items():
            print(f"   {'✔' if ok else '✘'} {c}")
    sys.exit(0 if all(v["_ok"] for v in report.values()) else 1)


if __name__ == "__main__":
    main()
