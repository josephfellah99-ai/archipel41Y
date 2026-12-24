"""Factures, situations et répartition multi-lots (phase 4 de l'analyse des marchés) : fonctions pures et testées.

Une pièce financière (facture, situation, acompte, décompte, avoir, avenant, marché) est lue ligne par ligne ; chaque
ligne reçoit son lot (ai/analysis/lots.py) et la pièce est **ventilée** : une facture qui couvre plusieurs lots n'est
jamais affectée en entier à un seul lot.

Contrôles, tous déterministes :
- calculs de la pièce : quantité × prix unitaire, somme des lignes, TVA par taux, HT + TVA = TTC ;
- rapprochement de chaque ligne avec les pièces contractuelles de l'entreprise (marché et avenants ; à défaut, son
  devis, signalé comme tel) : prix unitaire supérieur, quantité cumulée dépassée, prestation absente ;
- situations : montant cumulé − cumul antérieur = montant de la situation, cumul antérieur repris de la situation
  précédente, avancement, dépassement du montant actualisé ;
- retenue de garantie lue dans le marché, acomptes enregistrés et déduits ;
- doublons et chevauchements (entre pièces, et entre lots quand une prestation relève de deux lots).

Vocabulaire : un écart est toujours « à examiner ». Rien n'est qualifié d'irrégulier : une prestation absente du
marché peut avoir fait l'objet d'un ordre de service ou d'un accord écrit qui n'a pas été transmis. Aucun montant n'est
inventé : une valeur absente de la pièce est dite absente.
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

from ai.document_analysis.numbers import parse_number

from . import lexique as L

CENT = Decimal("0.01")
TOLERANCE_EUR = Decimal("0.05")       # écart de calcul toléré (arrondis de la pièce)
TOLERANCE_PU = Decimal("0.005")       # prix unitaire facturé supérieur de plus de 0,5 % à celui du contrat
ECART_CHEVAUCHEMENT = 0.10            # deux lots dont les scores de classement diffèrent de moins de 0,10
SCORE_CHEVAUCHEMENT_MIN = 0.75
RESSEMBLANCE_MIN = 0.5                # libellés jugés « même prestation » (indice de Jaccard des mots)

CONTRATS = ("marche", "bon_commande")
AVENANTS = ("avenant", "travaux_supp")
FACTURES = ("facture", "situation", "acompte", "decompte")
NATURES = CONTRATS + AVENANTS + FACTURES + ("avoir",)
LIBELLES = {"marche": "Marché", "bon_commande": "Bon de commande", "avenant": "Avenant", "travaux_supp": "Travaux supplémentaires",
            "facture": "Facture", "situation": "Situation de travaux", "acompte": "Acompte", "decompte": "Décompte",
            "avoir": "Avoir"}
NIVEAUX = {"haute": 0, "moyenne": 1, "info": 2}


# --------------------------------------------------------------------------- utilitaires
def D(v) -> Decimal | None:
    if v is None or v == "":
        return None
    try:
        return v if isinstance(v, Decimal) else Decimal(str(v))
    except Exception:  # noqa: BLE001 - valeur illisible : traitée comme absente
        return None


def money(v) -> Decimal:
    return (D(v) or Decimal("0")).quantize(CENT, rounding=ROUND_HALF_UP)


def fr(v) -> str:
    """1 234,56 €"""
    return f"{money(v):,.2f}".replace(",", "\u202f").replace(".", ",") + " €"


def _num(v) -> str:
    d = D(v)
    if d is None:
        return "—"
    s = f"{d.normalize():f}" if d == d.to_integral() else f"{d:.3f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


def _minuscule(s: str) -> str:
    return s[:1].lower() + s[1:]


def _pct(v) -> str:
    """Nombre à une décimale au plus, virgule décimale : 5,9 ; 0,99 pour un indice."""
    d = D(v) or Decimal("0")
    q = Decimal("0.01") if abs(d) < 1 else Decimal("0.1")
    return _num(d.quantize(q, rounding=ROUND_HALF_UP))


def alerte(code: str, niveau: str, message: str, *, lignes=None, valeurs=None, action: str | None = None,
           source: dict | None = None, pieces=None) -> dict:
    return {"code": code, "niveau": niveau, "message": message, "lignes": list(lignes or []), "valeurs": valeurs or {},
            "action": action, "source": source, "pieces": list(pieces or [])}


def trier(alertes: list[dict]) -> list[dict]:
    return sorted(alertes, key=lambda a: NIVEAUX.get(a["niveau"], 3))


_MOTS_VIDES = {"de", "du", "des", "la", "le", "les", "et", "en", "a", "au", "aux", "sur", "pour", "avec", "par", "un", "une",
               "y", "compris", "ou", "l", "d"}


def mots(s: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", L.norm(s)) if len(w) > 1 and w not in _MOTS_VIDES}


def ressemblance(a: str, b: str) -> float:
    """Indice de Jaccard des mots ; quand deux mots au moins sont communs, le recouvrement du libellé le plus court compte
    aussi (×0,8) : « Salles d'eau complètes – 2 logements » et « Salles d'eau complètes (receveur, paroi, lavabo, WC) »
    désignent la même prestation."""
    x, y = mots(a), mots(b)
    if not x or not y:
        return 0.0
    inter = len(x & y)
    jac = inter / len(x | y)
    return max(jac, 0.8 * inter / min(len(x), len(y))) if inter >= 2 else jac


def ligne_globale(ln: dict) -> bool:
    """Ligne d'avancement global d'une situation (« Avancement cumulé 70 % du marché ») : pas de détail par poste."""
    n = L.norm(ln.get("designation") or "")
    return bool(re.search(r"\bavancement\b|\bsituation\b|\bacompte\b|\b\d+(,\d+)? ?% du (marche|montant)", n))


# --------------------------------------------------------------------------- mentions de la pièce
_MONTANT = r"(-?\d[\d\s\u202f.]*(?:,\d+)?)\s*(?:€|eur)?"
_MENTIONS = [
    ("montant_cumule", rf"montant cumule[^:]*:\s*{_MONTANT}"),
    ("cumul_anterieur", rf"cumul anterieur[^:]*:\s*{_MONTANT}"),
    ("montant_situation", rf"montant de la situation[^:]*:\s*{_MONTANT}"),
    ("retenue_garantie_pct", r"retenue de garantie[^:%\d]*:?\s*(\d+(?:,\d+)?)\s*%"),
    ("retenue_montant", rf"retenue de garantie[^:]*:\s*{_MONTANT}(?!\s*%)"),
    ("acompte_deduit", rf"(?:deduction|a deduire|deduit|deduits)[^:]*acomptes?[^:]*:\s*{_MONTANT}|acomptes? (?:verses?|deduits?|anterieurs?)[^:]*:\s*{_MONTANT}"),
    ("net_a_payer", rf"net a payer[^:]*:\s*{_MONTANT}"),
    ("avancement_pct", r"avancement cumule\s*(\d+(?:,\d+)?)\s*%"),
]


def lire_mentions(pages: list[dict]) -> dict:
    """pages : [{"number", "text"}]. Rend {clé: {"valeur", "page", "texte"}} pour les mentions financières trouvées ;
    une mention absente n'est pas rendue (jamais devinée)."""
    out: dict = {}
    for p in pages:
        for raw in (p.get("text") or "").splitlines():
            line = raw.strip()
            f = re.sub(r"\s+", " ", _fold(line))
            for key, rx in _MENTIONS:
                if key in out:
                    continue
                m = re.search(rx, f)
                if not m:
                    continue
                g = next((x for x in m.groups() if x), None)
                val = parse_number(g) if g else None
                if val is None:
                    continue
                out[key] = {"valeur": str(val), "page": p.get("number"), "texte": line[:300]}
            t = _fold(line)
            if "numero" not in out:
                m = re.search(r"situation de travaux n[°o]\s*(\d+)", t)
                if m:
                    out["numero"] = {"valeur": m.group(1), "page": p.get("number"), "texte": line[:300]}
            if "avenant_numero" not in out:
                m = re.search(r"\bavenant n[°o]\s*(\d+)", t)
                if m:
                    out["avenant_numero"] = {"valeur": m.group(1), "page": p.get("number"), "texte": line[:300]}
            if "marche_reference" not in out:
                m = re.search(r"\bau marche\s+(?:n[°o]\s*)?([a-z0-9][a-z0-9\-/]{2,})", t)
                if m:
                    out["marche_reference"] = {"valeur": _upper_ref(line, m.group(1)), "page": p.get("number"), "texte": line[:300]}
            if "reference_titre" not in out:
                m = re.search(r"\b(?:facture|avoir|marche de travaux|acte d'engagement|bon de commande|decompte)\b.*?n[°o]\s*([a-z0-9][a-z0-9\-/]{2,})", t)
                if m:
                    out["reference_titre"] = {"valeur": _upper_ref(line, m.group(1)), "page": p.get("number"), "texte": line[:300]}
            if "offre_reference" not in out:
                m = re.search(r"offre de reference\s*:\s*(?:devis\s*)?([a-z0-9][a-z0-9\-/]{2,})", t)
                if m:
                    out["offre_reference"] = {"valeur": _upper_ref(line, m.group(1)), "page": p.get("number"), "texte": line[:300]}
    return out


