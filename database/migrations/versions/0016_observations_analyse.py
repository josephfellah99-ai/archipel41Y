"""Analyse des marchés, phase 0 : table des observations d'analyse sourcées

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-23

Ajoute la table analysis_observations (constat sourcé, qualifié et soumis à validation humaine). Aucune table ni
colonne existante n'est modifiée. Réversible : le retour arrière supprime la seule table ajoutée.
"""
from alembic import op
import sqlalchemy as sa
import app.db

revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(sa.JSON(), 'sqlite')


def upgrade():
    op.create_table('analysis_observations',
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('lot_id', sa.String(length=36), nullable=True),
    sa.Column('company_id', sa.String(length=36), nullable=True),
    sa.Column('quote_id', sa.String(length=36), nullable=True),
    sa.Column('reference', sa.String(length=20), nullable=False),
    sa.Column('level', sa.Integer(), nullable=False),
    sa.Column('nature', sa.String(length=30), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('observation', sa.Text(), nullable=False),
    sa.Column('context', sa.Text(), nullable=True),
    sa.Column('technical_analysis', sa.Text(), nullable=True),
    sa.Column('economic_analysis', sa.Text(), nullable=True),
    sa.Column('risk', sa.Text(), nullable=True),
    sa.Column('recommendation', sa.Text(), nullable=True),
    sa.Column('question', sa.Text(), nullable=True),
    sa.Column('confidence', sa.Float(), nullable=False),
    sa.Column('values', JSON, nullable=False),
    sa.Column('hypotheses', JSON, nullable=False),
    sa.Column('missing_info', JSON, nullable=False),
    sa.Column('sources', JSON, nullable=False),
    sa.Column('origin', sa.String(length=20), nullable=False),
    sa.Column('rule_id', sa.String(length=80), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('author_id', sa.String(length=36), nullable=True),
    sa.Column('validated_by', sa.String(length=36), nullable=True),
    sa.Column('validated_at', app.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('decision_note', sa.Text(), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('agency_id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_by', sa.String(length=36), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('deleted', sa.Boolean(), nullable=False),
    sa.Column('dirty', sa.Boolean(), nullable=False),
    sa.Column('base_version', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('analysis_observations', schema=None) as batch_op:
        for col in ('agency_id', 'deleted', 'dirty', 'project_id', 'lot_id', 'company_id', 'quote_id', 'reference', 'status'):
            batch_op.create_index(batch_op.f(f'ix_analysis_observations_{col}'), [col], unique=False)


def downgrade():
    op.drop_table('analysis_observations')
