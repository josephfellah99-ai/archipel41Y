"""Analyse des marchés, phase 1 : position et provenance des lignes de devis, clauses contractuelles

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-23

Ajoute trois colonnes facultatives, sans toucher aux données existantes :
- quote_lines.location : place de la ligne dans le document (page et position, ou feuille et ligne du tableur) ;
- quote_lines.provenance : provenance de chacune de ses valeurs (extrait, calculé, IA, confirmé, estimé, non disponible) ;
- quotes.clauses : clauses contractuelles repérées, chacune avec sa page, ou « Information non communiquée ».
Les devis déjà importés gardent ces colonnes vides : une nouvelle extraction les remplit.
Réversible : le retour arrière supprime les trois colonnes.
"""
from alembic import op
import sqlalchemy as sa

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(sa.JSON(), 'sqlite')


def upgrade():
    with op.batch_alter_table('quote_lines', schema=None) as batch_op:
        batch_op.add_column(sa.Column('location', JSON, nullable=True))
        batch_op.add_column(sa.Column('provenance', JSON, nullable=True))
    with op.batch_alter_table('quotes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('clauses', JSON, nullable=True))


def downgrade():
    with op.batch_alter_table('quotes', schema=None) as batch_op:
        batch_op.drop_column('clauses')
    with op.batch_alter_table('quote_lines', schema=None) as batch_op:
        batch_op.drop_column('provenance')
        batch_op.drop_column('location')