def _fold(s: str) -> str:
    from ai.document_analysis.numbers import fold

    return fold(s).replace("\u202f", " ").replace("\xa0", " ")


def _upper_ref(line: str, folded: str) -> str:
    """Rend la référence telle qu'écrite (casse d'origine) quand on la retrouve dans la ligne."""
    m = re.search(re.escape(folded), line, flags=re.I)
    return (m.group(0) if m else folded.upper()).rstrip(".,;")


def mention(mentions: dict, key: str) -> Decimal | None:
    v = (mentions or {}).get(key)
    return D(v["valeur"]) if v else None


# --------------------------------------------------------------------------- calculs de la pièce
def controler_calculs(lignes: list[dict], declared: dict) -> list[dict]:
    """lignes : [{position, designation, quantity, unit_price, total_ht, vat_rate, page}] ; declared : {ht, tva, ttc}."""
    out = []
    somme = Decimal("0")
    tva_par_taux: dict[Decimal, Decimal] = {}
    for ln in lignes:
        q, pu, tot = D(ln.get("quantity")), D(ln.get("unit_price")), D(ln.get("total_ht"))
        if q is not None and pu is not None and tot is not None:
            attendu = money(q * pu)
            if abs(attendu - money(tot)) > TOLERANCE_EUR:
                out.append(alerte("calcul_ligne", "haute",
                                  f"Ligne {ln.get('code') or ln['position']} « {ln.get('designation')} » : {_num(q)} × {fr(pu)} = "
                                  f"{fr(attendu)}, la pièce indique {fr(tot)} (écart {fr(money(tot) - attendu)}). À examiner.",
                                  lignes=[ln["position"]], valeurs={"attendu": str(attendu), "ecrit": str(money(tot))},
                                  action="Demander à l'entreprise de corriger la ligne ou de justifier le montant.",
                                  source={"page": ln.get("page")}))
        if tot is not None:
            somme += money(tot)
            taux = D(ln.get("vat_rate"))
            if taux is not None:
                tva_par_taux[taux] = tva_par_taux.get(taux, Decimal("0")) + money(tot)
    ht, tva, ttc = D(declared.get("ht")), D(declared.get("tva")), D(declared.get("ttc"))
    if ht is not None and lignes and any(D(ln.get("total_ht")) is not None for ln in lignes) and abs(money(ht) - somme) > TOLERANCE_EUR:
        out.append(alerte("total_ht", "haute", f"Total HT indiqué {fr(ht)} ≠ somme des lignes {fr(somme)} (écart "
                                               f"{fr(money(ht) - somme)}). À examiner.",
                          valeurs={"attendu": str(somme), "ecrit": str(money(ht))},
                          action="Vérifier les lignes lues (une ligne peut manquer à la lecture) et le total de la pièce."))
    base = money(ht) if ht is not None else somme
    if tva is not None and tva_par_taux and base:
        tva_calc = sum((money(m * t / 100) for t, m in tva_par_taux.items()), Decimal("0"))
        if ht is not None and abs(money(ht) - somme) > TOLERANCE_EUR and len(tva_par_taux) == 1:
            tva_calc = money(money(ht) * next(iter(tva_par_taux)) / 100)
        if abs(tva_calc - money(tva)) > TOLERANCE_EUR:
            taux_txt = ", ".join(f"{_num(t)} %" for t in sorted(tva_par_taux))
            out.append(alerte("tva", "haute", f"TVA indiquée {fr(tva)} ; au taux de la pièce ({taux_txt}), elle serait de "
                                              f"{fr(tva_calc)} (écart {fr(money(tva) - tva_calc)}). À examiner.",
                              valeurs={"attendu": str(tva_calc), "ecrit": str(money(tva))},
                              action="Vérifier le taux applicable aux travaux et le montant de TVA."))
    if ht is not None and tva is not None and ttc is not None and abs(money(ht) + money(tva) - money(ttc)) > TOLERANCE_EUR:
        out.append(alerte("ttc", "haute", f"TTC indiqué {fr(ttc)} ≠ HT + TVA = {fr(money(ht) + money(tva))}. À examiner.",
                          valeurs={"attendu": str(money(ht) + money(tva)), "ecrit": str(money(ttc))}))
    return out


