"""Modèles de données Archipel41.

Toutes les entités métier héritent de `SyncMixin` :
- `id` UUID texte (généré côté client ou serveur, stable entre appareils) ;
- `agency_id` : isolation stricte des données par agence ;
- `version` : révision incrémentée à chaque modification (concurrence optimiste) ;
- `deleted` : suppression logique (propagée par la synchronisation) ;
- `dirty` / `base_version` : état de synchronisation (utilisé uniquement en mode bureau).
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.expression import false as sql_false

from .db import Base, Embedding, JSONType, UTCDateTime, new_id, utcnow


class SyncMixin:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agency_id: Mapped[str] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    # Synchronisation (mode bureau)
    dirty: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    base_version: Mapped[int] = mapped_column(Integer, default=0)


# --------------------------------------------------------------------------- Agence & utilisateurs
class Agency(Base):
    __tablename__ = "agencies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    siret: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    version: Mapped[int] = mapped_column(Integer, default=1)


class User(SyncMixin, Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("email", name="uq_users_email"),)
    email: Mapped[str] = mapped_column(String(200))
    full_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="member")  # admin|manager|member|viewer
    password_hash: Mapped[str] = mapped_column(String(300))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    job_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    color: Mapped[str | None] = mapped_column(String(20), nullable=True)
    preferences: Mapped[dict] = mapped_column(JSONType, default=dict)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # Autorisations fines : {"modules": {module: none|read|write|full}, "projects": {project_id: none|read|write},
    #                        "assigned_only": bool}  — appliquées côté serveur (security.effective_level)
    permissions: Mapped[dict] = mapped_column(JSONType, default=dict)
    # Double authentification (TOTP, RFC 6238) : secret chiffré, jamais renvoyé ni journalisé
    totp_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # mot de passe fixé par un administrateur (création ou réinitialisation) : à changer à la prochaine connexion (1.7)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sql_false())
    # Profil professionnel (information métier, SANS effet sur les droits informatiques — ceux-ci restent `role` + `permissions`)
    position: Mapped[str | None] = mapped_column(String(30), nullable=True)  # direction|associe|chef_projet|architecte|assistant|raf|externe|autre
    skills: Mapped[list] = mapped_column(JSONType, default=list)
    weekly_hours: Mapped[float | None] = mapped_column(Float, nullable=True)  # capacité hebdomadaire (heures)


class UserSession(Base):
    """Session de connexion d'un utilisateur : révocable (déconnexion, changement de mot de passe, désactivation,
    révocation par l'administrateur) et expirée après une période d'inactivité. Aucun jeton n'est stocké."""

    __tablename__ = "user_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agency_id: Mapped[str] = mapped_column(String(36), index=True)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(60), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)


# --------------------------------------------------------------------------- Clients & entreprises
class Client(SyncMixin, Base):
    __tablename__ = "clients"
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30), default="particulier")  # particulier|entreprise|collectivite|promoteur
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    siret: Mapped[str | None] = mapped_column(String(20), nullable=True)
    contacts: Mapped[list] = mapped_column(JSONType, default=list)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    history: Mapped[list] = mapped_column(JSONType, default=list)
    status: Mapped[str] = mapped_column(String(20), default="client", server_default="client")  # client|prospect (même annuaire)


class Company(SyncMixin, Base):
    __tablename__ = "companies"
    name: Mapped[str] = mapped_column(String(200))
    siret: Mapped[str | None] = mapped_column(String(20), nullable=True)
    specialties: Mapped[list] = mapped_column(JSONType, default=list)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    contacts: Mapped[list] = mapped_column(JSONType, default=list)
    insurance: Mapped[str | None] = mapped_column(String(300), nullable=True)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    history: Mapped[list] = mapped_column(JSONType, default=list)
    # entreprise|architecte|bet|economiste|controle|sps|opc|geometre|fournisseur|autre
    category: Mapped[str] = mapped_column(String(30), default="entreprise", server_default="entreprise")


# --------------------------------------------------------------------------- Projets
class Project(SyncMixin, Base):
    __tablename__ = "projects"
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    client_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("clients.id"), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    program: Mapped[str | None] = mapped_column(String(200), nullable=True)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="etude")  # etude|consultation|chantier|reception|archive|suspendu|abandonne
    phases: Mapped[list] = mapped_column(JSONType, default=list)
    current_phase: Mapped[str | None] = mapped_column(String(20), nullable=True)
    team: Mapped[list] = mapped_column(JSONType, default=list)  # [{user_id, role}]
    terrain: Mapped[dict] = mapped_column(JSONType, default=dict)
    surface_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    budget_initial: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    fee_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    confidential: Mapped[bool] = mapped_column(Boolean, default=False)
    color: Mapped[str | None] = mapped_column(String(20), nullable=True)


class Lot(SyncMixin, Base):
    __tablename__ = "lots"
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), index=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    company_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("companies.id"), nullable=True)
    budget: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    contract_amount: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="a_consulter")  # a_consulter|consultation|attribue|en_cours|receptionne
    progress: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Incident(SyncMixin, Base):
    __tablename__ = "incidents"
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), index=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    date: Mapped[date] = mapped_column(Date)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    severity: Mapped[str] = mapped_column(String(20), default="moyenne")  # faible|moyenne|haute|critique
    status: Mapped[str] = mapped_column(String(20), default="ouvert")  # ouvert|en_cours|clos
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)


# --------------------------------------------------------------------------- Planning
class Task(SyncMixin, Base):
    __tablename__ = "tasks"
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20), default="chantier")  # chantier|etude|administratif|todo
    start_date: Mapped[date] = mapped_column(Date)
    duration_days: Mapped[int] = mapped_column(Integer, default=1)
    milestone: Mapped[bool] = mapped_column(Boolean, default=False)
    depends_on: Mapped[list] = mapped_column(JSONType, default=list)
    responsible_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    activity: Mapped[str] = mapped_column(String(30), default="autre")
    priority: Mapped[str] = mapped_column(String(10), default="normale")  # basse|normale|haute
    baseline_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    baseline_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    phase_code: Mapped[str | None] = mapped_column(String(20), nullable=True)  # phase de mission (1.5)


