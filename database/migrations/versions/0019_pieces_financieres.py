"""Analyse des marchés, phase 4 : pièces financières lues ligne par ligne

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-23

Ajoute :
- la table finance_pieces : lecture d'une facture, situation, acompte, décompte, avoir, avenant ou marché (le document
  original reste dans la GED, inchangé), ses mentions financières sourcées et son état (lue, enregistrée, écartée) ;
- la table finance_piece_lines : chaque ligne de la pièce, sa position dans le document, sa provenance et son lot.
Aucune donnée existante n'est modifiée. Réversible : le retour arrière supprime les deux tables.
"""
from alembic import op
import sqlalchemy as sa
import app.db

revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(sa.JSON(), 'sqlite')


def _sync_columns():
    return [
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('agency_id', sa.String(length=36), nullable=False),
        sa.Column('created_at', app.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column('updated_at', app.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column('updated_by', sa.String(length=36), nullable=True),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('deleted', sa.Boolean(), nullable=False),
        sa.Column('dirty', sa.Boolean(), nullable=False),
        sa.Column('base_version', sa.Integer(), nullable=False),
    ]


PIECE_INDEXES = ('agency_id', 'deleted', 'dirty', 'project_id', 'document_id', 'lot_id', 'company_id')
LINE_INDEXES = ('agency_id', 'deleted', 'dirty', 'piece_id', 'lot_id')


def upgrade():
    op.create_table('finance_pieces',
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('document_id', sa.String(length=36), nullable=True),
    sa.Column('kind', sa.String(length=30), nullable=False),
    sa.Column('lot_id', sa.String(length=36), nullable=True),
    sa.Column('company_id', sa.String(length=36), nullable=True),
    sa.Column('company_name_raw', sa.String(length=200), nullable=True),
    sa.Column('reference', sa.String(length=100), nullable=True),
    sa.Column('piece_date', sa.Date(), nullable=True),
    sa.Column('numero', sa.Integer(), nullable=True),
    sa.Column('declared_ht', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('declared_tva', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('declared_ttc', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('mentions', JSON, nullable=False),
    sa.Column('clauses', JSON, nullable=True),
    sa.Column('lecture', JSON, nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('entries', JSON, nullable=False),
    sa.Column('recorded_by', sa.String(length=36), nullable=True),
    sa.Column('recorded_at', app.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    *_sync_columns(),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('finance_pieces', schema=None) as batch_op:
        for col in PIECE_INDEXES:
            batch_op.create_index(batch_op.f(f'ix_finance_pieces_{col}'), [col], unique=False)
    op.create_table('finance_piece_lines',
    sa.Column('piece_id', sa.String(length=36), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('section', sa.String(length=200), nullable=True),
    sa.Column('code', sa.String(length=40), nullable=True),
    sa.Column('designation', sa.Text(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=14, scale=3), nullable=True),
    sa.Column('unit', sa.String(length=20), nullable=True),
    sa.Column('unit_price', sa.Numeric(precision=14, scale=4), nullable=True),
    sa.Column('total_ht', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('vat_rate', sa.Numeric(precision=5, scale=2), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('page', sa.Integer(), nullable=True),
    sa.Column('raw', sa.Text(), nullable=True),
    sa.Column('location', JSON, nullable=True),
    sa.Column('provenance', JSON, nullable=True),
    sa.Column('lot_id', sa.String(length=36), nullable=True),
    sa.Column('lot_node_id', sa.String(length=36), nullable=True),
    sa.Column('lot_classification', JSON, nullable=True),
    *_sync_columns(),
    sa.ForeignKeyConstraint(['piece_id'], ['finance_pieces.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('finance_piece_lines', schema=None) as batch_op:
        for col in LINE_INDEXES:
            batch_op.create_index(batch_op.f(f'ix_finance_piece_lines_{col}'), [col], unique=False)


def downgrade():
    with op.batch_alter_table('finance_piece_lines', schema=None) as batch_op:
        for col in LINE_INDEXES:
            batch_op.drop_index(batch_op.f(f'ix_finance_piece_lines_{col}'))
    op.drop_table('finance_piece_lines')
    with op.batch_alter_table('finance_pieces', schema=None) as batch_op:
        for col in PIECE_INDEXES:
            batch_op.drop_index(batch_op.f(f'ix_finance_pieces_{col}'))
    op.drop_table('finance_pieces')