# --------------------------------------------------------------------------- ventilation par lot
def sans_lot_confirme(ln: dict) -> bool:
    """Ligne qu'une personne a déclarée hors de tout lot (action « rejeter » de la file « À valider »)."""
    return not ln.get("lot_id") and (ln.get("classification") or {}).get("statut") == "rejetee"


def ventiler(lignes: list[dict], lots: dict | None = None) -> dict:
    """Répartit les lignes par lot (lot_id de chaque ligne). Une ligne sans lot reste « non ventilée » : la pièce ne
    peut pas être enregistrée tant qu'une personne ne l'a pas rattachée. Rend aussi la répartition par taux de TVA.

    Audit de mission B39 : une ligne qu'une personne a déclarée « sans lot » (rejetée) a été examinée ; elle n'est plus
    « non ventilée » (ce qui bloquait l'enregistrement sans issue) mais forme la part « sans_lot », enregistrée à part,
    sans lot : son montant n'est ni perdu ni affecté à un lot."""
    lots = lots or {}
    par: dict[str | None, dict] = {}
    for ln in lignes:
        lid = ln.get("lot_id") or ("__sans_lot__" if sans_lot_confirme(ln) else None)
        b = par.setdefault(lid, {"lot_id": None if lid == "__sans_lot__" else lid, "lot": _lotname(lots, lid),
                                 "ht": Decimal("0"), "tva": Decimal("0"), "lignes": [], "taux": {}, "sans_montant": []})
        b["lignes"].append(ln["position"])
        tot = D(ln.get("total_ht"))
        if tot is None:
            b["sans_montant"].append(ln["position"])
            continue
        b["ht"] += money(tot)
        taux = D(ln.get("vat_rate"))
        if taux is not None:
            b["taux"][str(taux)] = str(money(money(b["taux"].get(str(taux))) + money(tot)))
            b["tva"] += money(money(tot) * taux / 100)
    parts = {}
    for lid, b in par.items():
        b["ht"], b["tva"] = money(b["ht"]), money(b["tva"])
        b["ttc"] = money(b["ht"] + b["tva"])
        parts[lid] = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in b.items()}
    lotted = sorted([p for k, p in parts.items() if k and k != "__sans_lot__"], key=lambda p: (p["lot"] or "~"))
    non, sans = parts.get(None), parts.get("__sans_lot__")
    return {"par_lot": lotted, "non_ventile": non, "sans_lot": sans, "complete": non is None and bool(lotted or sans),
            "multi_lots": len(lotted) > 1, "nombre_lots": len(lotted)}


