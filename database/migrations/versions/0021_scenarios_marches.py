"""Analyse des marchés, phase 7 : scénarios économiques

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-23

Ajoute la table market_scenarios : un scénario enregistre sa base (économique, équilibré, qualitatif), ses opérations
(changer d'entreprise, regrouper des lots, retirer ou ajouter une prestation, modifier une quantité, simuler une hausse
des prix, modifier un délai) et le scénario auquel il se compare. Seules les hypothèses sont enregistrées : aucune
donnée existante n'est modifiée, et le calcul est refait à chaque lecture. Réversible : le retour arrière supprime la
table.
"""
from alembic import op
import sqlalchemy as sa
import app.db

revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(sa.JSON(), 'sqlite')
INDEXES = ('agency_id', 'deleted', 'dirty', 'project_id')


def upgrade():
    op.create_table('market_scenarios',
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('base', sa.String(length=20), nullable=False),
    sa.Column('operations', JSON, nullable=False),
    sa.Column('reference', sa.String(length=40), nullable=True),
    sa.Column('author_id', sa.String(length=36), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('agency_id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_by', sa.String(length=36), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('deleted', sa.Boolean(), nullable=False),
    sa.Column('dirty', sa.Boolean(), nullable=False),
    sa.Column('base_version', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('market_scenarios', schema=None) as batch_op:
        for col in INDEXES:
            batch_op.create_index(batch_op.f(f'ix_market_scenarios_{col}'), [col], unique=False)


def downgrade():
    with op.batch_alter_table('market_scenarios', schema=None) as batch_op:
        for col in INDEXES:
            batch_op.drop_index(batch_op.f(f'ix_market_scenarios_{col}'))
    op.drop_table('market_scenarios')