class Proposal(SyncMixin, Base):
    """Proposition d'ajustement (météo, IA…) soumise à validation humaine."""

    __tablename__ = "proposals"
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    source: Mapped[str] = mapped_column(String(30), default="meteo")
    kind: Mapped[str] = mapped_column(String(30), default="decaler_tache")
    target_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    payload: Mapped[dict] = mapped_column(JSONType, default=dict)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="en_attente")  # en_attente|acceptee|refusee
    decided_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


# --------------------------------------------------------------------------- Agenda
class Event(SyncMixin, Base):
    __tablename__ = "events"
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30), default="rdv_client")  # rdv_client|reunion_entreprise|visite_chantier|interne|autre
    start: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    end: Mapped[datetime] = mapped_column(UTCDateTime)
    all_day: Mapped[bool] = mapped_column(Boolean, default=False)
    location: Mapped[str | None] = mapped_column(String(300), nullable=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    participants: Mapped[list] = mapped_column(JSONType, default=list)  # [{user_id?, name, email?}]
    reminder_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    minutes: Mapped[str | None] = mapped_column(Text, nullable=True)  # compte rendu
    document_ids: Mapped[list] = mapped_column(JSONType, default=list)
    organizer_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    client_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="archipel")  # archipel|microsoft|google


# --------------------------------------------------------------------------- Documents
class Document(SyncMixin, Base):
    __tablename__ = "documents"
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(40), default="autre")
    tags: Mapped[list] = mapped_column(JSONType, default=list)
    mime: Mapped[str | None] = mapped_column(String(120), nullable=True)
    extension: Mapped[str | None] = mapped_column(String(20), nullable=True)
    size: Mapped[int] = mapped_column(Integer, default=0)
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    confidential: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    text_status: Mapped[str] = mapped_column(String(30), default="en_attente")  # en_attente|ok|ocr|vide|non_supporte|erreur
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    linked: Mapped[dict] = mapped_column(JSONType, default=dict)  # {company_id, client_id, event_id, quote_id}
    status: Mapped[str] = mapped_column(String(20), default="travail")  # travail|valide|archive
    related_ids: Mapped[list] = mapped_column(JSONType, default=list)  # liens entre documents
    folder: Mapped[str | None] = mapped_column(String(300), nullable=True)  # dossier de l'arborescence du projet
    # Nature documentaire (devis, facture, avoir, situation, marché, avenant…) : proposée par l'analyse, confirmée par un humain
    doc_kind: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    doc_kind_status: Mapped[str | None] = mapped_column(String(20), nullable=True)  # propose|a_valider|valide
    classification: Mapped[dict] = mapped_column(JSONType, default=dict)
    # Suppression définitive (procédure autorisée) : le contenu est effacé, la fiche et son historique restent
    purged_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    purge_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Indice de révision (plans, pièces écrites : A, B, C…) et document qui le remplace (le rend obsolète)
    revision: Mapped[str | None] = mapped_column(String(20), nullable=True)
    replaced_by_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class DocumentVersion(SyncMixin, Base):
    __tablename__ = "document_versions"
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(300))
    storage_key: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_synced: Mapped[bool] = mapped_column(Boolean, default=True)
    revision: Mapped[str | None] = mapped_column(String(20), nullable=True)  # indice de cette version
    change_summary: Mapped[str | None] = mapped_column(Text, nullable=True)  # changements détectés vs version précédente
    # 1.8 : validation de CETTE version (une nouvelle version repasse « à vérifier » : on retrouve ainsi la dernière validée)
    validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    validated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)


class DocumentAnnotation(SyncMixin, Base):
    """Annotation posée sur une page d'une version de document (zone, repère, note).
    Coordonnées relatives à la page (0 à 1) : indépendantes du zoom. Le fichier original n'est jamais modifié."""

    __tablename__ = "document_annotations"
    document_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    version_number: Mapped[int] = mapped_column(Integer, default=1)
    page: Mapped[int] = mapped_column(Integer, default=1)
    kind: Mapped[str] = mapped_column(String(20), default="zone")  # zone|repere|note
    geometry: Mapped[dict] = mapped_column(JSONType, default=dict)  # {x, y, w, h}
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    color: Mapped[str] = mapped_column(String(20), default="#D52B1E")
    author_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    # phase 5 : une annotation d'analyse porte une ou plusieurs observations ; une annotation proposée par l'analyse
    # reste « proposee » (affichée en pointillés) tant qu'une personne ne l'a pas acceptée
    observation_ids: Mapped[list | None] = mapped_column(JSONType, nullable=True)
    annotation_type: Mapped[str | None] = mapped_column(String(20), nullable=True)  # erreur|omission|prix_suspect|question|recommandation|valide|a_verifier
    arrow: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # {x1, y1, x2, y2}, relatifs à la page
    status: Mapped[str] = mapped_column(String(20), default="validee", server_default="validee", index=True)  # proposee|validee|rejetee
    origin: Mapped[str] = mapped_column(String(20), default="utilisateur", server_default="utilisateur")  # regle|utilisateur


class AnalysisObservation(SyncMixin, Base):
    """Observation d'analyse des marchés : constat sourcé (document, version, page, position, ligne), qualifié
    (niveau 1 à 3, nature, confiance) et soumis à validation humaine. Règles : ai/analysis/observations.py.
    Une observation sans source est refusée ; le document source n'est jamais modifié."""

    __tablename__ = "analysis_observations"
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    quote_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    reference: Mapped[str] = mapped_column(String(20), index=True)  # A41-OBS-XXXXXXXX
    level: Mapped[int] = mapped_column(Integer, default=1)  # 1 documentaire/économique, 2 technique, 3 stratégique
    nature: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(300))
    observation: Mapped[str] = mapped_column(Text)
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    technical_analysis: Mapped[str | None] = mapped_column(Text, nullable=True)
    economic_analysis: Mapped[str | None] = mapped_column(Text, nullable=True)
    risk: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendation: Mapped[str | None] = mapped_column(Text, nullable=True)
    question: Mapped[str | None] = mapped_column(Text, nullable=True)  # question à poser à l'entreprise
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    values: Mapped[list] = mapped_column(JSONType, default=list)  # [{label, value, unit, provenance, formula}]
    hypotheses: Mapped[list] = mapped_column(JSONType, default=list)
    missing_info: Mapped[list] = mapped_column(JSONType, default=list)
    sources: Mapped[list] = mapped_column(JSONType, default=list)  # [{type, document_id, version, page, bbox, excerpt…}]
    origin: Mapped[str] = mapped_column(String(20), default="utilisateur")  # regle|ia|utilisateur
    rule_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="proposee", index=True)
    author_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    validated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)  # constat proposé par l'analyse