def _lotname(lots: dict, lid) -> str | None:
    if not lid:
        return None
    lot = lots.get(lid)
    if not lot:
        return None
    return f"Lot {lot['code']} {lot['name']}" if isinstance(lot, dict) else str(lot)


# --------------------------------------------------------------------------- rapprochement avec les pièces contractuelles
def rapprocher(lignes: list[dict], contrat: list[dict]) -> list[dict]:
    """contrat : lignes du marché, des avenants (ou, à défaut, du devis) de l'entreprise :
    [{piece_id, piece, kind, code, designation, unit, quantity, unit_price, total_ht, lot_id}].
    Rend, pour chaque ligne de la pièce, la ligne contractuelle correspondante (ou None) et la façon dont elle a été
    retrouvée : même code et libellé voisin, ou libellé voisin seul."""
    out = []
    for ln in lignes:
        if ligne_globale(ln):
            out.append({"position": ln["position"], "globale": True, "correspondance": None, "score": None, "methode": None})
            continue
        best, best_s, how = None, 0.0, None
        for c in contrat:
            s = ressemblance(ln.get("designation") or "", c.get("designation") or "")
            same_code = bool(ln.get("code") and c.get("code") and str(ln["code"]).strip().lower() == str(c["code"]).strip().lower())
            if same_code and s >= 0.3:
                s, h = max(s, 0.99), "code"
            else:
                h = "libelle"
            if s > best_s:
                best, best_s, how = c, s, h
        ok = best is not None and (how == "code" or best_s >= RESSEMBLANCE_MIN)
        out.append({"position": ln["position"], "globale": False, "correspondance": best if ok else None,
                    "score": round(best_s, 3) if ok else None, "methode": how if ok else None})
    return out


def controler_contrat(lignes: list[dict], rapprochement: list[dict], *, base: str, deja: dict | None = None) -> list[dict]:
    """base : « marche » (marché et avenants enregistrés) ou « devis » (aucun marché : comparaison indicative avec le devis
    de l'entreprise). deja : quantité déjà facturée par ligne contractuelle, {clé: Decimal}, sur les autres pièces."""
    deja = deja or {}
    par_pos = {r["position"]: r for r in rapprochement}
    out = []
    ref_txt = "du marché et des avenants enregistrés" if base == "marche" else "du devis de l'entreprise (aucun marché enregistré)"
    niveau = "moyenne" if base == "marche" else "info"
    for ln in lignes:
        r = par_pos.get(ln["position"]) or {}
        if r.get("globale"):
            continue
        c = r.get("correspondance")
        label = f"Ligne {ln.get('code') or ln['position']} « {ln.get('designation')} »"
        if c is None:
            if D(ln.get("total_ht")) in (None, Decimal("0")):
                continue
            out.append(alerte("hors_pieces_contractuelles", niveau,
                              f"{label} ({fr(ln.get('total_ht'))} HT) : prestation absente {ref_txt}. À examiner.",
                              lignes=[ln["position"]], source={"page": ln.get("page")},
                              action="Rechercher un ordre de service, un avenant ou un accord écrit avant toute conclusion ; "
                                     "à défaut, demander à l'entreprise sur quelle pièce repose cette prestation."))
            continue
        pu, cpu = D(ln.get("unit_price")), D(c.get("unit_price"))
        if pu is not None and cpu and pu > cpu * (1 + TOLERANCE_PU):
            out.append(alerte("prix_superieur", niveau,
                              f"{label} : prix unitaire facturé {fr(pu)} supérieur à celui {('du ' + c['piece']) if c.get('piece') else ref_txt} "
                              f"({fr(cpu)}, ligne {c.get('code') or '—'}), soit +{_pct((pu / cpu - 1) * 100)} %. À examiner.",
                              lignes=[ln["position"]], valeurs={"facture": str(pu), "contrat": str(cpu)},
                              source={"page": ln.get("page")},
                              action="Demander la justification du prix (révision prévue au marché, avenant) ou sa correction."))
        q, cq = D(ln.get("quantity")), D(c.get("quantity"))
        if q is not None and cq is not None and (c.get("unit") or "").lower() not in ("ft", "ens"):
            cumul = q + (deja.get(cle_contrat(c)) or Decimal("0"))
            if cumul > cq + Decimal("0.001"):
                prev = deja.get(cle_contrat(c)) or Decimal("0")
                out.append(alerte("quantite_depassee", niveau,
                                  f"{label} : quantité facturée cumulée {_num(cumul)} {ln.get('unit') or ''}"
                                  f"{(' (dont ' + _num(prev) + ' sur des pièces antérieures)') if prev else ''} supérieure à la "
                                  f"quantité {('du ' + c['piece']) if c.get('piece') else ref_txt} ({_num(cq)}). À examiner.",
                                  lignes=[ln["position"]], valeurs={"cumul": str(cumul), "contrat": str(cq)},
                                  source={"page": ln.get("page")},
                                  action="Vérifier le métré réalisé (attachement contradictoire) et l'existence d'un avenant."))
    return out


