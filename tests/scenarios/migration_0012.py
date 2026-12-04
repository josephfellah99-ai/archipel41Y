"""Contrôle de la migration 0012 (référentiel v6, réponse de l'agence du 04/12/2026) sur des pièces réelles de test.

    .venv/bin/python tests/scenarios/migration_0012.py [URL_POSTGRESQL]

Base SQLite TEMPORAIRE, plus PostgreSQL si une URL de base de test vide est donnée (extensions déjà créées, comme
database/init-extensions.sql). L'URL est imposée à Alembic, jamais lue dans alembic.ini : aucune base réelle n'est visée.
Vérifie : pièces de 14_Classement et 13_Données-Projet déplacées sans perte, journal scellé intact (une entrée par
déplacement, aucune entrée existante modifiée), retour arrière fidèle, pièce déplacée à la main après migration
respectée par le retour arrière. Résultat : tests/reports/migration_0012.json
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

DOCS = {  # nom → dossier avant migration
    "Etiquettes classeurs.pdf": "1-Administration/14_Classement",
    "Dos de classeur lot 2.pdf": "1-Administration/14_Classement/Lot 2",
    "Rapport de visite.pdf": "1-Administration/13_Données-Projet",
    "Relevé RDC.dwg": "1-Administration/13_Données-Projet/Relevés",
    "Programme.pdf": "2-Conception/01_Données d'entrée/Programme",
    "Sans dossier.pdf": None,
    "Faux ami.pdf": "1-Administration/14_Classement-bis",   # préfixe proche : ne doit pas bouger
}
EXPECTED = {
    "Etiquettes classeurs.pdf": "1-Administration/13_Classement",
    "Dos de classeur lot 2.pdf": "1-Administration/13_Classement/Lot 2",
    "Rapport de visite.pdf": "2-Conception/01_Données d'entrée",
    "Relevé RDC.dwg": "2-Conception/01_Données d'entrée/Relevés",
    "Programme.pdf": "2-Conception/01_Données d'entrée/Programme",
    "Sans dossier.pdf": None,
    "Faux ami.pdf": "1-Administration/14_Classement-bis",
}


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
            n_mig = c.execute(text("select count(*) from audit_logs where summary like 'Migration 0012%'")).scalar()
        out[label] = {"version": v, "documents": docs, "phases": ph, "journal": chain, "entrees_migration": n_mig}
        return out[label]

    try:
        command.upgrade(cfg, "0011")
        with Session(eng, autoflush=False) as db:
            ag = Agency(name="[TEST] Agence migration")
            db.add(ag)
            db.flush()
            agency_id = ag.id
            pr = Project(agency_id=agency_id, code="TST-12", name="[TEST] Opération migration")
            db.add(pr)
            db.flush()
            for n, f in DOCS.items():
                d = Document(agency_id=agency_id, project_id=pr.id, name=n, folder=f)
                db.add(d)
                db.flush()
                crud.audit(db, SimpleUser(agency_id), "create", "documents", d.id, f"Ajout de « {n} »", project_id=pr.id)
            db.add(MissionPhase(agency_id=agency_id, project_id=pr.id, code="ADM", label="Phase classement",
                                folder="1-Administration/14_Classement"))
            db.commit()
        avant = state("avant (0011)")
        command.upgrade(cfg, "head")
        up = state("montée (0012)")
        # après migration, une pièce est déplacée à la main : le retour arrière ne doit pas l'écraser
        with Session(eng, autoflush=False) as db:
            d = db.query(Document).filter_by(name="Rapport de visite.pdf").one()
            d.folder = "2-Conception/01_Données d'entrée/Existant-Relevé"
            db.commit()
        command.downgrade(cfg, "0011")
        down = state("retour arrière (0011)")
        command.upgrade(cfg, "head")
        up2 = state("nouvelle montée (0012)")
    finally:
        eng.dispose()

    moved = sum(1 for n in DOCS if DOCS[n] != EXPECTED[n]) + 1  # + la phase
    exp_down = dict(DOCS, **{"Rapport de visite.pdf": "2-Conception/01_Données d'entrée/Existant-Relevé"})
    exp_up2 = dict(EXPECTED, **{"Rapport de visite.pdf": "2-Conception/01_Données d'entrée/Existant-Relevé"})
    checks = {
        "montée : dossiers attendus": up["documents"] == EXPECTED,
        "montée : phase renumérotée": up["phases"] == {"Phase classement": "1-Administration/13_Classement"},
        "montée : aucune pièce perdue": len(up["documents"]) == len(avant["documents"]),
        "montée : une entrée de journal par déplacement": up["entrees_migration"] == moved,
        "montée : journal intact": up["journal"]["intact"] and up["journal"]["entries"] == avant["journal"]["entries"] + moved,
        "retour : dossiers d'origine (sauf pièce déplacée à la main)": down["documents"] == exp_down,
        "retour : phase rétablie": down["phases"] == {"Phase classement": "1-Administration/14_Classement"},
        "retour : journal intact": down["journal"]["intact"],
        "nouvelle montée : dossiers attendus": up2["documents"] == exp_up2,
        "nouvelle montée : journal intact": up2["journal"]["intact"],
    }
    out["controles"] = checks
    out["_ok"] = all(checks.values()) and up["version"] == "0012" and down["version"] == "0011"
    return out


class SimpleUser:
    """Auteur fictif des entrées « avant migration » (aucun compte réel)."""

    def __init__(self, agency_id):
        self.agency_id, self.id, self.full_name = agency_id, "test-user", "[TEST] Utilisateur"


def main() -> None:
    report = {}
    with tempfile.TemporaryDirectory() as tmp:
        report["sqlite"] = check(f"sqlite:///{Path(tmp) / 'mig12.db'}")
    if len(sys.argv) > 1:
        report["postgresql"] = check(sys.argv[1])
    dest = ROOT / "tests" / "reports" / "migration_0012.json"
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    for k, v in report.items():
        print(f"{'✔' if v['_ok'] else '✘'} migration 0012 sur {k}")
        for c, ok in v["controles"].items():
            print(f"   {'✔' if ok else '✘'} {c}")
    sys.exit(0 if all(v["_ok"] for v in report.values()) else 1)


if __name__ == "__main__":
    main()
