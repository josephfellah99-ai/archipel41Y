"""1.7 – mot de passe fixé par un administrateur à changer à la prochaine connexion

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-01

Ajout d'une colonne users.must_change_password (faux par défaut pour tous les comptes existants : aucun utilisateur
n'est bloqué par la mise à jour). Réversible.
"""
from alembic import op
import sqlalchemy as sa


revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('must_change_password', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('must_change_password')