def cle_contrat(c: dict) -> str:
    return f"{c.get('piece_id')}#{(c.get('code') or '').strip().lower()}#{L.norm(c.get('designation') or '')[:80]}"


# --------------------------------------------------------------------------- situations
def controler_situation(sit: dict, precedentes: list[dict], actualise_ht: Decimal | None) -> list[dict]:
    """sit / precedentes : {id, numero, label, mentions, ht}. precedentes : situations antérieures de la même entreprise
    pour le même marché, déjà lues, triées par numéro."""
    out = []
    m = sit.get("mentions") or {}
    cumul, ant, montant = mention(m, "montant_cumule"), mention(m, "cumul_anterieur"), mention(m, "montant_situation")
    page = lambda k: (m.get(k) or {}).get("page")  # noqa: E731
    label = sit.get("label") or "Situation"
    if montant is None:
        montant = D(sit.get("ht"))
    if cumul is not None and ant is not None and montant is not None and abs(money(cumul - ant) - money(montant)) > TOLERANCE_EUR:
        out.append(alerte("situation_soustraction", "haute",
                          f"{label} : montant cumulé {fr(cumul)} − cumul antérieur {fr(ant)} = {fr(cumul - ant)}, la situation "
                          f"demande {fr(montant)}. À examiner.", source={"page": page("montant_situation")},
                          valeurs={"attendu": str(money(cumul - ant)), "ecrit": str(money(montant))}))
    prev = None
    nums = [p.get("numero") for p in precedentes if p.get("numero") is not None]
    if sit.get("numero") is not None and sit["numero"] in nums:
        out.append(alerte("situation_numero", "haute", f"{label} : une autre situation porte déjà le n° {sit['numero']}. À examiner.",
                          pieces=[p["id"] for p in precedentes if p.get("numero") == sit["numero"]]))
    anter = [p for p in precedentes if p.get("numero") is not None and sit.get("numero") is not None and p["numero"] < sit["numero"]]
    if anter:
        prev = anter[-1]
    if ant is not None:
        if prev is not None:
            prev_cumul = mention(prev.get("mentions") or {}, "montant_cumule")
            if prev_cumul is None:
                prev_cumul = sum((money(D(p.get("ht"))) for p in anter), Decimal("0"))
            if abs(money(ant) - money(prev_cumul)) > TOLERANCE_EUR:
                ecart = money(ant) - money(prev_cumul)
                out.append(alerte("situation_cumul_anterieur", "haute",
                                  f"{label} : cumul antérieur repris {fr(ant)}, {'inférieur' if ecart < 0 else 'supérieur'} de "
                                  f"{fr(abs(ecart))} au montant cumulé de la {_minuscule(prev.get('label') or 'situation précédente')} "
                                  f"({fr(prev_cumul)}). Le montant demandé en est {'majoré' if ecart < 0 else 'minoré'} d'autant. "
                                  "À examiner.",
                                  source={"page": page("cumul_anterieur")}, pieces=[prev["id"]],
                                  valeurs={"attendu": str(money(prev_cumul)), "ecrit": str(money(ant)), "ecart": str(ecart)},
                                  action="Demander une situation rectificative reprenant le cumul antérieur exact."))
        elif sit.get("numero") not in (None, 1) and not anter:
            out.append(alerte("situation_precedente_absente", "info",
                              f"{label} : les situations antérieures n'ont pas été transmises ; le cumul antérieur repris ({fr(ant)}) "
                              "n'a pas pu être vérifié.", source={"page": page("cumul_anterieur")}))
    if cumul is not None and actualise_ht:
        if cumul > actualise_ht + TOLERANCE_EUR:
            out.append(alerte("situation_depassement", "haute",
                              f"{label} : montant cumulé {fr(cumul)} supérieur au montant actualisé du marché {fr(actualise_ht)} "
                              f"(dépassement {fr(cumul - actualise_ht)}). À examiner.", source={"page": page("montant_cumule")},
                              action="Vérifier l'existence d'un avenant non transmis."))
        pct = mention(m, "avancement_pct")
        if pct is not None:
            attendu = money(actualise_ht * pct / 100)
            if abs(attendu - money(cumul)) > max(TOLERANCE_EUR, money(actualise_ht) * Decimal("0.001")):
                out.append(alerte("situation_avancement", "moyenne",
                                  f"{label} : avancement déclaré {_num(pct)} % du montant actualisé {fr(actualise_ht)} = {fr(attendu)}, "
                                  f"le montant cumulé indiqué est {fr(cumul)}. À examiner.",
                                  valeurs={"attendu": str(attendu), "ecrit": str(money(cumul))}))
    return out


