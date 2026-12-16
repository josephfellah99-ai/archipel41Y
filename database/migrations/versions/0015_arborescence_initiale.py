"""1.13 – référentiel v8 : restauration de l'arborescence initiale du gabarit A41_PROJET (16/12/2026)

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-16

Migration de DONNÉES seulement (aucune colonne ni table modifiée), réversible. Le gabarit A41_PROJET fourni par l'agence
le 27/11/2026 nomme les livrables de conception 05_PCG, 06_DCE, 07_DOE et les comptes rendus MO-MOE ; la première
implémentation (lot 7) avait inséré un dossier 06_PRO absent du gabarit et décalé la numérotation. Retour au gabarit :
- « 2-Conception/03_Livrables/06_PRO[/…] » devient « …/05_PCG[/…] » (le PRO s'appelle PCG à l'agence) ;
- « 2-Conception/03_Livrables/07_DCE[/…] » devient « …/06_DCE[/…] » ;
- « 2-Conception/03_Livrables/08_DOE[/…] » devient « …/07_DOE[/…] » ;
- « 1-Administration/12_Comptes-rendus/MOA-MOE[/…] » devient « …/MO-MOE[/…] ».
Concerne documents.folder (corbeille comprise), mission_phases.folder et le catalogue de phases enregistré par l'agence
(paramètre « mission_catalog »). Aucune pièce n'est supprimée ni renommée : seul son dossier de classement change.

Chaque changement est inscrit dans le journal d'activité (audit_logs) avec la valeur avant / après, en entrées scellées
à la suite du chaînage de l'agence : aucune entrée existante n'est modifiée. Le retour arrière ramène chaque pièce dans son
dossier d'origine : les renumérotations par la règle inverse, les pièces venues de 06_PRO d'après le journal de la montée
(une pièce déplacée depuis par un utilisateur n'est pas touchée). Il trace lui aussi ses changements.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import uuid

from alembic import op
import sqlalchemy as sa
import app.db

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None

L = "2-Conception/03_Livrables"
PRO, PCG = f"{L}/06_PRO", f"{L}/05_PCG"
RENUMBER = [(f"{L}/07_DCE", f"{L}/06_DCE"), (f"{L}/08_DOE", f"{L}/07_DOE"),
            ("1-Administration/12_Comptes-rendus/MOA-MOE", "1-Administration/12_Comptes-rendus/MO-MOE")]
UP = [(PRO, PCG)] + RENUMBER
DOWN = [(n, o) for o, n in RENUMBER]
TAG_UP = "Migration 0015"
TAG_DOWN = "Migration 0015 (retour arrière)"
SOURCE = "restauration du gabarit A41_PROJET de l'agence, 16/12/2026"

meta = sa.MetaData()
documents = sa.Table("documents", meta, sa.Column("id", sa.String(36)), sa.Column("agency_id", sa.String(36)),
                     sa.Column("project_id", sa.String(36)), sa.Column("name", sa.String), sa.Column("folder", sa.String(300)))
phases = sa.Table("mission_phases", meta, sa.Column("id", sa.String(36)), sa.Column("agency_id", sa.String(36)),
                  sa.Column("project_id", sa.String(36)), sa.Column("label", sa.String(200)), sa.Column("folder", sa.String(300)))
settings = sa.Table("settings", meta, sa.Column("id", sa.String(36)), sa.Column("agency_id", sa.String(36)),
                    sa.Column("key", sa.String(80)), sa.Column("value", app.db.JSONType))
audit = sa.Table("audit_logs", meta, sa.Column("id", sa.String(36)), sa.Column("agency_id", sa.String(36)),
                 sa.Column("user_id", sa.String(36)), sa.Column("at", app.db.UTCDateTime(timezone=True)),
                 sa.Column("action", sa.String(40)), sa.Column("entity", sa.String(40)), sa.Column("entity_id", sa.String(36)),
                 sa.Column("summary", sa.Text), sa.Column("ip", sa.String(60)), sa.Column("module", sa.String(40)),
                 sa.Column("project_id", sa.String(36)), sa.Column("changes", app.db.JSONType), sa.Column("result", sa.String(20)),
                 sa.Column("actor_label", sa.String(200)), sa.Column("prev_hash", sa.String(64)), sa.Column("hash", sa.String(64)))
TABLES = {"documents": (documents, "documents", "name"), "mission_phases": (phases, "projets", "label")}
MODULES = {"documents": "documents", "mission_phases": "projets", "settings": "parametres"}


def _move(path, moves):
    """Nouveau chemin si `path` est l'un des anciens dossiers ou un de ses sous-dossiers, sinon None."""
    for old, new in moves:
        if path == old:
            return new
        if path and path.startswith(old + "/"):
            return new + path[len(old):]
    return None


