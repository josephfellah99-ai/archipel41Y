"""Traçabilité bidirectionnelle (phase 5) : règles pures, sans base de données.

- Types d'annotation métier : couleur fixe ET libellé court (lisible à l'impression et pour les daltoniens).
- Conversion d'un constat de l'analyse (anomalie d'un devis, point à examiner d'une pièce financière) en observation
  sourcée : document, version, page, position sur la page, ligne. Rien n'est inventé : sans position connue, aucune
  zone n'est proposée et la source dit seulement la page (ou rien) avec le texte lu.
- Empreinte d'un constat : la relance de l'analyse ne propose pas deux fois la même observation, et une observation
  rejetée n'est pas reproposée.
- Les annotations proposées par l'analyse sont « proposee » : une personne les accepte ou les rejette.

Les natures suivent ai/analysis/observations.py. Une erreur de calcul est une « erreur certaine » au sens
arithmétique (les nombres lus ne concordent pas) : la lecture elle-même peut être fautive, ce que dit la confiance.
Aucune observation ne qualifie une pièce d'irrégulière.
"""
from __future__ import annotations

import hashlib
from typing import Any

# type métier -> (libellé, couleur, marque courte)
TYPES = {
    "erreur": ("Erreur", "#B42318", "E"),
    "omission": ("Omission", "#B54708", "O"),
    "prix_suspect": ("Prix suspect", "#9E3D00", "€"),
    "question": ("Question", "#1D4ED8", "?"),
    "recommandation": ("Recommandation", "#5B21B6", "R"),
    "valide": ("Validé", "#027A48", "✓"),
    "a_verifier": ("À vérifier", "#6B7280", "!"),
}
FORMES = ("zone", "repere", "note", "fleche", "surlignage")
ETATS = ("proposee", "validee", "rejetee")

# --------------------------------------------------------------------------- correspondances
# code -> (nature, type d'annotation, niveau, confiance, titre)
DEVIS = {
    "calcul_ligne": ("erreur_certaine", "erreur", 1, 0.9, "Quantité × prix unitaire différent du montant de la ligne"),
    "montant_negatif": ("hypothese", "question", 1, 0.6, "Montant négatif dans le devis"),
    "taux_tva": ("incoherence_probable", "a_verifier", 1, 0.8, "Taux de TVA inhabituel"),
    "doublon": ("incoherence_probable", "a_verifier", 1, 0.7, "Ligne en double probable"),
    "total_ht": ("erreur_certaine", "erreur", 1, 0.85, "Total HT différent de la somme des lignes"),
    "total_tva": ("erreur_certaine", "erreur", 1, 0.85, "TVA différente du calcul"),
    "total_ttc": ("erreur_certaine", "erreur", 1, 0.85, "Total TTC différent du calcul"),
    "coherence_declaree": ("incoherence_probable", "a_verifier", 1, 0.75, "Totaux déclarés incohérents entre eux"),
    "tva_absente": ("difference_presentation", "a_verifier", 1, 0.6, "TVA non indiquée"),
}
FACTURES = {
    "calcul_ligne": ("erreur_certaine", "erreur", 1, 0.9, "Quantité × prix unitaire différent du montant de la ligne"),
    "total_ht": ("erreur_certaine", "erreur", 1, 0.85, "Total HT différent de la somme des lignes"),
    "tva": ("erreur_certaine", "erreur", 1, 0.85, "TVA différente du calcul"),
    "ttc": ("erreur_certaine", "erreur", 1, 0.85, "TTC différent de HT + TVA"),
    "hors_pieces_contractuelles": ("incoherence_probable", "a_verifier", 1, 0.7, "Prestation absente des pièces contractuelles"),
    "prix_superieur": ("incoherence_probable", "prix_suspect", 1, 0.7, "Prix unitaire supérieur à la pièce contractuelle"),
    "quantite_depassee": ("incoherence_probable", "a_verifier", 1, 0.75, "Quantité cumulée supérieure au marché"),
    "situation_soustraction": ("erreur_certaine", "erreur", 1, 0.9, "Montant de la situation ≠ cumul − cumul antérieur"),
    "situation_numero": ("incoherence_probable", "a_verifier", 1, 0.8, "Numéro de situation déjà utilisé"),
    "situation_cumul_anterieur": ("incoherence_probable", "erreur", 1, 0.85, "Cumul antérieur différent de la situation précédente"),
    "situation_precedente_absente": ("omission_possible", "question", 1, 0.6, "Situations antérieures non transmises"),
    "situation_depassement": ("incoherence_probable", "a_verifier", 1, 0.8, "Cumul supérieur au montant actualisé du marché"),
    "situation_avancement": ("incoherence_probable", "a_verifier", 1, 0.7, "Avancement incohérent avec le cumul"),
    "retenue_non_mentionnee": ("omission_possible", "omission", 1, 0.6, "Retenue de garantie non mentionnée"),
    "retenue_ecart": ("incoherence_probable", "a_verifier", 1, 0.7, "Retenue de garantie différente du taux du marché"),
    "acompte_ecart": ("incoherence_probable", "a_verifier", 1, 0.7, "Acompte déduit différent de l'acompte enregistré"),
    "sans_piece_contractuelle": ("omission_possible", "question", 1, 0.6, "Aucune pièce contractuelle pour comparer"),
    "acompte_non_deduit": ("omission_possible", "omission", 1, 0.65, "Acompte enregistré non déduit"),
    "doublon": ("incoherence_probable", "a_verifier", 1, 0.8, "Pièce en double probable"),
    "chevauchement_lots": ("hypothese", "question", 2, 0.55, "Prestation à la frontière de deux lots"),
    "chevauchement_pieces": ("incoherence_probable", "a_verifier", 1, 0.7, "Prestation déjà facturée"),
}
# purement informatif : ce n'est pas un constat à examiner
IGNORES = {"multi_lots", "lignes_a_verifier"}


