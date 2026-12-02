"""1.8 – trace de la version validée d'un document

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-02

Ajout de document_versions.validated_at et validated_by (vides pour l'existant : aucune validation n'est inventée).
Lorsqu'un document passe au statut « Validé », la version en vigueur est horodatée ; une nouvelle version repasse
« à vérifier » sans effacer cette trace, ce qui permet de retrouver la dernière version validée. Réversible.
"""
from alembic import op
import sqlalchemy as sa
import app.db

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('document_versions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('validated_at', app.db.UTCDateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('validated_by', sa.String(length=36), nullable=True))


def downgrade():
    with op.batch_alter_table('document_versions', schema=None) as batch_op:
        batch_op.drop_column('validated_by')
        batch_op.drop_column('validated_at')