class MarketScenario(SyncMixin, Base):
    """Scénario économique de l'analyse des marchés (phase 7) : une base (économique, équilibré, qualitatif) et une liste
    d'opérations (changer d'entreprise, regrouper, retirer, ajouter, modifier une quantité, hausse des prix, délai).
    Seules les hypothèses sont enregistrées : les offres, comparatifs et décisions d'origine ne sont jamais modifiés, et le
    calcul est refait à chaque lecture (ai/analysis/scenarios.py)."""

    __tablename__ = "market_scenarios"
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    base: Mapped[str] = mapped_column(String(20), default="equilibre")  # economique|equilibre|qualitatif
    operations: Mapped[list] = mapped_column(JSONType, default=list)
    reference: Mapped[str | None] = mapped_column(String(40), nullable=True)  # scénario de comparaison (id ou base livrée)
    author_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class DocumentChunk(Base):
    """Index RAG (non synchronisé : chaque base le reconstruit localement)."""

    __tablename__ = "document_chunks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agency_id: Mapped[str] = mapped_column(String(36), index=True)
    document_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    version: Mapped[int] = mapped_column(Integer)
    chunk_index: Mapped[int] = mapped_column(Integer)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text: Mapped[str] = mapped_column(Text)
    embedding_model: Mapped[str] = mapped_column(String(80))
    embedding = mapped_column(Embedding, nullable=True)
    confidential: Mapped[bool] = mapped_column(Boolean, default=False)


# --------------------------------------------------------------------------- Devis / DPGF
class Quote(SyncMixin, Base):
    __tablename__ = "quotes"
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), index=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    company_name_raw: Mapped[str | None] = mapped_column(String(200), nullable=True)
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    quote_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    validity_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="a_verifier")  # a_verifier|valide|retenu|rejete
    delay_text: Mapped[str | None] = mapped_column(String(300), nullable=True)
    delay_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payment_terms: Mapped[str | None] = mapped_column(Text, nullable=True)
    conditions: Mapped[list] = mapped_column(JSONType, default=list)
    exclusions: Mapped[list] = mapped_column(JSONType, default=list)
    reserves: Mapped[list] = mapped_column(JSONType, default=list)
    variants: Mapped[list] = mapped_column(JSONType, default=list)
    declared_ht: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    declared_tva: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    declared_ttc: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    computed: Mapped[dict] = mapped_column(JSONType, default=dict)
    anomalies: Mapped[list] = mapped_column(JSONType, default=list)
    extraction: Mapped[dict] = mapped_column(JSONType, default=dict)
    validated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Nature de la pièce (devis | devis_rectificatif | devis_signe | a_classer) et chaîne des versions
    doc_kind: Mapped[str] = mapped_column(String(30), default="devis")
    classification: Mapped[dict] = mapped_column(JSONType, default=dict)
    supersedes_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    # Clauses contractuelles repérées (ai/analysis/clauses.py), chacune avec sa page ; « Information non communiquée » sinon
    clauses: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


class QuoteLine(SyncMixin, Base):
    __tablename__ = "quote_lines"
    quote_id: Mapped[str] = mapped_column(String(36), ForeignKey("quotes.id"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    section: Mapped[str | None] = mapped_column(String(200), nullable=True)
    code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    designation: Mapped[str] = mapped_column(Text)
    quantity: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    unit_price: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    total_ht: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    vat_rate: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="inclus")  # inclus|exclu|optionnel|variante|a_verifier
    dpgf_item_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    # Place dans le document : {"page", "bbox"} (fractions 0–1) ou {"feuille", "ligne"} ; provenance de chaque valeur
    location: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    provenance: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    # Lot de la ligne (ai/analysis/lots.py) : rempli seulement si la ligne est classée avec assez de confiance ou
    # confirmée par une personne ; sinon la proposition attend dans lot_classification (file « À valider »)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    lot_node_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lot_classification: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


class LotNode(SyncMixin, Base):
    """Référentiel des lots d'un projet : nomenclature Projet → Lot → Sous-lot → Poste → Sous-poste → Prestation.
    Le niveau « lot » est rattaché à la table lots, qui reste la référence des lots du projet. Les catégories, mots-clés,
    exclusions et le seuil de confiance (niveau « projet ») sont saisis par l'agence et guident le classement des lignes."""

    __tablename__ = "lot_nodes"
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), index=True)
    parent_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    level: Mapped[str] = mapped_column(String(20))  # projet|lot|sous_lot|poste|sous_poste|prestation
    code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    name: Mapped[str] = mapped_column(String(300))
    position: Mapped[int] = mapped_column(Integer, default=0)
    categories: Mapped[list] = mapped_column(JSONType, default=list)  # catégories du lexique (lot)
    keywords: Mapped[list] = mapped_column(JSONType, default=list)
    exclusions: Mapped[list] = mapped_column(JSONType, default=list)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    dpgf_item_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="saisie")  # lots|dpgf|saisie
    settings: Mapped[dict] = mapped_column(JSONType, default=dict)  # niveau projet : {"seuil_confiance": 0.8}


class DpgfItem(SyncMixin, Base):
    __tablename__ = "dpgf_items"
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), index=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    section: Mapped[str | None] = mapped_column(String(200), nullable=True)
    designation: Mapped[str] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quantity: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    estimated_unit_price: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    cctp_ref: Mapped[str | None] = mapped_column(String(60), nullable=True)
    source_document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class CctpRequirement(SyncMixin, Base):
    __tablename__ = "cctp_requirements"
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    article: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    keywords: Mapped[list] = mapped_column(JSONType, default=list)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Comparison(SyncMixin, Base):
    __tablename__ = "comparisons"
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    quote_ids: Mapped[list] = mapped_column(JSONType, default=list)
    result: Mapped[dict] = mapped_column(JSONType, default=dict)
    conclusion: Mapped[str | None] = mapped_column(Text, nullable=True)
    conclusion_source: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # brouillon | valide : la validation fige l'analyse ; les versions des devis utilisés sont conservées dans result.sources
    status: Mapped[str] = mapped_column(String(20), default="brouillon")
    validated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