def type_info(t: str | None) -> dict:
    lab, color, mark = TYPES.get(t or "", ("Annotation", "#D52B1E", "•"))
    return {"type": t, "label": lab, "color": color, "mark": mark}


def bbox_of(location: Any, pad: float = 0.004) -> dict | None:
    """{"page", "bbox": [x0, y0, x1, y1]} (fractions 0–1) -> {x, y, w, h}, légèrement élargi, borné à la page.
    Une position absente ou incohérente rend None : on ne surligne jamais au hasard."""
    if not isinstance(location, dict) or "bbox" not in location:
        return None
    try:
        x0, y0, x1, y1 = (float(v) for v in location["bbox"])
    except (TypeError, ValueError):
        return None
    if not (0 <= x0 < x1 <= 1.0001 and 0 <= y0 < y1 <= 1.0001):
        return None
    x0, y0 = max(0.0, x0 - pad), max(0.0, y0 - pad)
    x1, y1 = min(1.0, x1 + pad), min(1.0, y1 + pad)
    return {"x": round(x0, 5), "y": round(y0, 5), "w": round(x1 - x0, 5), "h": round(y1 - y0, 5)}


def page_of(location: Any) -> int | None:
    try:
        p = int((location or {}).get("page"))
    except (TypeError, ValueError, AttributeError):
        return None
    return p if p >= 1 else None


def fingerprint(*parts: Any) -> str:
    return hashlib.sha1("|".join("" if p is None else str(p) for p in parts).encode("utf-8")).hexdigest()


def source_ligne(*, document_id: str, version: int | None, location: Any, excerpt: str | None,
                 quote_line_id: str | None = None) -> list[dict]:
    """Sources d'un constat porté par une ligne : le document (version, page, position si connues), puis la ligne."""
    doc: dict = {"type": "document", "document_id": document_id}
    if version:
        doc["version"] = int(version)
    page = page_of(location)
    if page:
        doc["page"] = page
        b = bbox_of(location)
        if b:
            doc["bbox"] = b
    lieu = (f"Feuille « {location.get('feuille')} », ligne {location.get('ligne')} : "
            if isinstance(location, dict) and "feuille" in location else "")
    if excerpt or lieu:
        doc["excerpt"] = (lieu + (excerpt or "")).strip()[:1000]
    out = [doc]
    if quote_line_id:
        out.append({"type": "ligne_devis", "quote_line_id": quote_line_id})
    return out