def retenue(piece: dict, taux: Decimal | None, source: dict | None) -> list[dict]:
    """Retenue de garantie prévue au marché (taux lu dans le marché, avec sa page) : montant attendu pour la pièce."""
    if taux is None or piece.get("kind") not in ("situation", "facture", "decompte"):
        return []
    m = piece.get("mentions") or {}
    base = mention(m, "montant_situation") or D(piece.get("ht"))
    if base is None:
        return []
    attendu = money(base * taux / 100)
    ecrit = mention(m, "retenue_montant")
    src = f"le marché ({source.get('piece')}, page {source.get('page')})" if source else "le marché"
    if ecrit is None:
        return [alerte("retenue_non_mentionnee", "info",
                       f"{src[:1].upper() + src[1:]} prévoit une retenue de garantie de {_num(taux)} % ; la pièce ne la mentionne pas. "
                       f"Montant à retenir au paiement : {_num(taux)} % × {fr(base)} HT = {fr(attendu)} (assiette HT retenue ici ; "
                       "l'assiette contractuelle est à confirmer dans le marché).",
                       valeurs={"taux": str(taux), "base": str(money(base)), "attendu": str(attendu)}, source=source,
                       action="Appliquer la retenue au paiement, ou vérifier si une caution bancaire la remplace.")]
    if abs(money(ecrit) - attendu) > TOLERANCE_EUR:
        return [alerte("retenue_ecart", "moyenne",
                       f"Retenue de garantie indiquée {fr(ecrit)} ; {_num(taux)} % × {fr(base)} = {fr(attendu)}. À examiner.",
                       valeurs={"attendu": str(attendu), "ecrit": str(money(ecrit))}, source=source)]
    return []


def acomptes(piece: dict, acomptes_ht: Decimal) -> list[dict]:
    """Acomptes enregistrés sur le même marché : une facture de solde ou un décompte doit les déduire."""
    m = piece.get("mentions") or {}
    deduit = mention(m, "acompte_deduit")
    if not acomptes_ht or piece.get("kind") not in ("facture", "decompte"):
        return []
    if deduit is None:
        return [alerte("acompte_non_deduit", "moyenne",
                       f"Des acomptes de {fr(acomptes_ht)} HT sont enregistrés sur ce marché ; la pièce n'en mentionne pas la déduction. "
                       "À examiner.", valeurs={"acomptes": str(money(acomptes_ht))},
                       action="Vérifier que l'acompte n'est pas réclamé une seconde fois.")]
    if abs(money(deduit) - money(acomptes_ht)) > TOLERANCE_EUR:
        return [alerte("acompte_ecart", "moyenne", f"Acomptes déduits {fr(deduit)} ; acomptes enregistrés {fr(acomptes_ht)}. À examiner.",
                       valeurs={"attendu": str(money(acomptes_ht)), "ecrit": str(money(deduit))})]
    return []


# --------------------------------------------------------------------------- doublons et chevauchements
def _ref(s: str | None) -> str:
    return re.sub(r"[^0-9a-z]", "", (s or "").lower())


def doublons(piece: dict, autres: list[dict]) -> list[dict]:
    """piece / autres : {id, kind, company_id, reference, date, ttc, sha256, label, document_id}. Même fichier, ou même
    émetteur avec la même référence, ou même émetteur, même date et même montant TTC."""
    out = []
    for o in autres:
        if o["id"] == piece["id"]:
            continue
        motif = None
        if piece.get("sha256") and piece.get("sha256") == o.get("sha256"):
            motif = "même fichier"
        elif piece.get("company_id") and piece.get("company_id") == o.get("company_id") and piece.get("kind") == o.get("kind"):
            if _ref(piece.get("reference")) and _ref(piece.get("reference")) == _ref(o.get("reference")):
                motif = "même émetteur, même référence"
            elif (piece.get("date") and piece.get("date") == o.get("date") and D(piece.get("ttc")) is not None
                  and D(o.get("ttc")) is not None and money(piece["ttc"]) == money(o["ttc"])):
                motif = "même émetteur, même date, même montant TTC"
        if motif:
            out.append(alerte("doublon", "haute", f"Doublon probable de « {o.get('label')} » ({motif}). À examiner avant tout "
                                                  "enregistrement : une même pièce ne doit être comptée qu'une fois.",
                              pieces=[o["id"]], valeurs={"motif": motif},
                              action="Écarter la pièce si c'est un second envoi (scan, courriel) de la même facture."))
    return out


