"""Schémas Pydantic : validation stricte des formulaires côté serveur."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

PHASE_CODES = ["ESQ", "APS", "APD", "PC", "PRO", "DCE", "ACT", "EXE/VISA", "DET", "AOR"]
PHASE_LABELS = {
    "ESQ": "Esquisse",
    "APS": "Avant-projet sommaire",
    "APD": "Avant-projet définitif",
    "PC": "Permis de construire",
    "PRO": "Projet",
    "DCE": "Dossier de consultation des entreprises",
    "ACT": "Assistance aux contrats de travaux",
    "EXE/VISA": "Études d'exécution / Visa",
    "DET": "Direction de l'exécution des travaux",
    "AOR": "Assistance aux opérations de réception",
}


def _numeric_field(annotation) -> bool:
    import types
    import typing

    args = typing.get_args(annotation) if isinstance(annotation, (types.UnionType,)) or typing.get_origin(annotation) is typing.Union else (annotation,)
    return any(a in (int, float) for a in args)


# Capacité des colonnes Numeric(14, 2) des montants : 12 chiffres avant la virgule (audit de mission B01). Au-delà,
# PostgreSQL refuse l'écriture (débordement) et SQLite enregistre une valeur que les calculs ne savent plus traiter.
NUMBER_LIMIT = 1e12


def finite_number(name: str, v, limit: float = NUMBER_LIMIT):
    """Refuse NaN, ±Infinity (que le module json lit) et les nombres au-delà de la capacité de la colonne."""
    import math

    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return v
    if isinstance(v, float) and not math.isfinite(v):
        raise ValueError(f"{name} : un nombre fini est attendu.")
    if abs(v) >= limit:
        raise ValueError(f"{name} : valeur hors limites (inférieure à {limit:,.0f} en valeur absolue).".replace(",", "\u202f"))
    return v


class FrenchNumbers(BaseModel):
    """Accepte les nombres saisis « à la française » (« 1 250,50 », « 12,5 % ») dans les champs numériques.
    Une valeur illisible reste refusée avec un message explicite (jamais convertie en silence).
    Les nombres non finis (NaN, Infinity) et ceux qui dépassent la capacité de la colonne sont refusés (422) : limite
    générale NUMBER_LIMIT, ou plus basse pour un champ cité dans NUMBER_LIMITS."""

    model_config = ConfigDict(allow_inf_nan=False)
    NUMBER_LIMITS: ClassVar[dict[str, float]] = {}

    @model_validator(mode="before")
    @classmethod
    def _fr_numbers(cls, data):
        if not isinstance(data, dict):
            return data
        out = dict(data)
        for name, f in cls.model_fields.items():
            if name not in out or not _numeric_field(f.annotation):
                continue
            v = out[name]
            if isinstance(v, str):
                n = fr_number(name, v)
                out[name] = n if n is None else (int(n) if (int in typing_args(f.annotation) and float not in typing_args(f.annotation) and n == int(n)) else float(n))
            out[name] = finite_number(name, out.get(name), cls.NUMBER_LIMITS.get(name, NUMBER_LIMIT))
        return out


def fr_number(name: str, v: str) -> float | None:
    """Lit un nombre saisi à la française ; chaîne vide → None ; valeur illisible → erreur explicite."""
    from ai.document_analysis.numbers import parse_number

    if not v.strip():
        return None
    raw = v.replace("%", "").strip()
    # « 47.218 » (point décimal seul) : lecture standard, jamais comme séparateur de milliers
    n = float(raw) if __import__("re").fullmatch(r"-?\d+\.\d+", raw) else parse_number(raw)
    if n is None or not __import__("math").isfinite(float(n)):
        raise ValueError(f"{name} : « {v} » n'est pas un nombre valide.")
    return float(n)


TERRAIN_NUMERIC = __import__("re").compile(r".*_(m2|m|ml|ha|pct|nb)$")


def typing_args(annotation):
    import types
    import typing

    return typing.get_args(annotation) if isinstance(annotation, types.UnionType) or typing.get_origin(annotation) is typing.Union else (annotation,)


class Strict(FrenchNumbers):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _non_empty(v: str) -> str:
    if v is None or not str(v).strip():
        raise ValueError("Champ obligatoire.")
    return v


# ---------------------------------------------------------------- contacts / sous-objets
class Contact(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = ""
    role: str | None = None
    email: str | None = None
    phone: str | None = None


class Phase(FrenchNumbers):
    model_config = ConfigDict(extra="ignore")
    code: str
    label: str | None = None
    enabled: bool = True
    start: date | None = None
    end: date | None = None
    status: Literal["a_venir", "en_cours", "terminee"] = "a_venir"
    progress: int = Field(0, ge=0, le=100)
    fee_share: float | None = None


class TeamMember(BaseModel):
    model_config = ConfigDict(extra="ignore")
    user_id: str
    role: str | None = None


class Participant(BaseModel):
    model_config = ConfigDict(extra="ignore")
    user_id: str | None = None
    name: str = ""
    email: str | None = None


# ---------------------------------------------------------------- Clients
class ClientIn(Strict):
    status: Literal["client", "prospect"] = "client"
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["particulier", "entreprise", "collectivite", "promoteur"] = "particulier"
    email: EmailStr | None = None
    phone: str | None = Field(None, max_length=50)
    address: str | None = Field(None, max_length=300)
    postal_code: str | None = Field(None, max_length=10)
    city: str | None = Field(None, max_length=120)
    siret: str | None = Field(None, max_length=20)
    contacts: list[Contact] = []
    notes: str | None = None
    history: list[dict] = []

    @field_validator("email", mode="before")
    @classmethod
    def empty_email(cls, v):
        return v or None

    @field_validator("siret")
    @classmethod
    def siret_ok(cls, v):
        if v:
            digits = v.replace(" ", "")
            if not digits.isdigit() or len(digits) != 14:
                raise ValueError("Le SIRET doit comporter 14 chiffres.")
            return digits
        return v


class CompanyIn(Strict):
    name: str = Field(min_length=1, max_length=200)
    siret: str | None = Field(None, max_length=20)
    specialties: list[str] = []
    email: EmailStr | None = None
    phone: str | None = Field(None, max_length=50)
    address: str | None = Field(None, max_length=300)
    postal_code: str | None = Field(None, max_length=10)
    city: str | None = Field(None, max_length=120)
    contacts: list[Contact] = []
    insurance: str | None = None
    rating: int | None = Field(None, ge=1, le=5)
    notes: str | None = None
    history: list[dict] = []
    category: Literal["entreprise", "architecte", "bet", "economiste", "controle", "sps", "opc", "geometre", "fournisseur", "autre"] = "entreprise"

    _empty_email = field_validator("email", mode="before")(lambda cls, v: v or None)
    _siret = field_validator("siret")(ClientIn.siret_ok.__func__)


# ---------------------------------------------------------------- Projets
class ProjectIn(Strict):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    client_id: str | None = None
    description: str | None = None
    program: str | None = Field(None, max_length=200)
    address: str | None = Field(None, max_length=300)
    postal_code: str | None = Field(None, max_length=10)
    city: str | None = Field(None, max_length=120)
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    # suspendu / abandonne (1.8) : situations d'une opération, en plus des étapes du cycle de vie
    status: Literal["etude", "consultation", "chantier", "reception", "archive", "suspendu", "abandonne"] = "etude"
    phases: list[Phase] | None = None
    current_phase: str | None = None
    team: list[TeamMember] = []
    terrain: dict[str, Any] = {}
    surface_m2: float | None = Field(None, ge=0)
    budget_initial: float | None = Field(None, ge=0)
    fee_rate: float | None = Field(None, ge=0, le=100)
    start_date: date | None = None
    end_date: date | None = None
    progress: int = Field(0, ge=0, le=100)
    confidential: bool = False
    color: str | None = None

    @model_validator(mode="after")
    def dates_ok(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("La date de fin doit être postérieure à la date de début.")
        return self

    @field_validator("terrain")
    @classmethod
    def _terrain_numbers(cls, t: dict[str, Any]) -> dict[str, Any]:
        out = dict(t or {})
        for k, v in out.items():
            if isinstance(v, str) and TERRAIN_NUMERIC.match(k):
                n = fr_number(f"terrain.{k}", v)
                if n is not None and n < 0:
                    raise ValueError(f"terrain.{k} : une valeur positive est attendue.")
                out[k] = n
            # nombre non fini : la colonne JSON l'enregistrerait (« Infinity ») et la fiche ne serait plus lisible
            out[k] = finite_number(f"terrain.{k}", out[k])
        return out


class LotIn(Strict):
    project_id: str
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)
    company_id: str | None = None
    budget: float | None = Field(None, ge=0)
    contract_amount: float | None = Field(None, ge=0)
    status: Literal["a_consulter", "consultation", "attribue", "en_cours", "receptionne"] = "a_consulter"
    progress: int = Field(0, ge=0, le=100)
    notes: str | None = None


class IncidentIn(Strict):
    project_id: str
    lot_id: str | None = None
    company_id: str | None = None
    date: date
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    severity: Literal["faible", "moyenne", "haute", "critique"] = "moyenne"
    status: Literal["ouvert", "en_cours", "clos"] = "ouvert"
    resolution: str | None = None


# ---------------------------------------------------------------- Planning
ACTIVITIES = [
    "terrassement", "fondations", "beton", "maconnerie", "charpente", "couverture",
    "etancheite", "facade", "peinture_ext", "menuiseries_ext", "vrd", "grue",
    "interieur", "second_oeuvre", "autre",
]


class TaskIn(Strict):
    project_id: str
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["chantier", "etude", "administratif", "todo"] = "chantier"
    start_date: date
    duration_days: int = Field(1, ge=0, le=3650)
    milestone: bool = False
    depends_on: list[str] = []
    responsible_id: str | None = None
    company_id: str | None = None
    lot_id: str | None = None
    progress: int = Field(0, ge=0, le=100)
    activity: str = "autre"
    priority: Literal["basse", "normale", "haute"] = "normale"
    baseline_start: date | None = None
    baseline_end: date | None = None
    notes: str | None = None
    phase_code: str | None = Field(None, max_length=20)

    @field_validator("activity")
    @classmethod
    def act(cls, v):
        if v not in ACTIVITIES:
            raise ValueError("Type d'activité inconnu.")
        return v


# ---------------------------------------------------------------- Agenda
class EventIn(Strict):
    title: str = Field(min_length=1, max_length=200)
    kind: Literal["rdv_client", "reunion_entreprise", "reunion_chantier", "visite_chantier", "echeance_admin", "livrable", "interne", "autre"] = "rdv_client"
    start: datetime
    end: datetime
    all_day: bool = False
    location: str | None = Field(None, max_length=300)
    project_id: str | None = None
    participants: list[Participant] = []
    reminder_minutes: int | None = Field(None, ge=0, le=60 * 24 * 14)
    description: str | None = None
    minutes: str | None = None
    document_ids: list[str] = []
    organizer_id: str | None = None
    client_id: str | None = None
    company_id: str | None = None

    @model_validator(mode="after")
    def order(self):
        if self.end < self.start:
            raise ValueError("La fin du rendez-vous doit être postérieure à son début.")
        return self


# ---------------------------------------------------------------- Documents
DOC_CATEGORIES = [
    "plan", "devis", "cctp", "dpgf", "contrat", "facture", "compte_rendu", "photo",
    "administratif", "urbanisme", "maquette", "rapport", "courrier", "autre",
]


class DocumentPatch(Strict):
    name: str | None = Field(None, min_length=1, max_length=300)
    category: str | None = None
    tags: list[str] | None = None
    project_id: str | None = None
    confidential: bool | None = None
    description: str | None = None
    linked: dict | None = None
    status: Literal["travail", "brouillon", "en_preparation", "a_verifier", "attente_validation", "transmis", "en_traitement", "a_corriger",
                    "corrige", "valide", "refuse", "diffuse", "archive"] | None = None
    related_ids: list[str] | None = None
    folder: str | None = Field(None, max_length=300)
    revision: str | None = Field(None, max_length=20)  # indice (A, B, C…)
    # nature confirmée par l'utilisateur (devis, facture, avoir…) : remplace la proposition de l'analyse, décision tracée
    doc_kind: Literal["devis", "devis_rectificatif", "devis_signe", "facture", "avoir", "situation", "decompte", "bon_commande",
                      "marche", "avenant", "ordre_service"] | None = None

    @field_validator("category")
    @classmethod
    def cat(cls, v):
        if v is not None and v not in DOC_CATEGORIES:
            raise ValueError("Catégorie inconnue.")
        return v


# ---------------------------------------------------------------- Devis
LINE_STATUSES = ["inclus", "compris_ailleurs", "exclu", "optionnel", "variante", "a_verifier"]


class QuoteLineIn(Strict):
    NUMBER_LIMITS: ClassVar[dict[str, float]] = {"quantity": 1e11, "unit_price": 1e10}  # Numeric(14,3) et (14,4)
    quote_id: str
    position: int = 0
    section: str | None = None
    code: str | None = None
    designation: str = Field(min_length=1)
    quantity: float | None = None
    unit: str | None = Field(None, max_length=20)
    unit_price: float | None = None
    total_ht: float | None = None
    vat_rate: float | None = Field(None, ge=0, le=100)
    status: Literal["inclus", "compris_ailleurs", "exclu", "optionnel", "variante", "a_verifier"] = "inclus"
    dpgf_item_id: str | None = None
    confidence: float | None = None
    page: int | None = None
    raw: str | None = None
    corrected: bool = True


class QuoteIn(Strict):
    project_id: str
    lot_id: str | None = None
    company_id: str | None = None
    company_name_raw: str | None = None
    document_id: str | None = None
    reference: str | None = None
    quote_date: date | None = None
    validity_days: int | None = Field(None, ge=0)
    status: Literal["a_verifier", "valide", "retenu", "rejete"] = "a_verifier"
    delay_text: str | None = None
    delay_days: int | None = Field(None, ge=0)
    payment_terms: str | None = None
    conditions: list[str] = []
    exclusions: list[str] = []
    reserves: list[str] = []
    variants: list[str] = []
    declared_ht: float | None = None
    declared_tva: float | None = None
    declared_ttc: float | None = None
    notes: str | None = None
    doc_kind: Literal["devis", "devis_rectificatif", "devis_signe", "a_classer"] = "devis"
    supersedes_id: str | None = None


class DpgfItemIn(Strict):
    NUMBER_LIMITS: ClassVar[dict[str, float]] = {"quantity": 1e11, "estimated_unit_price": 1e10}  # Numeric(14,3) et (14,4)
    project_id: str
    lot_id: str | None = None
    position: int = 0
    code: str | None = None
    section: str | None = None
    designation: str = Field(min_length=1)
    unit: str | None = None
    quantity: float | None = None
    estimated_unit_price: float | None = None
    cctp_ref: str | None = None
    source_document_id: str | None = None


# ---------------------------------------------------------------- Finances
class BudgetLineIn(Strict):
    project_id: str
    lot_id: str | None = None
    label: str = Field(min_length=1, max_length=200)
    initial_amount: float = 0
    current_amount: float = 0
    notes: str | None = None


FINANCE_KINDS = ["marche", "bon_commande", "avenant", "travaux_supp", "situation", "facture", "acompte", "avoir", "decompte",
                 "retenue", "paiement", "depense", "honoraires"]


class FinanceEntryIn(Strict):
    project_id: str
    lot_id: str | None = None
    company_id: str | None = None
    quote_id: str | None = None
    kind: Literal["marche", "bon_commande", "avenant", "travaux_supp", "situation", "facture", "acompte", "avoir", "decompte",
                  "retenue", "paiement", "depense", "honoraires"]
    label: str = Field(min_length=1, max_length=200)
    reference: str | None = None
    entry_date: date
    due_date: date | None = None
    amount_ht: float
    vat_rate: float = Field(20, ge=0, le=100)
    amount_ttc: float | None = None
    status: Literal["prevu", "emis", "valide", "paye", "annule"] = "prevu"
    situation_number: int | None = None
    progress_percent: float | None = Field(None, ge=0, le=100)
    notes: str | None = None
    parent_id: str | None = None  # marché ou bon de commande dont relève la pièce
    document_id: str | None = None  # pièce justificative (document original conservé)

    @model_validator(mode="after")
    def compute_ttc(self):
        # TTC calculé par le moteur déterministe lorsqu'il n'est pas fourni ; un TTC indiqué sur la pièce est CONSERVÉ
        # tel quel (jamais corrigé silencieusement) et toute incohérence est signalée par le contrôle financier.
        from ai.document_analysis.calc import ttc_from_ht

        if self.amount_ttc is None:
            self.amount_ttc = ttc_from_ht(self.amount_ht, self.vat_rate)
            finite_number("amount_ttc", float(self.amount_ttc))  # TTC calculé : même capacité de colonne que le HT
        return self


class ProposalIn(Strict):
    project_id: str
    source: str = "manuel"
    kind: str = "decaler_tache"
    target_id: str | None = None
    payload: dict = {}
    reason: str


# ---------------------------------------------------------------- Utilisateurs
class UserPermissions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    modules: dict[str, Literal["none", "read", "write", "full"]] = {}
    projects: dict[str, Literal["none", "read", "write"]] = {}
    assigned_only: bool = False

    @field_validator("modules")
    @classmethod
    def _known_modules(cls, v):
        from .security import MODULES

        unknown = set(v) - set(MODULES)
        if unknown:
            raise ValueError(f"Module(s) inconnu(s) : {', '.join(sorted(unknown))}.")
        return v


class UserCreate(Strict):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    role: Literal["admin", "manager", "member", "viewer"] = "member"
    password: str
    must_change_password: bool = False
    job_title: str | None = None
    phone: str | None = None
    color: str | None = None
    permissions: UserPermissions | None = None
    position: Literal["direction", "associe", "chef_projet", "architecte", "assistant", "raf", "externe", "autre"] | None = None
    skills: list[str] = []
    weekly_hours: float | None = Field(None, ge=0, le=80)


class UserUpdate(Strict):
    full_name: str | None = Field(None, min_length=1, max_length=200)
    role: Literal["admin", "manager", "member", "viewer"] | None = None
    active: bool | None = None
    job_title: str | None = None
    phone: str | None = None
    color: str | None = None
    password: str | None = None
    preferences: dict | None = None
    permissions: UserPermissions | None = None
    position: Literal["direction", "associe", "chef_projet", "architecte", "assistant", "raf", "externe", "autre"] | None = None
    skills: list[str] | None = None
    weekly_hours: float | None = Field(None, ge=0, le=80)
    version: int | None = None


class LoginIn(BaseModel):
    email: str
    password: str
    mode: Literal["admin", "collaborateur"] | None = None
    totp: str | None = Field(default=None, max_length=12)  # code de double authentification, si activée
    device: str | None = Field(default=None, max_length=120)  # nom du poste synchronisé (session d'appareil)
    remember: bool = False  # « Rester connecté sur ce poste » : session de 30 jours, fermée à la déconnexion


class InvitationIn(Strict):
    kind: Literal["demo", "projet"]
    label: str = Field(min_length=1, max_length=200)
    guest_name: str | None = Field(None, max_length=200)
    guest_email: EmailStr | None = None
    valid_days: int = Field(7, ge=1, le=365)
    expires_at: datetime | None = None
    max_uses: int = Field(5, ge=1, le=1000)
    project_ids: list[str] = []
    modules: list[Literal["fiche", "documents", "planning", "terrain"]] = ["fiche", "documents"]
    doc_categories: list[str] = []
    can_download: bool = False
    can_comment: bool = False
    session_hours: int = Field(8, ge=1, le=72)

    @model_validator(mode="after")
    def _projects_required(self):
        if self.kind == "projet" and not self.project_ids:
            raise ValueError("Une invitation à un projet doit désigner au moins un projet.")
        return self


class SetupIn(Strict):
    agency_name: str = Field(min_length=1, max_length=200)
    agency_siret: str | None = None
    agency_address: str | None = None
    admin_email: EmailStr
    admin_name: str = Field(min_length=1)
    admin_password: str