def depuis_anomalie_devis(a: dict, *, quote: dict, line: dict | None, document_id: str, version: int | None) -> dict | None:
    """Anomalie du moteur de calcul d'un devis (ai/document_analysis/calc.py) -> observation proposée."""
    code = a.get("code")
    if code in IGNORES or code not in DEVIS:
        return None
    nature, atype, level, conf, title = DEVIS[code]
    if len(a.get("codes") or []) > 1:
        title = "Totaux du devis différents du calcul"
    loc = (line or {}).get("location")
    src = source_ligne(document_id=document_id, version=version, location=loc,
                       excerpt=(line or {}).get("raw") or (line or {}).get("designation") or a.get("designation"),
                       quote_line_id=(line or {}).get("id"))
    ligne = f" (ligne {line['position'] + 1})" if line and line.get("position") is not None else ""
    return {
        "level": level, "nature": nature, "confidence": conf, "origin": "regle", "rule_id": f"devis.{code}",
        "title": f"{title} – {quote.get('label')}"[:300],
        "observation": f"{(a.get('message') or title).strip().rstrip('.')}{ligne}. À examiner.",
        "context": f"Constat du contrôle arithmétique du {quote.get('label')} : les nombres lus sont comparés entre eux, "
                   "sans hypothèse. La lecture du document (OCR, tableau) peut elle-même être en cause : vérifiez sur l'original.",
        "question": "Pouvez-vous confirmer ou corriger ce montant ?" if nature == "erreur_certaine" else None,
        "sources": src, "values": [], "hypotheses": [], "missing_info": [] if bbox_of(loc) else
        ["Constat portant sur les totaux du document : aucune ligne à surligner." if line is None else
         "Position de la ligne sur la page non disponible : la page s'ouvre, sans surlignage."],
        "_annotation": atype, "_fp": fingerprint("devis", "+".join(a.get("codes") or [code]), document_id, (line or {}).get("id")),
        "_lot_id": quote.get("lot_id"), "_company_id": quote.get("company_id"), "_quote_id": quote.get("id"),
    }


def depuis_alerte_piece(al: dict, *, piece: dict, lines: list[dict], document_id: str, version: int | None) -> list[dict]:
    """Point à examiner d'une pièce financière (ai/analysis/factures.py) -> une observation par ligne citée
    (ou une seule pour la pièce quand aucune ligne n'est citée)."""
    code = al.get("code")
    if code in IGNORES or code not in FACTURES:
        return []
    nature, atype, level, conf, title = FACTURES[code]
    by_pos = {ln.get("position"): ln for ln in lines}
    cited = [by_pos[p] for p in (al.get("lignes") or []) if p in by_pos] or [None]
    out = []
    for ln in cited:
        if ln is not None:
            src = source_ligne(document_id=document_id, version=version, location=ln.get("location"),
                               excerpt=ln.get("raw") or ln.get("designation"))
        else:
            page = (al.get("source") or {}).get("page")
            src = [{"type": "document", "document_id": document_id, **({"version": int(version)} if version else {}),
                    **({"page": int(page)} if page else {})}]
            txt = (al.get("source") or {}).get("texte")
            if txt:
                src[0]["excerpt"] = str(txt)[:1000]
        vals = []
        for k, v in (al.get("valeurs") or {}).items():
            if isinstance(v, (str, int, float)) and str(v).strip():
                vals.append({"label": k.replace("_", " "), "value": str(v), "provenance": "calcule" if k in ("attendu", "ecart") else "extrait",
                             **({"formula": "calcul de l'application à partir des nombres lus (voir le constat)"} if k in ("attendu", "ecart") else {}),
                             "unit": "€" if k in ("attendu", "ecrit", "ecart") else None})
        ligne = f" (ligne {ln['position'] + 1})" if ln is not None else ""
        out.append({
            "level": level, "nature": nature, "confidence": conf, "origin": "regle", "rule_id": f"piece.{code}",
            "title": f"{title} – {piece.get('label')}"[:300],
            "observation": al.get("message") or title,
            "context": f"Point relevé par le contrôle de la pièce {piece.get('label')}{ligne}. Il reste à examiner avec les pièces "
                       "justificatives et les conditions du marché : ce n'est pas une conclusion.",
            "recommendation": al.get("action"),
            "sources": src, "values": vals[:10], "hypotheses": [],
            "missing_info": [] if (ln is not None and bbox_of(ln.get("location"))) else
            ["Position sur la page non disponible : la page s'ouvre, sans surlignage."],
            "_annotation": atype, "_fp": fingerprint("piece", code, document_id, ln.get("id") if ln else None, al.get("message")),
            "_lot_id": (ln or {}).get("lot_id") or piece.get("lot_id"), "_company_id": piece.get("company_id"), "_quote_id": None,
        })
    return out