class _Journal:
    """Ajoute des entrées scellées à la suite du chaînage de chaque agence (même empreinte que l'application)."""

    def __init__(self, bind):
        from app.services.journal import _entry_digest
        self.bind, self.digest, self.state = bind, _entry_digest, {}
        self.now = datetime.now(timezone.utc)

    def add(self, agency_id, entity, row_id, project_id, label, before, after, tag):
        if agency_id not in self.state:
            last = self.bind.execute(sa.select(audit.c.hash, audit.c.at).where(audit.c.agency_id == agency_id, audit.c.hash.isnot(None))
                                     .order_by(audit.c.at.desc(), audit.c.id.desc()).limit(1)).first()
            at = self.now if not last or not last.at or last.at < self.now else last.at + timedelta(microseconds=1)
            self.state[agency_id] = [last.hash if last else None, at]
        prev, at = self.state[agency_id]
        module = MODULES[entity]
        e = SimpleNamespace(id=str(uuid.uuid4()), agency_id=agency_id, user_id=None, at=at, action="update", entity=entity,
                            entity_id=row_id, project_id=project_id, module=module, result="succes",
                            summary=f"{tag} : « {label or row_id} » passe de « {before} » à « {after} » ({SOURCE})"[:2000],
                            changes={"folder": {"avant": before, "apres": after}})
        e.hash = self.digest(e, prev)
        self.bind.execute(audit.insert().values(id=e.id, agency_id=agency_id, user_id=None, at=at, action=e.action, entity=entity,
                                                entity_id=row_id, summary=e.summary, module=module, project_id=project_id,
                                                changes=e.changes, result=e.result, actor_label="Mise à jour du référentiel (v8)",
                                                prev_hash=prev, hash=e.hash))
        self.state[agency_id] = [e.hash, at + timedelta(microseconds=1)]


def _from_pro(bind):
    """Pièces et phases venues de 06_PRO à la montée : {(table, id): (avant, après)}, d'après le journal de la migration."""
    rows = bind.execute(sa.select(audit.c.entity, audit.c.entity_id, audit.c.changes)
                        .where(audit.c.summary.like(TAG_UP + " :%"), audit.c.entity.in_(list(TABLES)))).all()
    out = {}
    for r in rows:
        ch = (r.changes or {}).get("folder") or {}
        if _move(ch.get("avant"), [(PRO, PCG)]):
            out[(r.entity, r.entity_id)] = (ch["avant"], ch["apres"])
    return out


def _apply(moves, tag, restore=None):
    """Déplace les dossiers selon `moves` ; `restore` : {(table, id): (avant, après)} rétabli si la pièce n'a pas bougé depuis."""
    bind = op.get_bind()
    journal = _Journal(bind)
    for entity, (table, _, label_col) in TABLES.items():
        rows = bind.execute(sa.select(table.c.id, table.c.agency_id, table.c.project_id, table.c[label_col], table.c.folder)
                            .where(table.c.folder.isnot(None)).order_by(table.c.id)).all()
        for r in rows:
            new = None
            if restore and (entity, r.id) in restore:
                before, after = restore[(entity, r.id)]
                if r.folder == after:
                    new = before
            if new is None:
                new = _move(r.folder, moves)
            if not new or new == r.folder:
                continue
            bind.execute(table.update().where(table.c.id == r.id).values(folder=new))
            journal.add(r.agency_id, entity, r.id, r.project_id, r[3], r.folder, new, tag)
    # catalogue de phases enregistré par l'agence (Réglages des modules > Missions et phases)
    for s in bind.execute(sa.select(settings.c.id, settings.c.agency_id, settings.c.value)
                          .where(settings.c.key == "mission_catalog").order_by(settings.c.id)).all():
        value = dict(s.value or {})
        items = value.get("items")
        if not isinstance(items, list):
            continue
        changed = False
        new_items = []
        for it in items:
            it = dict(it) if isinstance(it, dict) else it
            if isinstance(it, dict):
                new = _move(it.get("folder"), moves)
                if new:
                    journal.add(s.agency_id, "settings", s.id, None, f"phase {it.get('code')}", it["folder"], new, tag)
                    it["folder"], changed = new, True
            new_items.append(it)
        if changed:
            value["items"] = new_items
            bind.execute(settings.update().where(settings.c.id == s.id).values(value=value))


def upgrade():
    _apply(UP, TAG_UP)


def downgrade():
    _apply(DOWN, TAG_DOWN, restore=_from_pro(op.get_bind()))
