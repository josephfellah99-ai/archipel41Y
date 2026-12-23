"""Analyse des marchés, phase 5 : annotations métier liées aux observations

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-23

Ajoute :
- à document_annotations : les observations liées (une annotation peut en porter plusieurs), le type métier (erreur,
  omission, prix suspect, question, recommandation, validé, à vérifier), la flèche (point de départ et d'arrivée),
  l'état (proposée par l'analyse, validée, rejetée) et l'origine (règle ou utilisateur) ;
- à analysis_observations : une empreinte, qui empêche l'analyse de proposer deux fois le même constat.
Les annotations existantes restent telles quelles : elles sont « validées », d'origine « utilisateur », sans
observation liée. Le fichier original n'est jamais modifié. Réversible : le retour arrière retire les colonnes.
"""
from alembic import op
import sqlalchemy as sa

revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(sa.JSON(), 'sqlite')


def upgrade():
    with op.batch_alter_table('document_annotations', schema=None) as batch_op:
        batch_op.add_column(sa.Column('observation_ids', JSON, nullable=True))
        batch_op.add_column(sa.Column('annotation_type', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('arrow', JSON, nullable=True))
        batch_op.add_column(sa.Column('status', sa.String(length=20), nullable=False, server_default='validee'))
        batch_op.add_column(sa.Column('origin', sa.String(length=20), nullable=False, server_default='utilisateur'))
        batch_op.create_index(batch_op.f('ix_document_annotations_status'), ['status'], unique=False)
    with op.batch_alter_table('analysis_observations', schema=None) as batch_op:
        batch_op.add_column(sa.Column('fingerprint', sa.String(length=64), nullable=True))
        batch_op.create_index(batch_op.f('ix_analysis_observations_fingerprint'), ['fingerprint'], unique=False)


def downgrade():
    with op.batch_alter_table('analysis_observations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_analysis_observations_fingerprint'))
        batch_op.drop_column('fingerprint')
    with op.batch_alter_table('document_annotations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_document_annotations_status'))
        batch_op.drop_column('origin')
        batch_op.drop_column('status')
        batch_op.drop_column('arrow')
        batch_op.drop_column('annotation_type')
        batch_op.drop_column('observation_ids')
