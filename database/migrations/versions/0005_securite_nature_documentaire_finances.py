"""sessions révocables, double authentification, nature documentaire, corbeille, circuit financier, comparaisons validées

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-29

Ajouts uniquement (aucune colonne ni table supprimée, aucune donnée modifiée) : la migration est réversible
(downgrade) et, au démarrage, précédée d'une sauvegarde de la base (voir app.main.run_migrations).
"""
from alembic import op
import sqlalchemy as sa
import app.db


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('user_sessions',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('agency_id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.UTCDateTime(), nullable=False),
    sa.Column('last_seen_at', app.db.UTCDateTime(), nullable=False),
    sa.Column('expires_at', app.db.UTCDateTime(), nullable=False),
    sa.Column('revoked_at', app.db.UTCDateTime(), nullable=True),
    sa.Column('revoked_reason', sa.String(length=60), nullable=True),
    sa.Column('ip', sa.String(length=64), nullable=True),
    sa.Column('user_agent', sa.String(length=300), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('user_sessions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_user_sessions_agency_id'), ['agency_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_user_sessions_user_id'), ['user_id'], unique=False)

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('totp_secret', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('totp_enabled', sa.Boolean(), nullable=False, server_default=sa.false()))

    with op.batch_alter_table('documents', schema=None) as batch_op:
        batch_op.add_column(sa.Column('doc_kind', sa.String(length=30), nullable=True))
        batch_op.add_column(sa.Column('doc_kind_status', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('classification', sa.JSON(), nullable=False, server_default='{}'))
        batch_op.add_column(sa.Column('purged_at', app.db.UTCDateTime(), nullable=True))
        batch_op.add_column(sa.Column('purge_reason', sa.Text(), nullable=True))
        batch_op.create_index(batch_op.f('ix_documents_doc_kind'), ['doc_kind'], unique=False)

    with op.batch_alter_table('quotes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('doc_kind', sa.String(length=30), nullable=False, server_default='devis'))
        batch_op.add_column(sa.Column('classification', sa.JSON(), nullable=False, server_default='{}'))
        batch_op.add_column(sa.Column('supersedes_id', sa.String(length=36), nullable=True))
        batch_op.create_index(batch_op.f('ix_quotes_supersedes_id'), ['supersedes_id'], unique=False)

    with op.batch_alter_table('comparisons', schema=None) as batch_op:
        batch_op.add_column(sa.Column('status', sa.String(length=20), nullable=False, server_default='brouillon'))
        batch_op.add_column(sa.Column('validated_by', sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column('validated_at', app.db.UTCDateTime(), nullable=True))

    with op.batch_alter_table('finance_entries', schema=None) as batch_op:
        batch_op.add_column(sa.Column('parent_id', sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column('document_id', sa.String(length=36), nullable=True))
        batch_op.create_index(batch_op.f('ix_finance_entries_parent_id'), ['parent_id'], unique=False)


def downgrade():
    with op.batch_alter_table('finance_entries', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_finance_entries_parent_id'))
        batch_op.drop_column('document_id')
        batch_op.drop_column('parent_id')
    with op.batch_alter_table('comparisons', schema=None) as batch_op:
        batch_op.drop_column('validated_at')
        batch_op.drop_column('validated_by')
        batch_op.drop_column('status')
    with op.batch_alter_table('quotes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_quotes_supersedes_id'))
        batch_op.drop_column('supersedes_id')
        batch_op.drop_column('classification')
        batch_op.drop_column('doc_kind')
    with op.batch_alter_table('documents', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_documents_doc_kind'))
        batch_op.drop_column('purge_reason')
        batch_op.drop_column('purged_at')
        batch_op.drop_column('classification')
        batch_op.drop_column('doc_kind_status')
        batch_op.drop_column('doc_kind')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('totp_enabled')
        batch_op.drop_column('totp_secret')
    with op.batch_alter_table('user_sessions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_user_sessions_user_id'))
        batch_op.drop_index(batch_op.f('ix_user_sessions_agency_id'))
    op.drop_table('user_sessions')