# --------------------------------------------------------------------------- Finances
class BudgetLine(SyncMixin, Base):
    __tablename__ = "budget_lines"
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    label: Mapped[str] = mapped_column(String(200))
    initial_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    current_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class FinanceEntry(SyncMixin, Base):
    __tablename__ = "finance_entries"
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    quote_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # marche|bon_commande|avenant|travaux_supp|situation|facture|acompte|avoir|decompte|retenue|paiement|depense|honoraires
    kind: Mapped[str] = mapped_column(String(30))
    label: Mapped[str] = mapped_column(String(200))
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    entry_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    amount_ht: Mapped[float] = mapped_column(Numeric(14, 2))
    vat_rate: Mapped[float] = mapped_column(Numeric(5, 2), default=20)
    amount_ttc: Mapped[float] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(20), default="prevu")  # prevu|emis|valide|paye|annule
    situation_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    progress_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Rattachement : marché ou bon de commande dont relève la pièce (avenant, situation, facture, avoir, paiement…)
    parent_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class FinancePiece(SyncMixin, Base):
    """Pièce financière lue ligne par ligne (phase 4 de l'analyse des marchés) : facture, situation, acompte, décompte,
    avoir, avenant, marché. Le document original reste dans la GED, inchangé ; la lecture est conservée ici. Une pièce
    n'entre dans le suivi financier (finance_entries) que lorsqu'une personne enregistre sa ventilation : une écriture
    par lot (et par taux de TVA), jamais une facture multi-lots affectée en entier à un seul lot."""

    __tablename__ = "finance_pieces"
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), index=True)
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(30))  # facture|situation|acompte|decompte|avoir|avenant|travaux_supp|marche|bon_commande
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)  # lot indiqué à l'import (contexte)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    company_name_raw: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    piece_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    numero: Mapped[int | None] = mapped_column(Integer, nullable=True)  # numéro de situation ou d'avenant
    declared_ht: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    declared_tva: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    declared_ttc: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    # Mentions financières lues, chacune avec sa page : montant cumulé, cumul antérieur, retenue, acomptes déduits…
    mentions: Mapped[dict] = mapped_column(JSONType, default=dict)
    clauses: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    lecture: Mapped[dict] = mapped_column(JSONType, default=dict)  # pages, avertissements, empreinte du fichier, version lue
    status: Mapped[str] = mapped_column(String(20), default="lue")  # lue|enregistree|ecartee
    entries: Mapped[list] = mapped_column(JSONType, default=list)  # écritures finance_entries créées à l'enregistrement
    recorded_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    recorded_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class FinancePieceLine(SyncMixin, Base):
    __tablename__ = "finance_piece_lines"
    piece_id: Mapped[str] = mapped_column(String(36), ForeignKey("finance_pieces.id"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    section: Mapped[str | None] = mapped_column(String(200), nullable=True)
    code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    designation: Mapped[str] = mapped_column(Text)
    quantity: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    unit_price: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    total_ht: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    vat_rate: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="inclus")
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    location: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    provenance: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    # Lot de la ligne (mêmes règles que quote_lines : rempli seulement si classée avec assez de confiance ou confirmée)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    lot_node_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lot_classification: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


# --------------------------------------------------------------------------- Urbanisme
class ParcelAnalysis(SyncMixin, Base):
    __tablename__ = "parcel_analyses"
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    query_type: Mapped[str] = mapped_column(String(20))  # adresse|cadastre|coordonnees
    query: Mapped[str] = mapped_column(String(300))
    label: Mapped[str | None] = mapped_column(String(300), nullable=True)
    insee: Mapped[str | None] = mapped_column(String(10), nullable=True)
    section: Mapped[str | None] = mapped_column(String(10), nullable=True)
    numero: Mapped[str | None] = mapped_column(String(10), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    geometry: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    area_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    results: Mapped[dict] = mapped_column(JSONType, default=dict)
    rules: Mapped[dict] = mapped_column(JSONType, default=dict)
    sources: Mapped[list] = mapped_column(JSONType, default=list)
    unavailable: Mapped[list] = mapped_column(JSONType, default=list)
    mode: Mapped[str] = mapped_column(String(20), default="reel")  # reel|demo


# --------------------------------------------------------------------------- Rapports, IA
class Report(SyncMixin, Base):
    __tablename__ = "reports"
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(300))
    fmt: Mapped[str] = mapped_column(String(10))
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    params: Mapped[dict] = mapped_column(JSONType, default=dict)


class Conversation(SyncMixin, Base):
    __tablename__ = "conversations"
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    messages: Mapped[list] = mapped_column(JSONType, default=list)


# --------------------------------------------------------------------------- Système
class Comment(SyncMixin, Base):
    """Commentaire ou échange rattaché à un projet, un document, une tâche…"""
    __tablename__ = "comments"
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    entity: Mapped[str] = mapped_column(String(40))          # projects|documents|tasks|events|quotes
    entity_id: Mapped[str] = mapped_column(String(36), index=True)
    author_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    author_name: Mapped[str] = mapped_column(String(200))
    guest: Mapped[bool] = mapped_column(Boolean, default=False)
    visibility: Mapped[str] = mapped_column(String(10), default="interne")  # interne | externe (visible des intervenants)
    body: Mapped[str] = mapped_column(Text)
    mentions: Mapped[list] = mapped_column(JSONType, default=list)  # user_ids
    edited: Mapped[bool] = mapped_column(Boolean, default=False)


class Notification(SyncMixin, Base):
    __tablename__ = "notifications"
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    kind: Mapped[str] = mapped_column(String(40))            # document_ajoute|document_modifie|tache_terminee|commentaire|…
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    link: Mapped[str | None] = mapped_column(String(300), nullable=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    level: Mapped[str] = mapped_column(String(12), default="info")  # info | action | urgent | systeme


class GeoLayer(SyncMixin, Base):
    """Couche cartographique d'un projet : fichier importé (GeoJSON, KML, Shapefile, GPKG, DXF…),
    service WMS/WMTS/WFS, image géoréférencée ou annotations."""
    __tablename__ = "geo_layers"
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))            # vector|wms|wmts|wfs|image|annotations
    source_format: Mapped[str | None] = mapped_column(String(20), nullable=True)
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    data: Mapped[dict | None] = mapped_column(JSONType, nullable=True)        # FeatureCollection (WGS84)
    service: Mapped[dict | None] = mapped_column(JSONType, nullable=True)     # {url, layers, format, attribution}
    image: Mapped[dict | None] = mapped_column(JSONType, nullable=True)       # {document_id, bounds}
    style: Mapped[dict] = mapped_column(JSONType, default=dict)
    visible: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    bounds: Mapped[list | None] = mapped_column(JSONType, nullable=True)      # [minLon, minLat, maxLon, maxLat]
    crs_source: Mapped[str | None] = mapped_column(String(40), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Invitation(Base):
    """Invitation d'une personne extérieure : code à usage limité, jamais stocké en clair."""
    __tablename__ = "invitations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agency_id: Mapped[str] = mapped_column(String(36), index=True)
    kind: Mapped[str] = mapped_column(String(20))            # demo|projet
    label: Mapped[str] = mapped_column(String(200))
    guest_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    guest_email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    code_hash: Mapped[str] = mapped_column(String(128), unique=True)
    code_hint: Mapped[str] = mapped_column(String(10))
    created_by: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    max_uses: Mapped[int] = mapped_column(Integer, default=1)
    uses: Mapped[int] = mapped_column(Integer, default=0)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    project_ids: Mapped[list] = mapped_column(JSONType, default=list)
    modules: Mapped[list] = mapped_column(JSONType, default=list)             # fiche|documents|planning|terrain
    doc_categories: Mapped[list] = mapped_column(JSONType, default=list)      # vide = documents validés uniquement
    can_download: Mapped[bool] = mapped_column(Boolean, default=False)
    can_comment: Mapped[bool] = mapped_column(Boolean, default=False)
    session_hours: Mapped[int] = mapped_column(Integer, default=8)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class GuestSession(Base):
    __tablename__ = "guest_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agency_id: Mapped[str] = mapped_column(String(36), index=True)
    invitation_id: Mapped[str] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(60), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)


