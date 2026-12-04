"""1.9 – référentiel v7 : réponse de l'agence du 04/12/2026 (arbitrage A6)

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-04

Migration de DONNÉES seulement (aucune colonne ni table modifiée), réversible :
- « 1-Administration/15_Communication[/…] » devient « 1-Administration/14_Communication[/…] » : la numérotation de
  1-Administration redevient continue (10 à 14) après la renumérotation de 14_Classement en 13_Classement (migration 0012).
Concerne documents.folder (corbeille comprise) et mission_phases.folder. Aucune pièce n'est supprimée.

Chaque changement est inscrit dans le journal d'activité (audit_logs) avec la valeur avant / après, en entrées scellées
à la suite du chaînage de l'agence : aucune entrée existante n'est modifiée. Le retour arrière ramène 14_Communication en
15_Communication et trace lui aussi ses changements. La version de synchronisation des lignes n'est pas incrémentée : la même
migration s'applique sur chaque base au démarrage.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import uuid

from alembic import op
import sqlalchemy as sa
import app.db

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None

OLD_COMMUNICATION, NEW_COMMUNICATION = "1-Administration/15_Communication", "1-Administration/14_Communication"
TAG_UP = "Migration 0013"
TAG_DOWN = "Migration 0013 (retour arrière)"
SOURCE = "réponse de l'agence du 04/12/2026, arbitrage A6"

meta = sa.MetaData()
documents = sa.Table("documents", meta, sa.Column("id", sa.String(36)), sa.Column("agency_id", sa.String(36)),
                     sa.Column("project_id", sa.String(36)), sa.Column("name", sa.String), sa.Column("folder", sa.String(300)))
phases = sa.Table("mission_phases", meta, sa.Column("id", sa.String(36)), sa.Column("agency_id", sa.String(36)),
                  sa.Column("project_id", sa.String(36)), sa.Column("label", sa.String(200)), sa.Column("folder", sa.String(300)))
audit = sa.Table("audit_logs", meta, sa.Column("id", sa.String(36)), sa.Column("agency_id", sa.String(36)),
                 sa.Column("user_id", sa.String(36)), sa.Column("at", app.db.UTCDateTime(timezone=True)),
                 sa.Column("action", sa.String(40)), sa.Column("entity", sa.String(40)), sa.Column("entity_id", sa.String(36)),
                 sa.Column("summary", sa.Text), sa.Column("ip", sa.String(60)), sa.Column("module", sa.String(40)),
                 sa.Column("project_id", sa.String(36)), sa.Column("changes", app.db.JSONType), sa.Column("result", sa.String(20)),
                 sa.Column("actor_label", sa.String(200)), sa.Column("prev_hash", sa.String(64)), sa.Column("hash", sa.String(64)))
TABLES = {"documents": (documents, "documents", "name"), "mission_phases": (phases, "projets", "label")}


def _move(path, old, new):
    """Nouveau chemin si `path` est `old` ou un de ses sous-dossiers, sinon None."""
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
        _, module, _ = TABLES[entity]
        e = SimpleNamespace(id=str(uuid.uuid4()), agency_id=agency_id, user_id=None, at=at, action="update", entity=entity,
                            entity_id=row_id, project_id=project_id, module=module, result="succes",
                            summary=f"{tag} : « {label or row_id} » passe de « {before} » à « {after} » ({SOURCE})"[:2000],
                            changes={"folder": {"avant": before, "apres": after}})
        e.hash = self.digest(e, prev)
        self.bind.execute(audit.insert().values(id=e.id, agency_id=agency_id, user_id=None, at=at, action=e.action, entity=entity,
                                                entity_id=row_id, summary=e.summary, module=module, project_id=project_id,
                                                changes=e.changes, result=e.result, actor_label="Mise à jour du référentiel (v7)",
                                                prev_hash=prev, hash=e.hash))
        self.state[agency_id] = [e.hash, at + timedelta(microseconds=1)]


def _apply(moves, tag, only=None):
    """Déplace les dossiers selon `moves` [(ancien, nouveau)] ; `only` : {(table, id): (avant, apres)} pour le retour arrière."""
    bind = op.get_bind()
    journal = _Journal(bind)
    for entity, (table, _, label_col) in TABLES.items():
        rows = bind.execute(sa.select(table.c.id, table.c.agency_id, table.c.project_id, table.c[label_col], table.c.folder)
                            .where(table.c.folder.isnot(None)).order_by(table.c.id)).all()
        for r in rows:
            new = None
            if only is not None and (entity, r.id) in only:
                before, after = only[(entity, r.id)]
                if r.folder == after:  # pièce non déplacée depuis la migration : retour dans son ancien dossier
                    new = before
            if new is None:
                new = next((n for o, n in ((o, _move(r.folder, o, n)) for o, n in moves) if n), None)
            if not new or new == r.folder:
                continue
            bind.execute(table.update().where(table.c.id == r.id).values(folder=new))
            journal.add(r.agency_id, entity, r.id, r.project_id, r[3], r.folder, new, tag)


def upgrade():
    _apply([(OLD_COMMUNICATION, NEW_COMMUNICATION)], TAG_UP)


def downgrade():
    _apply([(NEW_COMMUNICATION, OLD_COMMUNICATION)], TAG_DOWN)