# thème d'une demande de précision (phase 3) -> (nature, type d'annotation, confiance)
THEMES = {
    "metre": ("incoherence_probable", "a_verifier", 0.7),
    "cctp": ("hypothese", "question", 0.6),
    "comparabilite": ("difference_presentation", "question", 0.6),
}
TOTAUX = ("total_ht", "total_tva", "total_ttc", "coherence_declaree")


def regrouper_totaux(anomalies: list[dict]) -> list[dict]:
    """Les écarts de totaux d'un même devis découlent souvent l'un de l'autre (HT faux, donc TVA et TTC faux) :
    une seule observation les réunit, avec tous les messages."""
    tot = [a for a in anomalies if a.get("code") in TOTAUX]
    if len(tot) < 2:
        return list(anomalies)
    first = tot[0]
    merged = {**first, "message": " ".join((a.get("message") or "").strip() for a in tot if a.get("message")),
              "codes": [a["code"] for a in tot]}
    return [a for a in anomalies if a.get("code") not in TOTAUX] + [merged]


def depuis_demande(dq: dict, *, entreprise: str, lot: str | None, line: dict | None, document_id: str, version: int | None,
                   quote_id: str) -> dict:
    """Demande de précision de l'analyse d'un lot (ai/analysis/decision.py) -> observation proposée."""
    nature, atype, conf = THEMES.get(dq.get("theme"), ("hypothese", "question", 0.6))
    src = source_ligne(document_id=document_id, version=version, location=(line or {}).get("location"),
                       excerpt=(line or {}).get("raw") or (line or {}).get("designation"), quote_line_id=(line or {}).get("id"))
    return {
        "level": 2, "nature": nature, "confidence": conf, "origin": "regle", "rule_id": f"lot.{dq.get('theme') or 'precision'}",
        "title": f"Précision à demander – {dq.get('objet')} – {entreprise}"[:300],
        "observation": dq.get("texte"), "question": dq.get("texte"),
        "context": f"Point relevé par l'analyse comparative{' du ' + lot if lot else ''} : il faut une réponse de l'entreprise "
                   "pour comparer les offres à prestation égale. Il ne préjuge pas de la suite donnée à l'offre.",
        "sources": src, "values": [], "hypotheses": [],
        "missing_info": [] if bbox_of((line or {}).get("location")) else
        ["Position de la ligne sur la page non disponible : la page s'ouvre, sans surlignage."],
        "_annotation": atype, "_fp": fingerprint("lot", dq.get("theme"), quote_id, (line or {}).get("id"), dq.get("texte")),
        "_quote_id": quote_id,
    }


def annotation_proposee(obs: dict) -> dict | None:
    """Zone proposée sur la position connue de la ligne ; None si la position n'est pas connue."""
    doc = next((s for s in obs.get("sources") or [] if s.get("type") == "document"), None)
    if not doc or not doc.get("bbox") or not doc.get("page"):
        return None
    t = type_info(obs.get("_annotation"))
    return {"document_id": doc["document_id"], "version_number": doc.get("version"), "page": doc["page"], "kind": "zone",
            "geometry": doc["bbox"], "annotation_type": t["type"], "color": t["color"],
            "text": obs["title"][:2000], "status": "proposee", "origin": "regle"}


def fil(*, lot: str | None, entreprise: str | None, page: int | None, ligne: int | None) -> str:
    """« Lot 05 › Durand › p. 2 › l. 14 »."""
    parts = [lot, entreprise, f"p. {page}" if page else None, f"l. {ligne}" if ligne else None]
    return " › ".join(p for p in parts if p)