class ConnectionLog(Base):
    """Historique des connexions : réussies, échouées, invités, déconnexions."""
    __tablename__ = "connection_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agency_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    identity: Mapped[str | None] = mapped_column(String(200), nullable=True)  # e-mail saisi ou invitation
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(30))            # admin|collaborateur|invite|deconnexion|renouvellement
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(60), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)
    device: Mapped[str | None] = mapped_column(String(80), nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    security_event: Mapped[str | None] = mapped_column(String(80), nullable=True)


class ErrorLog(Base):
    """Journal technique : erreurs API, synchronisation, imports, calculs, exceptions Python et JavaScript."""
    __tablename__ = "error_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ref: Mapped[str] = mapped_column(String(20), index=True)  # identifiant court communiqué à l'utilisateur
    agency_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    severity: Mapped[str] = mapped_column(String(20))        # info|avertissement|erreur|critique
    source: Mapped[str] = mapped_column(String(20))          # api|sync|import|validation|calcul|chargement|base|python|javascript|document
    module: Mapped[str | None] = mapped_column(String(40), nullable=True)
    message: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    context: Mapped[dict] = mapped_column(JSONType, default=dict)
    path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)


class CalendarAccount(Base):
    """Compte d'agenda externe (Microsoft 365 / Google) connecté par OAuth 2.0 — aucun mot de passe stocké."""
    __tablename__ = "calendar_accounts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agency_id: Mapped[str] = mapped_column(String(36), index=True)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    provider: Mapped[str] = mapped_column(String(20))        # microsoft|google
    account_email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    tokens_enc: Mapped[str | None] = mapped_column(Text, nullable=True)       # jetons chiffrés (services.crypto)
    calendars: Mapped[list] = mapped_column(JSONType, default=list)          # [{id, name, selected, primary}]
    status: Mapped[str] = mapped_column(String(20), default="actif")          # actif|suspendu|erreur|deconnecte
    delta: Mapped[dict] = mapped_column(JSONType, default=dict)              # jetons de synchronisation incrémentale
    last_sync_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CalendarLink(Base):
    """Correspondance rendez-vous Archipel41 ↔ événement externe."""
    __tablename__ = "calendar_links"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(String(36), index=True)
    event_id: Mapped[str] = mapped_column(String(36), index=True)
    calendar_id: Mapped[str] = mapped_column(String(300))
    external_id: Mapped[str] = mapped_column(String(300), index=True)
    external_etag: Mapped[str | None] = mapped_column(String(300), nullable=True)
    external_updated: Mapped[str | None] = mapped_column(String(60), nullable=True)
    local_version: Mapped[int] = mapped_column(Integer, default=0)
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CalendarSyncLog(Base):
    __tablename__ = "calendar_sync_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(String(36), index=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    direction: Mapped[str] = mapped_column(String(10))       # push|pull|both
    created: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    deleted: Mapped[int] = mapped_column(Integer, default=0)
    conflicts: Mapped[int] = mapped_column(Integer, default=0)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[list] = mapped_column(JSONType, default=list)


