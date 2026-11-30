"""Audit 1.6 – index manquants mesurés sur une base de charge

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-30

Ajouts d'index uniquement (aucune donnée modifiée ni déplacée) ; réversible :
- change_log.entity_id : historique d'un document ou d'une tâche (filtre par élément) ;
- audit_logs.entity_id : historique d'activité d'un élément ;
- document_versions.sha256 : détection des doublons au dépôt (empreinte du contenu) ;
- fee_invoices.credited_invoice_id : avoirs d'une facture (reste dû net, reste à créditer).
"""
from alembic import op


revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

INDEXES = [
    ("ix_change_log_entity_id", "change_log", "entity_id"),
    ("ix_audit_logs_entity_id", "audit_logs", "entity_id"),
    ("ix_document_versions_sha256", "document_versions", "sha256"),
    ("ix_fee_invoices_credited_invoice_id", "fee_invoices", "credited_invoice_id"),
]


# Création directe (pas de « batch ») : sous SQLite, le mode batch peut recréer la table et ferait disparaître le
# déclencheur qui protège le journal d'activité (migration 0003).
def upgrade():
    for name, table, col in INDEXES:
        op.create_index(name, table, [col], unique=False)


def downgrade():
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table)
