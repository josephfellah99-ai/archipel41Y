"""Analyse des marchés, phase 2 : référentiel de lots par projet et lot de chaque ligne

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-23

Ajoute :
- la table lot_nodes : nomenclature Projet → Lot → Sous-lot → Poste → Sous-poste → Prestation, par projet, rattachée
  à la table lots (qui reste la référence) ; catégories, mots-clés, exclusions et seuil de confiance configurables ;
- trois colonnes facultatives de quote_lines : lot_id (rempli seulement pour une ligne classée avec assez de confiance
  ou confirmée), lot_node_id, lot_classification (proposition, confiance, indices, validation).
Aucune donnée existante n'est modifiée. Réversible : le retour arrière supprime la table et les trois colonnes.
"""
from alembic import op
import sqlalchemy as sa
import app.db

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(sa.JSON(), 'sqlite')


def upgrade():
    op.create_table('lot_nodes',
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('parent_id', sa.String(length=36), nullable=True),
    sa.Column('lot_id', sa.String(length=36), nullable=True),
    sa.Column('level', sa.String(length=20), nullable=False),
    sa.Column('code', sa.String(length=40), nullable=True),
    sa.Column('name', sa.String(length=300), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('categories', JSON, nullable=False),
    sa.Column('keywords', JSON, nullable=False),
    sa.Column('exclusions', JSON, nullable=False),
    sa.Column('unit', sa.String(length=20), nullable=True),
    sa.Column('dpgf_item_id', sa.String(length=36), nullable=True),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('settings', JSON, nullable=False),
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
    with op.batch_alter_table('lot_nodes', schema=None) as batch_op:
        for col in ('agency_id', 'deleted', 'dirty', 'project_id', 'parent_id', 'lot_id'):
            batch_op.create_index(batch_op.f(f'ix_lot_nodes_{col}'), [col], unique=False)
    with op.batch_alter_table('quote_lines', schema=None) as batch_op:
        batch_op.add_column(sa.Column('lot_id', sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column('lot_node_id', sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column('lot_classification', JSON, nullable=True))
        batch_op.create_index(batch_op.f('ix_quote_lines_lot_id'), ['lot_id'], unique=False)


def downgrade():
    with op.batch_alter_table('quote_lines', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_quote_lines_lot_id'))
        batch_op.drop_column('lot_classification')
        batch_op.drop_column('lot_node_id')
        batch_op.drop_column('lot_id')
    with op.batch_alter_table('lot_nodes', schema=None) as batch_op:
        for col in ('agency_id', 'deleted', 'dirty', 'project_id', 'parent_id', 'lot_id'):
            batch_op.drop_index(batch_op.f(f'ix_lot_nodes_{col}'))
    op.drop_table('lot_nodes')