class Setting(Base):
    __tablename__ = "settings"
    __table_args__ = (UniqueConstraint("agency_id", "key", name="uq_settings_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agency_id: Mapped[str] = mapped_column(String(36), index=True)
    key: Mapped[str] = mapped_column(String(80))
    value: Mapped[dict] = mapped_column(JSONType, default=dict)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agency_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    action: Mapped[str] = mapped_column(String(40))
    entity: Mapped[str | None] = mapped_column(String(40), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(60), nullable=True)
    module: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    changes: Mapped[dict | None] = mapped_column(JSONType, nullable=True)   # {champ: {avant, apres}}
    result: Mapped[str] = mapped_column(String(20), default="succes")       # succes|refus|echec
    actor_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    prev_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hash: Mapped[str | None] = mapped_column(String(64), nullable=True)     # chaînage : toute altération est détectable



class ChangeLog(Base):
    """Journal des modifications (historique + curseur de synchronisation)."""

    __tablename__ = "change_log"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agency_id: Mapped[str] = mapped_column(String(36), index=True)
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str] = mapped_column(String(36), index=True)
    version: Mapped[int] = mapped_column(Integer)
    op: Mapped[str] = mapped_column(String(10))  # create|update|delete
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    device_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    changes: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


Index("ix_change_log_entity", ChangeLog.entity, ChangeLog.entity_id)


class SyncConflict(Base):
    __tablename__ = "sync_conflicts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agency_id: Mapped[str] = mapped_column(String(36), index=True)
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str] = mapped_column(String(36))
    local_data: Mapped[dict] = mapped_column(JSONType)
    remote_data: Mapped[dict] = mapped_column(JSONType)
    local_version: Mapped[int] = mapped_column(Integer)
    remote_version: Mapped[int] = mapped_column(Integer)
    detected_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    status: Mapped[str] = mapped_column(String(20), default="ouvert")  # ouvert|resolu
    resolution: Mapped[str | None] = mapped_column(String(20), nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


# Entités synchronisées, dans l'ordre de dépendance (clés étrangères).

# --------------------------------------------------------------------------- Coordination : actions, transmissions, réserves, réunions
class Action(SyncMixin, Base):
    """Tâche du gestionnaire d'actions (distincte des tâches du planning de chantier) : un responsable, un objectif,
    une échéance, un résultat attendu ; reliée à son origine (document, transmission, réserve, point de réunion…)."""

    __tablename__ = "actions"
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    expected_result: Mapped[str | None] = mapped_column(Text, nullable=True)
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True)  # entreprise destinataire / concernée
    recipient: Mapped[str | None] = mapped_column(String(200), nullable=True)  # destinataire de l'information (texte)
    creator_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    responsible_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    assignees: Mapped[list] = mapped_column(JSONType, default=list)  # collaborateurs associés
    validator_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    priority: Mapped[str] = mapped_column(String(10), default="normale")  # basse|normale|haute|urgente
    status: Mapped[str] = mapped_column(String(30), default="a_faire", index=True)
    blocked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    depends_on: Mapped[list] = mapped_column(JSONType, default=list)
    source_kind: Mapped[str | None] = mapped_column(String(30), nullable=True)  # document|transmission|reserve|reunion|commentaire|validation
    source_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source_label: Mapped[str | None] = mapped_column(String(300), nullable=True)
    document_ids: Mapped[list] = mapped_column(JSONType, default=list)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    closed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    phase_code: Mapped[str | None] = mapped_column(String(20), nullable=True)  # phase de mission (1.5)


class Transmittal(SyncMixin, Base):
    """Bordereau de transmission : un envoi groupé de documents (versions figées), interne ou externe."""

    __tablename__ = "transmittals"
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    number: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(10), default="interne")  # interne | externe
    sender_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    subject: Mapped[str] = mapped_column(String(300))
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="brouillon")  # brouillon|emis|en_cours|repondu|clos|annule
    issued_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class TransmittalItem(SyncMixin, Base):
    __tablename__ = "transmittal_items"
    transmittal_id: Mapped[str] = mapped_column(String(36), index=True)
    document_id: Mapped[str] = mapped_column(String(36), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    revision: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(300), nullable=True)
    doc_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    purpose: Mapped[str] = mapped_column(String(20), default="information")  # information|verification|correction|validation|execution
    observation: Mapped[str | None] = mapped_column(Text, nullable=True)


class TransmittalRecipient(SyncMixin, Base):
    """Destinataire d'un bordereau : collaborateur (user_id) ou intervenant externe (lien de partage)."""

    __tablename__ = "transmittal_recipients"
    transmittal_id: Mapped[str] = mapped_column(String(36), index=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    organisation: Mapped[str | None] = mapped_column(String(200), nullable=True)
    role: Mapped[str] = mapped_column(String(20), default="destinataire")  # destinataire | copie
    state: Mapped[str] = mapped_column(String(30), default="envoye")  # envoye|recu|en_traitement|precision|refuse|corrige|termine
    ack_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    response: Mapped[str | None] = mapped_column(Text, nullable=True)
    responded_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    share_link_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class ShareLink(SyncMixin, Base):
    """Accès externe limité : un jeton (stocké haché), une portée précise, une expiration, une révocation."""

    __tablename__ = "share_links"
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(20))  # transmission | reserves
    target_id: Mapped[str] = mapped_column(String(36))  # destinataire de bordereau, ou entreprise (réserves)
    label: Mapped[str] = mapped_column(String(300))
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    permissions: Mapped[dict] = mapped_column(JSONType, default=dict)  # {download, respond, declare}
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    revoked_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    last_access_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    access_count: Mapped[int] = mapped_column(Integer, default=0)


class Observation(SyncMixin, Base):
    """Observation de chantier, anomalie, non-conformité, réserve… : qualification maîtrisée par l'utilisateur,
    localisation (texte et repère sur plan), entreprise responsable, preuves, cycle de vie et clôture vérifiée."""

    __tablename__ = "observations"
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    number: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(30), default="observation")
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    building: Mapped[str | None] = mapped_column(String(120), nullable=True)
    zone: Mapped[str | None] = mapped_column(String(120), nullable=True)
    level: Mapped[str | None] = mapped_column(String(60), nullable=True)
    room: Mapped[str | None] = mapped_column(String(120), nullable=True)
    location_text: Mapped[str | None] = mapped_column(String(300), nullable=True)
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    observed_at: Mapped[date] = mapped_column(Date)
    author_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    responsible_id: Mapped[str | None] = mapped_column(String(36), nullable=True)  # suivi côté agence
    priority: Mapped[str] = mapped_column(String(10), default="normale")
    status: Mapped[str] = mapped_column(String(30), default="constatee", index=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    anchor: Mapped[dict] = mapped_column(JSONType, default=dict)  # {document_id, version_number, page, x, y}
    reception: Mapped[dict] = mapped_column(JSONType, default=dict)  # {pv_reference, reception_date}
    verified_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    verification_result: Mapped[str | None] = mapped_column(String(20), nullable=True)  # acceptee | refusee
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    source_kind: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class ObservationEvent(SyncMixin, Base):
    """Historique d'une observation / réserve (jamais réécrit) : qualification, attribution, déclaration, vérification…"""

    __tablename__ = "observation_events"
    observation_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_label: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30))
    from_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    document_ids: Mapped[list] = mapped_column(JSONType, default=list)
    external: Mapped[bool] = mapped_column(Boolean, default=False)


