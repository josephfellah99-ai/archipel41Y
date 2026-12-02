"""Identification de la nature d'une pièce : devis, devis rectificatif, facture, avoir, situation de travaux,
bon de commande, marché, avenant, décompte, ordre de service.

Méthode déterministe et explicable : chaque indice retenu est restitué (motif, extrait, page). Les mentions de
l'en-tête (titre du document) pèsent davantage que celles du corps : un devis cite souvent la « facturation »
dans ses conditions de paiement sans être une facture.

Règles de prudence :
- la classification n'est qu'une PROPOSITION : en cas d'indices concurrents ou faibles, la pièce est placée
  « à valider » par un utilisateur ;
- un devis signé ne se déduit pas du texte (un modèle vierge contient aussi « Bon pour accord ») : la présence
  d'une mention d'acceptation est seulement signalée ;
- le texte d'un document importé est une donnée, jamais une instruction.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from .numbers import fold

KINDS: dict[str, str] = {
    "devis": "Devis",
    "devis_rectificatif": "Devis rectificatif",
    "devis_signe": "Devis signé / accepté",
    "facture": "Facture",
    "avoir": "Avoir",
    "situation": "Situation de travaux",
    "decompte": "Décompte",
    "bon_commande": "Bon de commande",
    "marche": "Marché de travaux",
    "avenant": "Avenant",
    "ordre_service": "Ordre de service",
    "a_classer": "À classer",
}
# Familles : seules les OFFRES entrent dans une comparaison ; les pièces FINANCIÈRES vont au suivi financier.
OFFER_KINDS = {"devis", "devis_rectificatif", "devis_signe"}
FINANCIAL_KINDS = {"facture", "avoir", "situation", "decompte"}
CONTRACT_KINDS = {"marche", "avenant", "bon_commande", "ordre_service"}

# (nature, motif, expression, poids dans l'en-tête, poids dans le corps)
RULES: list[tuple[str, str, str, float, float]] = [
    ("facture", "titre « Facture »", r"\bfacture\b(?!\s+d.?avoir)", 6, 0.6),
    ("facture", "« Net à payer »", r"\bnet\s+a\s+payer\b", 3, 3),
    ("facture", "date d'échéance de paiement", r"\b(date\s+d.?)?echeance\b", 1.5, 1.5),
    ("facture", "pénalités / indemnité de recouvrement", r"indemnite\s+forfaitaire|penalites?\s+de\s+retard", 1, 1),
    ("facture", "« Montant à régler »", r"\b(montant|somme|reste)\s+a\s+(regler|payer)\b", 2, 2),
    ("avoir", "titre « Avoir »", r"\b(facture\s+d.?)?avoir\s*(n|no|numero|°|:)", 8, 2),
    ("avoir", "« Note de crédit »", r"\bnote\s+de\s+credit\b", 8, 2),
    ("avoir", "annulation d'une facture", r"\bannul\w*\s+(partiel\w*\s+)?(de\s+)?la\s+facture\b", 3, 3),
    ("situation", "« Situation de travaux »", r"\bsituation\s+(de\s+travaux|n|no|°|mensuelle)", 8, 3),
    ("situation", "état d'avancement / cumul", r"\b(etat\s+d.?avancement|cumul\s+anterieur|montant\s+cumule|deja\s+facture)", 3, 3),
    ("decompte", "« Décompte » (général / définitif / mensuel)", r"\b(projet\s+de\s+)?decompte\s+(general|definitif|final|mensuel)|\bdgd\b", 8, 3),
    ("bon_commande", "« Bon de commande »", r"\bbon\s+de\s+commande\b|\bordre\s+d.?achat\b", 7, 1.5),
    ("marche", "« Acte d'engagement » / « Marché de travaux »", r"\bacte\s+d.?engagement\b|\bmarche\s+(de\s+travaux|public|prive|n|no|°)", 7, 1),
    ("avenant", "« Avenant n° »", r"\bavenant\s*(n|no|numero|°)\s*\d*", 8, 2),
    ("ordre_service", "« Ordre de service »", r"\bordre\s+de\s+service\b|\bo\.s\.\s*n", 7, 1.5),
    ("devis", "titre « Devis »", r"\bdevis\b", 6, 0.8),
    ("devis", "« Proposition » / « Offre de prix »", r"\b(proposition\s+(commerciale|de\s+prix|financiere)|offre\s+de\s+prix|offre\s+n)", 5, 1),
    ("devis", "durée de validité de l'offre", r"\b(validite|valable)\b.{0,40}\b(jours?|mois|offre|devis)\b", 2, 2),
    ("devis_rectificatif", "« Rectificatif » / « annule et remplace »", r"\brectificati\w*|\bannule\s+et\s+remplace\b|\bdevis\s+modifie\b", 5, 3),
    ("devis_rectificatif", "indice ou version de révision", r"\b(indice\s+[b-z]\b|version\s*[2-9]\b|\bv[2-9]\b|revision\s*[1-9])", 2, 1),
]
ACCEPTANCE = re.compile(r"\bbon\s+pour\s+accord\b|\blu\s+et\s+approuve\b|\bdevis\s+(accepte|signe)\b|\bsignature\s+du\s+client\b")
HEADER_LINES = 8  # lignes non vides de l'en-tête (titre, émetteur, numéro)
# Mentions qui CITENT une autre pièce (« suivant notre devis », « à compter de l'ordre de service », « à réception de la
# facture ») : elles renseignent sur les liens, pas sur la nature du document — neutralisées avant l'analyse.
REFERENCE = re.compile(
    r"\b(suivant|selon|conformement\s+a(u|ux)?|en\s+reference\s+a(u)?|reference|ref\.?|vu|objet\s*:?|relati\w*\s+a(u)?|"
    r"a\s+compter\s+de|des|apres|avant|a\s+reception\s+de|lors\s+de|sur|par)\s+(l.?|la|le|les|notre|votre|du|de\s+la|des|au|aux)?\s*"
    r"(devis|facture\w*|marche|bon\s+de\s+commande|ordre\s+de\s+service|situation\w*|commande)\b")


@dataclass
class Clue:
    kind: str
    motif: str
    extrait: str
    page: int | None = None
    zone: str = "corps"  # en-tête | corps | nom du fichier
    poids: float = 0.0


@dataclass
class Classification:
    kind: str
    label: str
    status: str  # certain | probable | ambigu | inconnu
    confidence: float
    needs_validation: bool
    reasons: list[Clue] = field(default_factory=list)
    alternatives: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _excerpt(text: str, m: re.Match, width: int = 50) -> str:
    a, b = max(0, m.start() - width), min(len(text), m.end() + width)
    return re.sub(r"\s+", " ", text[a:b]).strip()


def classify(pages: list[tuple[int | None, str]], filename: str = "") -> Classification:
    """pages : [(numéro, texte)]. Retourne une proposition de nature, ses indices et son besoin de validation."""
    scores: dict[str, float] = {}
    clues: list[Clue] = []
    seen: set[tuple[str, str]] = set()

    def add(kind, motif, text, m, page, zone, w):
        if w <= 0:
            return
        scores[kind] = scores.get(kind, 0) + w
        if (kind, motif, zone) not in seen:  # un motif compte une fois par zone (pas de cumul illimité)
            seen.add((kind, motif, zone))
            clues.append(Clue(kind, motif, _excerpt(text, m), page, zone, w))

    fname = fold(filename)
    for kind, motif, rx, w_head, _w_body in RULES:
        m = re.search(rx, fname.replace("_", " ").replace("-", " "))
        if m:
            add(kind, motif, filename, m, None, "nom du fichier", w_head * 0.5)
    refs: list[str] = []
    first = True
    for number, raw in pages:
        text = fold(raw or "")
        if not text.strip():
            continue
        for m in REFERENCE.finditer(text):
            if len(refs) < 8:
                refs.append(re.sub(r"\s+", " ", m.group(0)))
        text = REFERENCE.sub(" [reference] ", text)
        lines = [ln for ln in text.splitlines() if ln.strip()]
        head = "\n".join(lines[:HEADER_LINES]) if first else ""
        body = "\n".join(lines[HEADER_LINES:]) if first else "\n".join(lines)
        first = False
        for kind, motif, rx, w_head, w_body in RULES:
            mh = re.search(rx, head) if head else None
            if mh:
                add(kind, motif, head, mh, number, "en-tête", w_head)
                continue
            n = len(re.findall(rx, body))
            if n:
                add(kind, motif, body, re.search(rx, body), number, "corps", w_body * min(n, 3))
    notes = []
    if refs:
        notes.append("Pièces citées (liens à établir, sans effet sur la nature) : " + " ; ".join(dict.fromkeys(refs)))
    alltext = "\n".join(fold(t or "") for _, t in pages)
    if ACCEPTANCE.search(alltext):
        notes.append("Mention d'acceptation présente (« bon pour accord », « lu et approuvé »…) : la signature effective "
                     "ne se déduit pas du texte — vérifiez le document avant de le déclarer signé.")
    # Un devis rectificatif est d'abord un devis : sa marque de révision ne compte que si un devis est reconnu.
    if "devis_rectificatif" in scores:
        if scores.get("devis", 0) >= 4:
            scores["devis_rectificatif"] += scores["devis"]
        else:
            scores.pop("devis_rectificatif")
    # Un avenant ou un ordre de service se réfère à un marché : la mention du marché ne fait pas du document un marché.
    if scores.get("avenant", 0) >= 6 or scores.get("ordre_service", 0) >= 6:
        scores["marche"] = scores.get("marche", 0) * 0.3
    # Une facture d'avoir est un avoir ; une facture de situation est une situation (même circuit financier).
    if scores.get("avoir", 0) >= 6:
        scores["facture"] = scores.get("facture", 0) * 0.3
    if scores.get("situation", 0) >= 6:
        scores["facture"] = scores.get("facture", 0) * 0.5
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    if not ranked or ranked[0][1] < 3:
        return Classification("a_classer", KINDS["a_classer"], "inconnu", 0.0, True, clues,
                              [{"kind": k, "label": KINDS[k], "score": round(v, 1)} for k, v in ranked[:3]],
                              notes + ["Aucun indice suffisant pour identifier la nature de la pièce : classement manuel requis."])
    top, s1 = ranked[0]
    family = _family(top)
    # Ce qui compte est la confusion ENTRE familles (offre / pièce financière / pièce contractuelle) : au sein d'une même
    # famille (devis / devis rectificatif), la nature la mieux étayée est retenue.
    rivals = [(k, v) for k, v in ranked[1:] if _family(k) != family]
    second, s2 = rivals[0] if rivals else (None, 0.0)
    margin = (s1 - s2) / s1
    competing = second is not None and s2 >= 3 and s2 >= 0.35 * s1
    if s1 >= 8 and margin >= 0.5 and not competing:
        status, conf = "certain", min(0.97, 0.75 + margin / 4)
    elif s1 >= 5 and margin >= 0.3 and not competing:
        status, conf = "probable", 0.6 + margin / 5
    else:
        status, conf = "ambigu", 0.35 + margin / 5
    if competing:
        notes.append(f"Indices concurrents : {KINDS[top]} / {KINDS[second]} — pièces de natures différentes, validation requise.")
    return Classification(top, KINDS[top], status, round(conf, 2), status == "ambigu", clues,
                          [{"kind": k, "label": KINDS[k], "score": round(v, 1)} for k, v in ranked[1:4]], notes)


def _family(kind: str) -> str:
    if kind in OFFER_KINDS:
        return "offre"
    if kind in FINANCIAL_KINDS:
        return "financier"
    if kind in CONTRACT_KINDS:
        return "contractuel"
    return "autre"


def family(kind: str | None) -> str:
    return _family(kind or "")
