"""1.10, refonte étape 1 – anti-doublon persistant des créations rejouées

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-08

Table idempotency_keys : réponse déjà donnée à une création portant un identifiant client (X-Client-Id), conservée 24 h.
Une création renvoyée par la file d'attente hors connexion après un redémarrage du serveur ne crée plus de doublon.
Aucune donnée existante n'est modifiée. Réversible : la table est supprimée (le serveur revient à la mémoire seule).
"""
from alembic import op
import sqlalchemy as sa
import app.db

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'idempotency_keys',
        sa.Column('key', sa.String(length=64), primary_key=True),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('status', sa.Integer(), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('created_at', app.db.UTCDateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_idempotency_keys_user_id', 'idempotency_keys', ['user_id'])
    op.create_index('ix_idempotency_keys_created_at', 'idempotency_keys', ['created_at'])


def downgrade():
    op.drop_index('ix_idempotency_keys_created_at', table_name='idempotency_keys')
    op.drop_index('ix_idempotency_keys_user_id', table_name='idempotency_keys')
    op.drop_table('idempotency_keys')