class ObservationPhoto(SyncMixin, Base):
    __tablename__ = "observation_photos"
    observation_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    document_id: Mapped[str] = mapped_column(String(36))
    caption: Mapped[str | None] = mapped_column(String(300), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    taken_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # date de prise de vue (EXIF) si disponible
    phase: Mapped[str] = mapped_column(String(20), default="constat")  # constat | correction | verification
    uploaded_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


class MeetingPoint(SyncMixin, Base):
    """Point d'un compte rendu de réunion. Un point non résolu est reporté à la réunion suivante (même origine,
    jamais dupliqué) ; il peut être transformé en tâche, observation, réserve, demande de précision ou décision."""

    __tablename__ = "meeting_points"
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    event_id: Mapped[str] = mapped_column(String(36), index=True)
    origin_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    carried_from_event_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    number: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20), default="information")  # information|decision|action|observation|precision|suivi
    status: Mapped[str] = mapped_column(String(20), default="ouvert")  # ouvert | resolu | reporte
    lot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    responsible_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    action_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    observation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

# --------------------------------------------------------------------------- ERP : socle de l'opération (1.5)
class ProjectParty(SyncMixin, Base):
    """Intervenant d'une opération : maître d'ouvrage, mandataire, cotraitant, BET, contrôleur, SPS, entreprise…
    Il renvoie à l'annuaire existant (client ou entreprise) : aucune fiche n'est dupliquée."""

    __tablename__ = "project_parties"
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    org_kind: Mapped[str] = mapped_column(String(20), default="company")  # client|company|libre
    org_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    name: Mapped[str] = mapped_column(String(200))  # nom affiché (repris de l'annuaire ou saisi)
    role: Mapped[str] = mapped_column(String(40))
    is_mandataire: Mapped[bool] = mapped_column(Boolean, default=False)
    mission: Mapped[str | None] = mapped_column(Text, nullable=True)
    share_percent: Mapped[float | None] = mapped_column(Float, nullable=True)  # part des honoraires (cotraitance)
    contact_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class MissionPhase(SyncMixin, Base):
    """Phase de la mission d'une opération (DIAG, ESQ, APS…). Remplace progressivement la liste `projects.phases`,
    tenue à jour en parallèle pour la compatibilité (postes synchronisés en version antérieure)."""

    __tablename__ = "mission_phases"
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    code: Mapped[str] = mapped_column(String(20))
    label: Mapped[str] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    folder: Mapped[str | None] = mapped_column(String(300), nullable=True)  # dossier des livrables dans l'arborescence
    responsible_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    members: Mapped[list] = mapped_column(JSONType, default=list)  # [{user_id, planned_hours}]
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    milestones: Mapped[list] = mapped_column(JSONType, default=list)  # [{label, date, done}]
    deliverables: Mapped[list] = mapped_column(JSONType, default=list)  # [{label, due_date, document_ids, done}]
    services: Mapped[str | None] = mapped_column(Text, nullable=True)  # prestations attendues
    planned_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    budget_ht: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)  # honoraires prévus pour la phase
    progress: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="a_venir")  # a_venir|en_cours|terminee|validee
    validated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


# --------------------------------------------------------------------------- ERP : honoraires et facturation de l'agence (1.5)
# Registre propre aux recettes de l'agence : distinct de `finance_entries` (argent des travaux, MOA → entreprises).
class FeeContract(SyncMixin, Base):
    """Contrat d'honoraires (convention de maîtrise d'œuvre). Le montant initial est figé à la signature : toute
    évolution passe par un avenant ; le montant actuel est CALCULÉ (initial + avenants signés), jamais enregistré."""

    __tablename__ = "fee_contracts"
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    client_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    title: Mapped[str] = mapped_column(String(300))
    mode: Mapped[str] = mapped_column(String(20), default="forfait")  # forfait|pourcentage|regie|mixte
    works_amount_ht: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)  # base travaux (pourcentage)
    rate_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    hourly_rate: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)  # régie
    vat_rate: Mapped[float] = mapped_column(Numeric(5, 2), default=20)
    payment_days: Mapped[int] = mapped_column(Integer, default=30)
    status: Mapped[str] = mapped_column(String(20), default="brouillon")  # brouillon|signe|resilie|solde
    signed_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    signed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)  # utilisateur qui a enregistré la signature
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    opportunity_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class FeeContractLine(SyncMixin, Base):
    """Ventilation du montant initial : phase × intervenant (party_id vide = notre agence). Figée à la signature."""

    __tablename__ = "fee_contract_lines"
    contract_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    phase_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    party_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    kind: Mapped[str] = mapped_column(String(20), default="base")  # base|complementaire
    label: Mapped[str | None] = mapped_column(String(300), nullable=True)
    amount_ht: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class FeeAmendment(SyncMixin, Base):
    """Avenant au contrat d'honoraires : variations par phase et par intervenant ; ne modifie jamais l'initial."""

    __tablename__ = "fee_amendments"
    contract_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    number: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(30), default="avenant")  # avenant|prestation_supplementaire|revision
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    lines: Mapped[list] = mapped_column(JSONType, default=list)  # [{phase_code, party_id, label, amount_ht (variation)}]
    amount_ht: Mapped[float] = mapped_column(Numeric(14, 2), default=0)  # total des variations
    status: Mapped[str] = mapped_column(String(20), default="brouillon")  # brouillon|signe|annule
    signed_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    signed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class FeeBillingItem(SyncMixin, Base):
    """Échéancier prévisionnel de facturation."""

    __tablename__ = "fee_billing_items"
    contract_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    phase_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    label: Mapped[str] = mapped_column(String(300))
    planned_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    amount_ht: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    invoice_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class FeeInvoice(SyncMixin, Base):
    """Facture (ou avoir) d'honoraires émise par l'agence. Numéro attribué à l'émission (série continue) ; une pièce
    émise n'est plus modifiable : on l'annule par un avoir."""

    __tablename__ = "fee_invoices"
    __table_args__ = (UniqueConstraint("agency_id", "number", name="uq_fee_invoices_number"),)
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    contract_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(10), default="facture")  # facture|avoir
    number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    credited_invoice_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    issue_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    lines: Mapped[list] = mapped_column(JSONType, default=list)  # [{phase_code, label, amount_ht}]
    amount_ht: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    vat_rate: Mapped[float] = mapped_column(Numeric(5, 2), default=20)
    vat_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    amount_ttc: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    status: Mapped[str] = mapped_column(String(20), default="brouillon")  # brouillon|emise|payee_partiellement|payee|annulee
    customer: Mapped[dict] = mapped_column(JSONType, default=dict)  # destinataire figé à l'émission
    issuer: Mapped[dict] = mapped_column(JSONType, default=dict)  # mentions de l'agence figées à l'émission
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    issued_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class FeePayment(SyncMixin, Base):
    __tablename__ = "fee_payments"
    invoice_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    paid_on: Mapped[date] = mapped_column(Date)
    amount_ttc: Mapped[float] = mapped_column(Numeric(14, 2))
    method: Mapped[str | None] = mapped_column(String(30), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)


