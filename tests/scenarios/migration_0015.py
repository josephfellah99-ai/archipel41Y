"""Contrôle de la migration 0015 (référentiel v8 : retour au gabarit A41_PROJET, 16/12/2026) sur des pièces de test.

    .venv/bin/python tests/scenarios/migration_0015.py [URL_POSTGRESQL]

Base SQLite TEMPORAIRE, plus PostgreSQL si une URL de base de test vide est donnée (extensions déjà créées, comme
database/init-extensions.sql). L'URL est imposée à Alembic, jamais lue dans alembic.ini : aucune base réelle n'est visée.
Vérifie : 06_PRO → 05_PCG, 07_DCE → 06_DCE, 08_DOE → 07_DOE, MOA-MOE → MO-MOE sans perte ; dossiers voisins intacts ;
catalogue de phases enregistré mis à jour ; journal scellé intact (une entrée par déplacement) ; retour arrière fidèle
(y compris pour les pièces venues de 06_PRO, distinguées de celles déjà dans 05_PCG).
Résultat : tests/reports/migration_0015.json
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

L = "2-Conception/03_Livrables"
DOCS = {  # nom → dossier avant migration (état 0014)
    "PRO plans indice A.pdf": f"{L}/06_PRO",
    "PRO émission 261110.pdf": f"{L}/06_PRO/261110_PRO_A",
    "PCG plans indice B.pdf": f"{L}/05_PCG",
    "DCE pièces écrites.pdf": f"{L}/07_DCE",
    "DCE émission.pdf": f"{L}/07_DCE/261201_DCE_0",
    "DOE agence.pdf": f"{L}/08_DOE",
    "CR MOA MOE 3.pdf": "1-Administration/12_Comptes-rendus/MOA-MOE",
    "CR MOE.pdf": "1-Administration/12_Comptes-rendus/MOE",
    "Sans dossier.pdf": None,
    "Faux ami.pdf": f"{L}/07_DCE-bis",   # préfixe proche : ne doit pas bouger
}
EXPECTED = dict(DOCS, **{"PRO plans indice A.pdf": f"{L}/05_PCG", "PRO émission 261110.pdf": f"{L}/05_PCG/261110_PRO_A",
                         "DCE pièces écrites.pdf": f"{L}/06_DCE", "DCE émission.pdf": f"{L}/06_DCE/261201_DCE_0",
                         "DOE agence.pdf": f"{L}/07_DOE", "CR MOA MOE 3.pdf": "1-Administration/12_Comptes-rendus/MO-MOE"})
CATALOG = [{"code": "PRO", "label": "PCG", "folder": f"{L}/05_PCG", "default": True},
           {"code": "DCE", "label": "DCE", "folder": f"{L}/07_DCE", "default": True},
           {"code": "DOE", "label": "DOE", "folder": f"{L}/08_DOE", "default": False}]
CATALOG_UP = [dict(CATALOG[0]), dict(CATALOG[1], folder=f"{L}/06_DCE"), dict(CATALOG[2], folder=f"{L}/07_DOE")]


def check(url: str) -> dict:
    from app import crud
    from app.models import Agency, Document, MissionPhase, Project, Setting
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
            cat = (db.query(Setting).filter(Setting.key == "mission_catalog").one().value or {}).get("items")
            chain = verify_chain(db, agency_id)
        with eng.connect() as c:
            v = c.execute(text("select version_num from alembic_version")).scalar()
            n_mig = c.execute(text("select count(*) from audit_logs where summary like 'Migration 0015%'")).scalar()
        out[label] = {"version": v, "documents": docs, "phases": ph, "catalogue": cat, "journal": chain, "entrees_migration": n_mig}
        return out[label]

    try:
        command.upgrade(cfg, "0014")
        with Session(eng, autoflush=False) as db:
            ag = Agency(name="[TEST] Agence migration")
            db.add(ag)
            db.flush()
            agency_id = ag.id
            pr = Project(agency_id=agency_id, code="TST-15", name="[TEST] Opération migration")
            db.add(pr)
            db.flush()
            for n, f in DOCS.items():
                d = Document(agency_id=agency_id, project_id=pr.id, name=n, folder=f)
                db.add(d)
                db.flush()
                crud.audit(db, SimpleUser(agency_id), "create", "documents", d.id, f"Ajout de « {n} »", project_id=pr.id)
            db.add(MissionPhase(agency_id=agency_id, project_id=pr.id, code="DCE", label="Phase DCE", folder=f"{L}/07_DCE"))
            db.add(MissionPhase(agency_id=agency_id, project_id=pr.id, code="PRO", label="Phase PRO", folder=f"{L}/06_PRO"))
            db.add(Setting(agency_id=agency_id, key="mission_catalog", value={"items": CATALOG}))
            db.commit()
        avant = state("avant (0014)")
        command.upgrade(cfg, "0015")
        up = state("montée (0015)")
        command.downgrade(cfg, "0014")
        down = state("retour arrière (0014)")
        command.upgrade(cfg, "0015")
        up2 = state("nouvelle montée (0015)")
    finally:
        eng.dispose()

    moved = sum(1 for n in DOCS if DOCS[n] != EXPECTED[n]) + 2 + 2  # + les 2 phases + 2 lignes du catalogue
    ph_up = {"Phase DCE": f"{L}/06_DCE", "Phase PRO": f"{L}/05_PCG"}
    ph_avant = {"Phase DCE": f"{L}/07_DCE", "Phase PRO": f"{L}/06_PRO"}
    checks = {
        "montée : dossiers attendus": up["documents"] == EXPECTED,
        "montée : phases au gabarit": up["phases"] == ph_up,
        "montée : catalogue enregistré au gabarit": up["catalogue"] == CATALOG_UP,
        "montée : aucune pièce perdue": len(up["documents"]) == len(avant["documents"]),
        "montée : une entrée de journal par déplacement": up["entrees_migration"] == moved,
        "montée : journal intact": up["journal"]["intact"] and up["journal"]["entries"] == avant["journal"]["entries"] + moved,
        "retour : dossiers d'origine (06_PRO distingué de 05_PCG)": down["documents"] == DOCS,
        "retour : phases rétablies": down["phases"] == ph_avant,
        "retour : catalogue rétabli": down["catalogue"] == CATALOG,
        "retour : journal intact": down["journal"]["intact"],
        "nouvelle montée : dossiers attendus": up2["documents"] == EXPECTED,
        "nouvelle montée : journal intact": up2["journal"]["intact"],
    }
    out["controles"] = checks
    out["_ok"] = all(checks.values()) and up["version"] == "0015" and down["version"] == "0014"
    return out


class SimpleUser:
    """Auteur fictif des entrées « avant migration » (aucun compte réel)."""

    def __init__(self, agency_id):
        self.agency_id, self.id, self.full_name = agency_id, "test-user", "[TEST] Utilisateur"


def main() -> None:
    report = {}
    with tempfile.TemporaryDirectory() as tmp:
        report["sqlite"] = check(f"sqlite:///{Path(tmp) / 'mig15.db'}")
    if len(sys.argv) > 1:
        report["postgresql"] = check(sys.argv[1])
    dest = ROOT / "tests" / "reports" / "migration_0015.json"
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    for k, v in report.items():
        print(f"{'✔' if v['_ok'] else '✘'} migration 0015 sur {k}")
        for c, ok in v["controles"].items():
            print(f"   {'✔' if ok else '✘'} {c}")
    sys.exit(0 if all(v["_ok"] for v in report.values()) else 1)


if __name__ == "__main__":
    main()