def chevauchements(lignes: list[dict], autres_lignes: list[dict], lots: dict | None = None) -> list[dict]:
    """Deux formes de chevauchement, toutes deux « à examiner » :
    - entre lots : la ligne relève presque autant d'un autre lot (deux scores de classement à moins de 0,10 l'un de
      l'autre) : son périmètre est partagé, il faut confirmer le lot qui la porte ;
    - entre pièces : la même prestation (même libellé, même quantité, même montant) figure déjà sur une autre pièce du
      même émetteur (autres_lignes : {piece_id, piece, company_id, designation, quantity, total_ht})."""
    lots = lots or {}
    out = []
    for ln in lignes:
        cands = ((ln.get("classification") or {}).get("candidats") or [])
        if len(cands) >= 2:
            a, b = cands[0], cands[1]
            sa, sb = float(a.get("score") or 0), float(b.get("score") or 0)
            if sb >= SCORE_CHEVAUCHEMENT_MIN and sa - sb < ECART_CHEVAUCHEMENT:
                la = _lotname(lots, a.get("lot_id")) or f"lot {a.get('code')}"
                lb = _lotname(lots, b.get("lot_id")) or f"lot {b.get('code')}"
                out.append(alerte("chevauchement_lots", "moyenne",
                                  f"Ligne {ln.get('code') or ln['position']} « {ln.get('designation')} » : prestation à la frontière du "
                                  f"{la} (indice {_pct(sa)}) et du {lb} (indice {_pct(sb)}). Confirmer le lot qui la porte, pour qu'elle ne soit "
                                  "comptée ni deux fois ni dans le mauvais marché. À examiner.",
                                  lignes=[ln["position"]], valeurs={"lots": [a.get("lot_id"), b.get("lot_id")]},
                                  source={"page": ln.get("page")}))
        for o in autres_lignes:
            if (o.get("company_id") and o.get("company_id") == ln.get("company_id")
                    and L.norm(o.get("designation") or "") == L.norm(ln.get("designation") or "")
                    and D(o.get("quantity")) == D(ln.get("quantity")) and money(o.get("total_ht")) == money(ln.get("total_ht"))
                    and D(ln.get("total_ht"))):
                out.append(alerte("chevauchement_pieces", "haute",
                                  f"Ligne {ln.get('code') or ln['position']} « {ln.get('designation')} » ({fr(ln.get('total_ht'))} HT) : "
                                  f"déjà présente sur « {o.get('piece')} ». À examiner.",
                                  lignes=[ln["position"]], pieces=[o.get("piece_id")], source={"page": ln.get("page")}))
                break
    return out