class CostRate(SyncMixin, Base):
    """Coût horaire interne d'un collaborateur (donnée confidentielle : module « Coûts et rentabilité »)."""

    __tablename__ = "cost_rates"
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    hourly_cost: Mapped[float] = mapped_column(Numeric(10, 2))
    valid_from: Mapped[date] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ExternalCost(SyncMixin, Base):
    """Coût externe de l'agence sur une opération (sous-traitance, frais, reprographie…)."""

    __tablename__ = "external_costs"
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    phase_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    kind: Mapped[str] = mapped_column(String(30), default="sous_traitance")  # sous_traitance|frais|deplacement|reprographie|autre
    label: Mapped[str] = mapped_column(String(300))
    amount_ht: Mapped[float] = mapped_column(Numeric(14, 2))
    cost_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="prevu")  # prevu|engage|facture|paye
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


# --------------------------------------------------------------------------- ERP : temps passés, absences (1.5)
class TimeEntry(SyncMixin, Base):
    """Temps passé : une personne, une date, une durée ; rattaché à une opération, une phase, une tâche (facultatif).
    Alimente directement le réel des phases, la charge et le tableau économique (aucune recopie)."""

    __tablename__ = "time_entries"
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    phase_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    action_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    category: Mapped[str] = mapped_column(String(30), default="production")  # production|interne|commercial|formation|autre
    work_date: Mapped[date] = mapped_column(Date, index=True)
    minutes: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="saisi")  # saisi|soumis|valide|refuse
    validated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    refusal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class Absence(SyncMixin, Base):
    """Congé ou absence : réduit la capacité prise en compte dans la charge."""

    __tablename__ = "absences"
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="conges")  # conges|maladie|formation|recuperation|autre
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    half_day: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="demandee")  # demandee|validee|refusee|annulee
    validated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


# --------------------------------------------------------------------------- ERP : commercial (1.5)
class Opportunity(SyncMixin, Base):
    """Opportunité commerciale : prospect ou client de l'annuaire ; transformée une seule fois en opération."""

    __tablename__ = "opportunities"
    client_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[str | None] = mapped_column(String(40), nullable=True)  # consultation|appel_offres|recommandation|client|concours|autre
    stage: Mapped[str] = mapped_column(String(20), default="demande")  # demande|etude|offre|negociation|gagnee|perdue|abandonnee
    owner_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    program: Mapped[str | None] = mapped_column(String(300), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    estimated_works_ht: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    estimated_fees_ht: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    probability: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    outcome_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class FeeProposal(SyncMixin, Base):
    """Proposition d'honoraires (offre) versionnée, décomposée par phase."""

    __tablename__ = "fee_proposals"
    opportunity_id: Mapped[str] = mapped_column(String(36), index=True)
    version_number: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(300))
    mode: Mapped[str] = mapped_column(String(20), default="forfait")
    works_amount_ht: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    rate_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    lines: Mapped[list] = mapped_column(JSONType, default=list)  # [{phase_code, label, amount_ht}]
    total_ht: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    status: Mapped[str] = mapped_column(String(20), default="brouillon")  # brouillon|envoyee|acceptee|refusee|remplacee
    sent_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)



class IdempotencyKey(Base):
    """Réponse déjà donnée à une création portant un identifiant client (X-Client-Id). Une création renvoyée après une
    coupure (file d'attente hors connexion) reçoit la même réponse et rien n'est recréé, même après un redémarrage du
    serveur (1.10, refonte étape 1). Conservée 24 h ; ni sauvegardée ni synchronisée."""
    __tablename__ = "idempotency_keys"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256(utilisateur | identifiant client | adresse)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    status: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)

SYNC_MODELS: dict[str, type] = {
    "users": User,
    "comments": Comment,
    "notifications": Notification,
    "geo_layers": GeoLayer,
    "clients": Client,
    "companies": Company,
    "projects": Project,
    "lots": Lot,
    "incidents": Incident,
    "tasks": Task,
    "proposals": Proposal,
    "events": Event,
    "documents": Document,
    "document_versions": DocumentVersion,
    "document_annotations": DocumentAnnotation,
    "quotes": Quote,
    "quote_lines": QuoteLine,
    "dpgf_items": DpgfItem,
    "lot_nodes": LotNode,
    "cctp_requirements": CctpRequirement,
    "analysis_observations": AnalysisObservation,
    "comparisons": Comparison,
    "budget_lines": BudgetLine,
    "finance_entries": FinanceEntry,
    "finance_pieces": FinancePiece,
    "finance_piece_lines": FinancePieceLine,
    "market_scenarios": MarketScenario,
    "parcel_analyses": ParcelAnalysis,
    "reports": Report,
    "conversations": Conversation,
    "actions": Action,
    "transmittals": Transmittal,
    "transmittal_items": TransmittalItem,
    "transmittal_recipients": TransmittalRecipient,
    "share_links": ShareLink,
    "observations": Observation,
    "observation_events": ObservationEvent,
    "observation_photos": ObservationPhoto,
    "meeting_points": MeetingPoint,
    "project_parties": ProjectParty,
    "mission_phases": MissionPhase,
    "fee_contracts": FeeContract,
    "fee_contract_lines": FeeContractLine,
    "fee_amendments": FeeAmendment,
    "fee_billing_items": FeeBillingItem,
    "fee_invoices": FeeInvoice,
    "fee_payments": FeePayment,
    "cost_rates": CostRate,
    "external_costs": ExternalCost,
    "time_entries": TimeEntry,
    "absences": Absence,
    "opportunities": Opportunity,
    "fee_proposals": FeeProposal,
}