# --------------------------------------------------------------------------- chaîne du lot, ligne par ligne
def chaine(*, offre: dict | None, marche: dict | None, avenants: list[dict], facturees: list[dict], avoirs: list[dict]) -> dict:
    """Chaîne devis → offre retenue → marché → avenants → situations → factures → solde.
    Chaque pièce : {id, label, kind, ht, lignes: [...], mentions}. Rend les postes (lignes du marché, puis des avenants,
    puis lignes facturées hors contrat) avec, pour chacun : offre, marché, avenants, facturé, reste ; et les totaux.
    Une situation à l'avancement global n'est pas détaillée par poste : elle entre dans les totaux, et c'est dit."""
    postes: list[dict] = []
    index: list[tuple[dict, dict]] = []

    def poste(src: dict, piece: dict, etape: str) -> dict:
        p = {"code": src.get("code"), "designation": src.get("designation"), "unit": src.get("unit"),
             "offre": None, "marche": None, "avenants": Decimal("0"), "avenants_qte": Decimal("0"),
             "facture_qte": Decimal("0"), "facture_ht": Decimal("0"), "pieces": [], "origine": etape}
        postes.append(p)
        index.append((p, src))
        return p

    def trouver(ln: dict) -> dict | None:
        best, bs = None, 0.0
        for p, src in index:
            s = ressemblance(ln.get("designation") or "", src.get("designation") or "")
            if ln.get("code") and src.get("code") and str(ln["code"]).lower() == str(src["code"]).lower() and s >= 0.3:
                s = 0.99
            if s > bs:
                best, bs = p, s
        return best if bs >= RESSEMBLANCE_MIN else None

    if marche:
        for ln in marche.get("lignes") or []:
            p = poste(ln, marche, "marche")
            p["marche"] = {"quantity": ln.get("quantity"), "unit_price": ln.get("unit_price"), "total_ht": str(money(ln.get("total_ht")))}
    if offre:
        for ln in offre.get("lignes") or []:
            p = trouver(ln) if marche else None
            if p is None:
                p = poste(ln, offre, "offre")
            p["offre"] = {"quantity": ln.get("quantity"), "unit_price": ln.get("unit_price"), "total_ht": str(money(ln.get("total_ht")))}
    for av in avenants:
        for ln in av.get("lignes") or []:
            p = trouver(ln) or poste(ln, av, "avenant")
            p["avenants"] += money(ln.get("total_ht"))
            p["avenants_qte"] += D(ln.get("quantity")) or Decimal("0")
            p["pieces"].append(av.get("label"))
    globales = Decimal("0")
    hors = Decimal("0")
    for f in facturees:
        for ln in f.get("lignes") or []:
            if ligne_globale(ln):
                continue
            p = trouver(ln)
            if p is None:
                p = poste(ln, f, "hors_contrat")
                hors += money(ln.get("total_ht"))
            p["facture_qte"] += D(ln.get("quantity")) or Decimal("0")
            p["facture_ht"] += money(ln.get("total_ht"))
            p["pieces"].append(f.get("label"))
        if any(ligne_globale(ln) for ln in f.get("lignes") or []) or not f.get("lignes"):
            globales += money(f.get("ht"))
    rows = []
    for p in postes:
        base = money((p["marche"] or {}).get("total_ht")) if p["marche"] else Decimal("0")
        actualise = base + p["avenants"]
        rows.append({**p, "avenants": str(p["avenants"]), "avenants_qte": str(p["avenants_qte"]),
                     "facture_qte": str(p["facture_qte"]), "facture_ht": str(p["facture_ht"]),
                     "actualise_ht": str(actualise), "reste_ht": str(actualise - p["facture_ht"]) if p["origine"] != "hors_contrat" else None})
    marche_ht = money(marche.get("ht")) if marche else None
    avenants_ht = sum((money(a.get("ht")) for a in avenants), Decimal("0"))
    actualise_ht = (marche_ht + avenants_ht) if marche_ht is not None else None
    facture_ht = sum((money(f.get("ht")) for f in facturees), Decimal("0"))
    avoirs_ht = sum((abs(money(a.get("ht"))) for a in avoirs), Decimal("0"))
    net = facture_ht - avoirs_ht
    situations = [f for f in facturees if f.get("kind") == "situation"]
    dernier_cumul = None
    for s in sorted(situations, key=lambda x: (x.get("numero") or 0)):
        c = mention(s.get("mentions") or {}, "montant_cumule")
        if c is not None:
            dernier_cumul = c
    notes = []
    if globales:
        notes.append(f"{fr(globales)} HT sont demandés par des situations à l'avancement global : ils ne sont pas détaillés par poste.")
    if dernier_cumul is not None and situations:
        somme_sit = sum((money(s.get("ht")) for s in situations), Decimal("0"))
        if abs(somme_sit - money(dernier_cumul)) > TOLERANCE_EUR:
            notes.append(f"La somme des situations demandées ({fr(somme_sit)}) diffère du dernier montant cumulé déclaré "
                         f"({fr(dernier_cumul)}) de {fr(somme_sit - money(dernier_cumul))} : à examiner.")
    etapes = [
        {"etape": "offre", "libelle": "Offre retenue", "pieces": [offre["label"]] if offre else [], "ht": str(money(offre.get("ht"))) if offre else None},
        {"etape": "marche", "libelle": "Marché", "pieces": [marche["label"]] if marche else [], "ht": str(marche_ht) if marche_ht is not None else None},
        {"etape": "avenants", "libelle": "Avenants", "pieces": [a["label"] for a in avenants], "ht": str(avenants_ht)},
        {"etape": "situations", "libelle": "Situations", "pieces": [s["label"] for s in situations],
         "ht": str(sum((money(s.get("ht")) for s in situations), Decimal("0")))},
        {"etape": "factures", "libelle": "Factures, acomptes, décomptes", "pieces": [f["label"] for f in facturees if f.get("kind") != "situation"],
         "ht": str(sum((money(f.get("ht")) for f in facturees if f.get("kind") != "situation"), Decimal("0")))},
        {"etape": "avoirs", "libelle": "Avoirs", "pieces": [a["label"] for a in avoirs], "ht": str(avoirs_ht)},
    ]
    totaux = {"offre_ht": str(money(offre.get("ht"))) if offre else None, "marche_ht": str(marche_ht) if marche_ht is not None else None,
              "avenants_ht": str(avenants_ht), "actualise_ht": str(actualise_ht) if actualise_ht is not None else None,
              "demande_ht": str(facture_ht), "avoirs_ht": str(avoirs_ht), "net_demande_ht": str(net), "hors_contrat_ht": str(hors),
              # le solde et l'avancement portent sur le marché : une prestation facturée hors pièces contractuelles n'en consomme rien
              "solde_ht": str(actualise_ht - (net - hors)) if actualise_ht is not None else None,
              "avancement_pct": float(round((net - hors) / actualise_ht * 100, 1)) if actualise_ht else None}
    if hors and marche is not None:
        notes.append(f"{fr(hors)} HT sont demandés pour des prestations absentes du marché et des avenants enregistrés : "
                     "ils ne sont pas déduits du solde du marché. À examiner (ordre de service, avenant à venir, erreur de lot).")
    if marche is None:
        notes.append("Aucun marché enregistré pour ce lot et cette entreprise : le solde ne peut pas être calculé.")
    return {"postes": rows, "etapes": etapes, "totaux": totaux, "notes": notes}
