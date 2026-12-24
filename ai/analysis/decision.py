"""Vue de décision d'un lot (phase 3) : comparabilité, CCTP, métrés, cinq lectures et décision proposée.

``analyser`` assemble, à partir d'un résultat de ``comparator.compare`` :

1. un rapprochement complémentaire des lignes de même nature d'ouvrage que le comparateur n'a pas appariées (toujours
   signalé « présumé, à confirmer ») ;
2. la comparabilité technique de chaque poste (``technique.comparer_ligne``) et la conclusion du lot ;
3. la confrontation de chaque article du CCTP à chaque offre (``technique.confronter``) ;
4. le croisé des métrés, le recalage et les budgets plancher et probable (``metres``) ;
5. cinq lectures distinctes : moins-disant, plus conforme, plus complet, moins risqué, meilleur équilibre. Chacune
   nomme son entreprise, même si c'est la même qu'une autre lecture, avec son explication, sa confiance et ses limites.
   Le moins-disant n'est jamais présenté comme le mieux-disant ;
6. une décision **proposée** (Retenir, Retenir sous réserve, À départager) par des règles explicites et lisibles. La
   décision appartient à une personne : rien n'est validé ici ;
7. les demandes de précisions, regroupées par entreprise, avec la source de chaque question.

Tout est déterministe. L'IA n'intervient pas dans ce module.
"""
from __future__ import annotations

import copy
from decimal import Decimal

from ai.document_analysis.comparator import similarity, tokens
from ai.document_analysis.numbers import normalize_unit

from . import metres as M
from . import technique as T

VERSION = "phase3-1"
ECART_DEPARTAGE = 0.05          # « écart entre les deux premières offres < 5 % » : à départager
SEUIL_APPARIEMENT_PRESUME = 0.30
POIDS_EQUILIBRE = {"prix": 0.40, "conformite": 0.25, "completude": 0.20, "risque": 0.15}
CRITERES = {"prix": "prix recalé", "conformite": "conformité", "completude": "complétude", "risque": "risque"}
POINTS_RISQUE = {
    "anomalie_haute": 3, "erreur_ligne": 2, "totaux_incoherents": 2, "reserve": 1, "exclusion": 1, "prix_anormalement_bas": 2,
    "validite_courte": 1, "non_conformite_presumee": 3, "article_a_clarifier": 1, "ecart_quantite_isole": 1,
}
LIBELLES_RISQUE = {
    "anomalie_haute": "anomalie de gravité haute", "erreur_ligne": "erreur de calcul, de TVA ou doublon",
    "totaux_incoherents": "totaux incohérents", "reserve": "réserve", "exclusion": "exclusion",
    "prix_anormalement_bas": "prix anormalement bas", "validite_courte": "validité courte",
    "non_conformite_presumee": "non-conformité présumée", "article_a_clarifier": "article du CCTP à clarifier",
    "ecart_quantite_isole": "écart de quantité isolé",
}
SCORE_CCTP = {"conforme_apparent": 1.0, "equivalence_possible": 0.75, "a_clarifier": 0.5, "non_renseigne": 0.5,
              "proposition_non_retrouvee": 0.25, "non_conforme_presume": 0.0}
STATUTS = {"retenir": "Retenir", "retenir_sous_reserve": "Retenir sous réserve", "a_departager": "À départager"}
CONCLUSIONS = {
    "non_comparables_en_l_etat": "Offres non comparables en l'état : précisions demandées",
    "comparables_sous_reserve": "Offres comparables sous réserve des précisions demandées",
    "comparables": "Offres comparables",
    "insuffisant": "Comparaison impossible : moins de deux offres chiffrent des postes communs",
}


def _eur(v) -> str:
    if v is None:
        return "n.c."
    s = f"{float(v):,.2f}".replace(",", " ").replace(".", ",")
    return f"{s} €"


def _pct(v) -> str:
    return f"{v * 100:.1f} %".replace(".", ",")


# --------------------------------------------------------------------------- 1) rapprochement par nature d'ouvrage
def apparier_par_nature(result: dict) -> tuple[dict, list[dict]]:
    """Copie du résultat où une ligne « hors référence » d'une offre est rattachée au poste de même nature d'ouvrage que
    cette offre n'a pas chiffré. Le résultat d'origine n'est pas modifié ; chaque rattachement est listé, à confirmer."""
    res = copy.deepcopy(result)
    rows = res["rows"]
    refs = [r for r in rows if not r.get("extra")]
    presumes = []
    retirer = set()
    for ex in [r for r in rows if r.get("extra")]:
        owners = [q for q, c in ex["cells"].items() if c.get("status") in M.CHIFFREES and c.get("designation")]
        if not owners:
            continue
        # Phase 7 : une ligne hors référence chiffrée par plusieurs offres (libellés proches entre elles, mais différents
        # du poste de référence) est rattachée de la même façon, si aucune de ces offres n'a chiffré ce poste.
        def _score(r, cell):
            """Score de rattachement d'UNE ligne d'offre au poste ``r`` (None : unité incompatible)."""
            ru, cu = normalize_unit(r.get("unit")), normalize_unit(cell.get("unit"))
            if ru and cu and ru != cu:
                return None
            s = similarity(r["designation"], cell["designation"])
            fam_ex = T.famille_ouvrage(cell["designation"])
            same_fam = fam_ex != "generique" and T.famille_ouvrage(r["designation"]) == fam_ex
            commun = {w for w in tokens(r["designation"]) & tokens(cell["designation"]) if w.isalpha() and len(w) > 3}
            if same_fam and commun:
                s = max(s, 0.45)
            return s

        best, best_s = None, 0.0
        for r in refs:
            if any(r["cells"][q].get("status") != "non_renseigne" for q in owners):
                continue
            s = _score(r, ex["cells"][owners[0]])
            if s is not None and s > best_s:
                best, best_s = r, s
        if best is None or best_s < SEUIL_APPARIEMENT_PRESUME:
            continue
        # chaque offre est vérifiée pour sa propre ligne (unité, libellé) : seules celles qui passent sont rattachées
        passes = {q: _score(best, ex["cells"][q]) for q in owners}
        passes = {q: s for q, s in passes.items() if s is not None and s >= SEUIL_APPARIEMENT_PRESUME}
        if len(passes) == len(owners):
            retirer.add(ex["key"])
        for q, sq in passes.items():
            cq = ex["cells"][q]
            nc = dict(cq)
            nc["appariement_presume"] = True
            nc["note"] = "Rattachement présumé par nature d'ouvrage (libellés différents) : à confirmer."
            best["cells"][q] = nc
            if ex["key"] not in retirer:  # la ligne hors référence reste pour les autres offres, sans celle-ci
                ex["cells"][q] = {"status": "non_renseigne", "score": 0.0, "line_id": None, "amount": None, "unit_price": None,
                                  "quantity": None, "unit": None, "designation": None, "note": "Ligne rattachée à un poste de référence."}
            presumes.append({"row_key": best["key"], "designation_reference": best["designation"], "quote_id": q,
                             "line_id": cq.get("line_id"), "designation_offre": cq["designation"], "score": round(sq, 2),
                             "motif": "même nature d'ouvrage, mot significatif commun" if sq >= 0.45 else "libellés proches"})
    res["rows"] = [r for r in rows if r["key"] not in retirer]
    return res, presumes


# --------------------------------------------------------------------------- outils
def _lignes(quotes: list[dict]) -> dict[str, dict]:
    return {ln["id"]: ln for q in quotes for ln in q.get("lines", [])}


def _offres_de(row: dict, lignes: dict[str, dict]) -> list[dict]:
    out = []
    for qid, c in row["cells"].items():
        if c.get("status") not in M.CHIFFREES or not c.get("designation"):
            continue
        ln = lignes.get(c.get("line_id")) or {}
        out.append({"quote_id": qid, "designation": c["designation"], "unit": c.get("unit"), "quantity": c.get("quantity"),
                    "unit_price": c.get("unit_price"), "amount": c.get("amount"), "line_id": c.get("line_id"),
                    "page": ln.get("page"), "code": ln.get("code"), "presume": bool(c.get("appariement_presume"))})
    return out


def _leader(classement: list[dict], cle: str, plus_haut: bool) -> tuple[dict | None, list[dict]]:
    vals = [x for x in classement if x.get(cle) is not None]
    if not vals:
        return None, []
    vals.sort(key=lambda x: x[cle], reverse=plus_haut)
    tete = [x for x in vals if abs(x[cle] - vals[0][cle]) < 1e-9]
    return vals[0], tete


def _fmt(v) -> str:
    if v is None:
        return "n.c."
    if isinstance(v, float):
        v = round(v, 1)
        if v.is_integer():
            v = int(v)
    return str(v).replace(".", ",")


def _lecture(code, titre, classement, cle, plus_haut, explique, confiance, motif_conf, limites, unite="", sources=None, prov=""):
    """Une lecture : l'entreprise en tête, ou les ex aequo, avec l'explication construite à partir des valeurs."""
    first, tete = _leader(classement, cle, plus_haut)
    ex_aequo = len(tete) > 1
    if first is None:
        explication = ""
    elif ex_aequo:
        explication = (f"Ex aequo entre {', '.join(x['entreprise'] for x in tete)} ({_fmt(first[cle])} {unite}) : "
                       "cette lecture ne les départage pas." + prov)
    else:
        explication = explique(first) + prov
    return {
        "code": code, "titre": titre,
        "quote_id": (first["quote_id"] if first and not ex_aequo else None),
        "entreprise": (first["entreprise"] if first and not ex_aequo else None),
        "ex_aequo": [x["entreprise"] for x in tete] if ex_aequo else [],
        "valeur": (first[cle] if first else None), "unite": unite,
        "classement": sorted([{"quote_id": x["quote_id"], "entreprise": x["entreprise"], "valeur": x.get(cle),
                               "detail": x.get(f"{cle}_detail")} for x in classement],
                             key=lambda x: (x["valeur"] is None, -(x["valeur"] or 0) if plus_haut else (x["valeur"] or 0))),
        "explication": explication if first else "Non déterminable avec les données disponibles.",
        "confiance": {"niveau": confiance if first else "faible", "motif": motif_conf if first else "Données insuffisantes."},
        "limites": limites, "sources": sources or [],
    }


# --------------------------------------------------------------------------- analyse complète
def analyser(result: dict, quotes: list[dict], cctp: list[dict] | None = None, *, lot_label: str | None = None,
             a_valider: int = 0) -> dict:
    cctp = cctp or []
    noms = {s["quote_id"]: s["company"] for s in result["summaries"]}
    lignes = _lignes(quotes)
    qd = {q["id"]: q for q in quotes}
    vue, presumes = apparier_par_nature(result)
    poids = T.poids_lignes(vue["rows"])

    # 2) comparabilité poste par poste
    postes = []
    for row in vue["rows"]:
        offres = _offres_de(row, lignes)
        comp = T.comparer_ligne(row, offres, noms)
        p = {"key": row["key"], "code": row.get("code"), "designation": row["designation"], "unite": row.get("unit"),
             "extra": bool(row.get("extra")), "poids": round(poids.get(row["key"], 0.0), 4),
             "offres": offres, **comp}
        if comp["famille"] == "isolation_doublage" and len(offres) >= 2:
            p["points_examen"] = None  # rempli après la confrontation au CCTP
        postes.append(p)

    # 3) confrontation au CCTP
    articles = []
    for art in cctp:
        par_offre = {}
        for q in quotes:
            ln, score = T.rapprocher_article(art, q.get("lines", []))
            conf = T.confronter(art, ({"designation": ln["designation"], "page": ln.get("page"), "line_id": ln["id"],
                                       "code": ln.get("code")} if ln else None))
            conf["score_rapprochement"] = score
            par_offre[q["id"]] = conf
        articles.append({"article": art.get("article"), "titre": art.get("title"), "page": art.get("page"),
                         "document_id": art.get("document_id"), "texte": art.get("text"), "offres": par_offre})
    for p in postes:
        if "points_examen" in p:
            confs = [a["offres"][o["quote_id"]] for a in articles for o in p["offres"] if o["quote_id"] in a["offres"]]
            p["points_examen"] = T.points_examen(p, p["offres"], p, confs, qd)

    # 4) métrés, recalage, budgets (sur la vue rapprochée)
    croise = M.croise_metres(vue)
    recal = M.recaler(vue)
    budg = M.budgets(vue, recal)

    # conclusion de comparabilité du lot
    evalues = [p for p in postes if p["verdict"] != "non_applicable"]
    nc = [p for p in evalues if p["verdict"] == "non_comparable_en_l_etat"]
    sr = [p for p in evalues if p["verdict"] == "comparable_sous_reserve"]
    poids_nc = round(sum(p["poids"] for p in nc), 4)
    a_clar = sum(1 for a in articles for c in a["offres"].values() if c["etat"] not in ("conforme_apparent",))
    if not evalues:
        concl = "insuffisant"
    elif nc and poids_nc >= T.POIDS_NON_COMPARABLE:
        concl = "non_comparables_en_l_etat"
    elif nc or sr or a_clar or presumes:
        concl = "comparables_sous_reserve"
    else:
        concl = "comparables"
    expl = {
        "non_comparables_en_l_etat": (f"{len(nc)} poste(s) sur {len(evalues)}, soit {_pct(poids_nc)} du montant médian du lot, "
                                      "ne décrivent pas la même prestation d'une offre à l'autre (épaisseur, matériau, "
                                      "performance, mode de pose ou unité). Les montants ne peuvent pas être comparés en "
                                      "l'état : des précisions sont demandées aux entreprises avant tout classement."),
        "comparables_sous_reserve": (f"{len(nc)} poste(s) non comparable(s) en l'état ({_pct(poids_nc)} du montant), "
                                     f"{len(sr)} poste(s) comparables sous réserve, {a_clar} point(s) du CCTP à clarifier"
                                     + (f", {len(presumes)} rattachement(s) présumé(s) à confirmer" if presumes else "")
                                     + ". Les écarts restent à lever avant la décision."),
        "comparables": "Les postes appariés décrivent la même prestation dans toutes les offres, au vu de ce qui est écrit.",
        "insuffisant": "Aucun poste n'est chiffré par au moins deux offres.",
    }[concl]
    comparabilite = {"conclusion": concl, "libelle": CONCLUSIONS[concl], "explication": expl, "poids_non_comparable": poids_nc,
                     "compteurs": {"evalues": len(evalues), "non_comparables": len(nc), "sous_reserve": len(sr),
                                   "comparables": len(evalues) - len(nc) - len(sr)},
                     "postes": postes}

    # 5) indicateurs par offre
    sums = {s["quote_id"]: s for s in result["summaries"]}
    rec = {o["quote_id"]: o for o in recal["offres"]}
    isoles = {}
    for pst in croise["postes"]:
        for q in pst["isolees"]:
            isoles.setdefault(q, []).append(pst)
    refs_vue = [r for r in vue["rows"] if not r.get("extra")]
    ind = []
    for qid, s in sums.items():
        chiffres = sum(1 for r in refs_vue if r["cells"][qid].get("status") in M.CHIFFREES)
        manquants = sum(1 for r in refs_vue if r["cells"][qid].get("status") in ("non_renseigne", "non_inclus"))
        completude = (chiffres / len(refs_vue)) if refs_vue else None
        confs = [a["offres"][qid] for a in articles if qid in a["offres"]]
        risque = []

        def r_add(code, n, texte):
            if n:
                risque.append({"code": code, "nombre": n, "points": n * POINTS_RISQUE[code], "texte": texte})
        r_add("anomalie_haute", s.get("anomalies") or 0, "anomalie(s) de gravité haute")
        r_add("erreur_ligne", s.get("line_errors") or 0, "erreur(s) de calcul, de TVA ou doublon(s)")
        r_add("totaux_incoherents", 1 if s.get("totals_mismatch") else 0, "totaux incohérents avec les lignes")
        r_add("reserve", len(s.get("reserves") or []), "réserve(s) de l'entreprise")
        r_add("exclusion", len(s.get("exclusions") or []), "exclusion(s) de l'entreprise")
        r_add("prix_anormalement_bas", sum(1 for u in s.get("unusual") or [] if (u.get("deviation") or 0) <= -0.40),
              "prix anormalement bas (≤ −40 % de la médiane)")
        r_add("validite_courte", 1 if (s.get("validity_days") is not None and s["validity_days"] < 30) else 0,
              "validité de l'offre inférieure à 30 jours")
        r_add("non_conformite_presumee", sum(1 for c in confs if c["etat"] == "non_conforme_presume"),
              "non-conformité(s) présumée(s) au CCTP")
        r_add("article_a_clarifier", sum(1 for c in confs if c["etat"] in ("a_clarifier", "non_renseigne", "equivalence_possible",
                                                                             "proposition_non_retrouvee")),
              "article(s) du CCTP à clarifier")
        r_add("ecart_quantite_isole", len(isoles.get(qid, [])), "écart(s) de quantité isolé(s)")
        pts = sum(x["points"] for x in risque)
        evalues = [c for c in confs if c["etat"] != "non_evalue"]  # un article non lisible n'entre pas dans la note
        conf_score = (sum(SCORE_CCTP[c["etat"]] for c in evalues) / len(evalues)) if evalues else None
        ind.append({"quote_id": qid, "entreprise": s["company"], "montant_calcule_ht": s["total_ht"],
                    "montant_recale_ht": rec[qid]["montant_recale_ht"], "montant_ajoute_ht": rec[qid]["montant_ajoute_ht"],
                    "completude": (round(completude, 3) if completude is not None else None), "manquants": manquants,
                    "conformite": (round(conf_score, 3) if conf_score is not None else None),
                    "conformite_detail": {e: sum(1 for c in confs if c["etat"] == e) for e in T.ETATS_CCTP if any(c["etat"] == e for c in confs)},
                    "risque": pts, "risque_detail": risque,
                    "totaux_incoherents": bool(s.get("totals_mismatch")), "declared_ht": s.get("declared_ht")})
    # score d'équilibre
    prix_min = min((x["montant_recale_ht"] for x in ind if x["montant_recale_ht"]), default=None)
    for x in ind:
        comp = {"prix": (prix_min / x["montant_recale_ht"]) if prix_min and x["montant_recale_ht"] else 0.0,
                "conformite": x["conformite"], "completude": x["completude"] if x["completude"] is not None else 0.0,
                "risque": max(0.0, 1 - x["risque"] / 10)}
        poids_eff = {k: v for k, v in POIDS_EQUILIBRE.items() if comp[k] is not None}
        tot = sum(poids_eff.values())
        x["equilibre"] = round(100 * sum(comp[k] * w for k, w in poids_eff.items()) / tot, 1) if tot else None
        x["equilibre_detail"] = {k: (round(v * 100) if v is not None else None) for k, v in comp.items()}
        x["equilibre_poids"] = {k: round(w / tot, 3) for k, w in poids_eff.items()}

    # 6) les cinq lectures
    non_comp = concl == "non_comparables_en_l_etat"
    prov = " Classement provisoire : les offres ne sont pas comparables en l'état." if non_comp else ""
    md_sorted = sorted([x for x in ind if x["montant_calcule_ht"]], key=lambda x: x["montant_calcule_ht"])
    gap_md = ((md_sorted[1]["montant_calcule_ht"] - md_sorted[0]["montant_calcule_ht"]) / md_sorted[0]["montant_calcule_ht"]
              if len(md_sorted) >= 2 else None)
    md = md_sorted[0] if md_sorted else None
    conf_md = "haute"
    motif_md = "Montants recalculés à partir des lignes ; arithmétique contrôlée."
    if md and md["totaux_incoherents"]:
        conf_md, motif_md = "moyenne", "Le total écrit par l'entreprise ne correspond pas à la somme des lignes."
    elif gap_md is not None and gap_md < 0.02:
        conf_md, motif_md = "moyenne", f"Écart avec la deuxième offre de {_pct(gap_md)} seulement."
    lectures = [
        _lecture("moins_disant", "Moins-disant", [{**x, "valeur_md": x["montant_calcule_ht"] or None} for x in ind], "valeur_md", False,
                 lambda b: (f"{b['entreprise']} présente le montant HT le plus bas tel qu'écrit dans son offre et recalculé : "
                            f"{_eur(b['montant_calcule_ht'])}"
                            + (f", soit {_pct(gap_md)} de moins que la deuxième offre" if gap_md is not None else "") + ". "
                            "Le moins-disant n'est pas le mieux-disant : cette lecture ignore le périmètre, la conformité et les risques."),
                 conf_md if not non_comp else "moyenne", motif_md, ["Montant brut : postes omis non valorisés, quantités propres à chaque offre."],
                 unite="€ HT", sources=[{"type": "devis", "quote_id": md["quote_id"]}] if md else [], prov=prov),
    ]
    # plus conforme
    pc = [x for x in ind if x["conformite"] is not None]
    if pc:
        nb_art = len(articles)
        clar = sum(x["conformite_detail"].get(e, 0) for x in pc for e in ("a_clarifier", "non_renseigne", "equivalence_possible"))
        lectures.append(_lecture(
            "plus_conforme", "Plus conforme au CCTP", [{**x, "valeur_pc": (round(x["conformite"] * 100) if x["conformite"] is not None else None)} for x in ind], "valeur_pc", True,
            lambda b: (f"{b['entreprise']} répond le mieux aux {nb_art} article(s) du CCTP rattaché(s) au lot (indice "
                       f"{round(b['conformite'] * 100)} / 100 : conforme en apparence = 100, équivalence possible = 75, "
                       "à clarifier = 50, proposition non retrouvée = 25, non-conformité présumée = 0)."),
            "moyenne" if clar == 0 else "faible",
            "Conformité appréciée sur ce qui est écrit dans les offres ; aucune fiche technique n'est examinée." if clar == 0
            else f"{clar} point(s) restent à clarifier : la conformité n'est qu'apparente.",
            ["Une conformité « apparente » ne vaut pas validation technique.", "Seuls les articles rattachés au lot sont examinés."],
            unite="/ 100", prov=prov))
    else:
        lectures.append({"code": "plus_conforme", "titre": "Plus conforme au CCTP", "quote_id": None, "entreprise": None, "ex_aequo": [],
                         "valeur": None, "unite": "", "classement": [],
                         "explication": "Non déterminable : aucun article du CCTP n'est rattaché à ce lot. Importez le CCTP du lot pour obtenir cette lecture.",
                         "confiance": {"niveau": "faible", "motif": "Aucune prescription disponible."}, "limites": [], "sources": []})
    # plus complet
    lectures.append(_lecture(
        "plus_complet", "Plus complet", [{**x, "valeur_cp": (round(x["completude"] * 100) if x["completude"] is not None else None)} for x in ind],
        "valeur_cp", True,
        lambda b: (f"{b['entreprise']} chiffre {round(b['completude'] * 100)} % des postes de la référence "
                   f"({b['manquants']} poste(s) omis ou exclus, valorisés à {_eur(b['montant_ajoute_ht'])})."),
        "haute" if result.get("has_reference") else "moyenne",
        "Référence : DPGF du projet." if result.get("has_reference") else "Pas de DPGF : la référence est l'offre la plus détaillée.",
        ["Un poste écrit « compris » sans détail compte comme chiffré."], unite="%", prov=prov))
    # moins risqué
    lectures.append(_lecture(
        "moins_risque", "Moins risqué", [{**x, "valeur_mr": x["risque"],
                                         "valeur_mr_detail": [f"{r['nombre']} {r['texte']} (+{r['points']})" for r in x["risque_detail"]]} for x in ind],
        "valeur_mr", False,
        lambda b: (f"{b['entreprise']} cumule le moins de signaux de risque : {b['risque']} point(s)"
                   + (" (" + ", ".join(f"{r['nombre']} {r['texte']}" for r in b["risque_detail"]) + ")."
                      if b["risque_detail"] else ", aucun signal relevé.")),
        "moyenne", "Signaux lus dans les offres (anomalies, réserves, exclusions, prix bas, CCTP, quantités), pondérés par un barème affiché.",
        ["Les références, la capacité et la solidité financière des entreprises ne sont pas évaluées ici.",
         "Barème (points par signal) : " + ", ".join(f"{LIBELLES_RISQUE[k]} {v}" for k, v in POINTS_RISQUE.items()) + "."],
        unite="point(s)", prov=prov))
    # meilleur équilibre
    eq_sorted = sorted([x for x in ind if x["equilibre"] is not None], key=lambda x: -x["equilibre"])
    gap_eq = (eq_sorted[0]["equilibre"] - eq_sorted[1]["equilibre"]) if len(eq_sorted) >= 2 else None
    conf_eq = "faible" if non_comp else ("moyenne" if concl != "comparables" or (gap_eq is not None and gap_eq < 5) else "haute")
    lectures.append(_lecture(
        "meilleur_equilibre", "Meilleur équilibre", [{**x, "valeur_eq": x["equilibre"],
                                                      "valeur_eq_detail": x["equilibre_detail"]} for x in ind], "valeur_eq", True,
        lambda b: (f"{b['entreprise']} obtient le meilleur équilibre prix / qualité : {_fmt(b['equilibre'])} / 100 "
                   f"(prix recalé {b['equilibre_detail']['prix']}, conformité {_fmt(b['equilibre_detail']['conformite'])}, "
                   f"complétude {b['equilibre_detail']['completude']}, risque {b['equilibre_detail']['risque']}). "
                   "Pondération : " + ", ".join(f"{CRITERES[k]} {round(v * 100)} %" for k, v in b["equilibre_poids"].items()) + "."),
        conf_eq, ("Les offres ne sont pas comparables en l'état : ce classement est provisoire." if non_comp
                  else f"Écart de {_fmt(round(gap_eq, 1))} point(s) avec la deuxième offre." if gap_eq is not None else "Une seule offre classée."),
        ["Le prix pris en compte est le montant recalé (même périmètre, mêmes quantités).",
         "La pondération est une convention affichée : elle ne remplace pas les critères du règlement de consultation."],
        unite="/ 100", prov=prov))

    # 7) décision proposée
    cand = eq_sorted[0] if eq_sorted else None
    regles = []

    def regle(code, texte, effet):
        regles.append({"code": code, "texte": texte, "effet": effet, "libelle_effet": STATUTS.get(effet, effet)})
    if non_comp:
        regle("comparabilite", f"Offres non comparables en l'état ({len(nc)} poste(s), {_pct(poids_nc)} du montant) : "
                               "précisions demandées", "a_departager")
    rec_sorted = sorted([x for x in ind if x["montant_recale_ht"]], key=lambda x: x["montant_recale_ht"])
    if len(rec_sorted) >= 2:
        g = (rec_sorted[1]["montant_recale_ht"] - rec_sorted[0]["montant_recale_ht"]) / rec_sorted[0]["montant_recale_ht"]
        if g < ECART_DEPARTAGE:
            regle("ecart_prix", f"Écart entre les deux premières offres recalées < {int(ECART_DEPARTAGE * 100)} % "
                                f"({_pct(g)} : {rec_sorted[0]['entreprise']} et {rec_sorted[1]['entreprise']})", "a_departager")
    reserves = []
    if cand:
        ncp = next((r for r in cand["risque_detail"] if r["code"] == "non_conformite_presumee"), None)
        if ncp:
            regle("non_conformite", f"{cand['entreprise']} : {ncp['nombre']} non-conformité(s) présumée(s) au CCTP", "a_departager")
        if cand["manquants"]:
            regle("postes_manquants", f"{cand['manquants']} poste(s) manquant(s) valorisé(s) pour {cand['entreprise']} "
                                      f"({_eur(cand['montant_ajoute_ht'])})", "retenir_sous_reserve")
            reserves.append(f"Faire chiffrer les {cand['manquants']} poste(s) omis ou exclus.")
        clar = next((r for r in cand["risque_detail"] if r["code"] == "article_a_clarifier"), None)
        if clar:
            regle("cctp_a_clarifier", f"{clar['nombre']} article(s) du CCTP à clarifier pour {cand['entreprise']}", "retenir_sous_reserve")
            reserves.append("Obtenir les précisions demandées sur les articles du CCTP.")
        for r in cand["risque_detail"]:
            if r["code"] in ("reserve", "exclusion", "anomalie_haute", "erreur_ligne", "totaux_incoherents", "ecart_quantite_isole",
                             "prix_anormalement_bas"):
                regle(r["code"], f"{cand['entreprise']} : {r['nombre']} {r['texte']}", "retenir_sous_reserve")
                reserves.append(f"Lever : {r['nombre']} {r['texte']}.")
        if presumes:
            regle("appariement_presume", f"{len(presumes)} rattachement(s) de lignes présumé(s), à confirmer", "retenir_sous_reserve")
    if a_valider:
        regle("file_a_valider", f"{a_valider} ligne(s) du lot attendent la validation de leur lot", "retenir_sous_reserve")
        reserves.append("Vider la file « À valider » du lot, ou motiver le passage outre.")
    if any(r["effet"] == "a_departager" for r in regles):
        statut = "a_departager"
    elif any(r["effet"] == "retenir_sous_reserve" for r in regles):
        statut = "retenir_sous_reserve"
    else:
        statut = "retenir" if cand else "a_departager"
        if cand:
            regle("aucune_reserve", "Aucune règle de réserve ni de départage déclenchée", "retenir")
    decision = {
        "statut": statut, "libelle": STATUTS[statut],
        "quote_id": cand["quote_id"] if cand and statut != "a_departager" else None,
        "entreprise": cand["entreprise"] if cand and statut != "a_departager" else None,
        "candidate": {"quote_id": cand["quote_id"], "entreprise": cand["entreprise"]} if cand else None,
        "regles": regles, "reserves": list(dict.fromkeys(reserves)),
        "explication": ("Décision proposée par des règles explicites. Elle doit être validée par une personne habilitée ; "
                        "elle n'attribue pas le marché."),
        "parametres": {"ecart_departage": ECART_DEPARTAGE},
    }

    # 8) demandes de précisions par entreprise
    demandes = []
    for qid, nom in noms.items():
        qs = []
        for p in postes:
            for m in p["motifs"]:
                t = (m.get("questions") or {}).get(qid)
                if t:
                    off = next((o for o in p["offres"] if o["quote_id"] == qid), None)
                    # l'objet cite la ligne de l'entreprise elle-même (son libellé), pas celle de la référence
                    qs.append({"texte": t, "objet": f"Poste « {off['designation'] if off else p['designation']} »",
                               "theme": "comparabilite",
                               "source": {"line_id": off and off["line_id"], "page": off and off["page"]}})
        for a in articles:
            c = a["offres"].get(qid)
            if not c:
                continue
            for t in c["questions"]:
                qs.append({"texte": t, "objet": f"Article {a['article']} du CCTP « {a['titre']} »"
                                                + (f" (p. {a['page']})" if a.get("page") else ""), "theme": "cctp",
                           "source": {"line_id": (c.get("proposition") or {}).get("line_id"),
                                      "page": (c.get("proposition") or {}).get("page"),
                                      "cctp_page": a.get("page"), "document_id": a.get("document_id")}})
        for pst in isoles.get(qid, []):
            o = next(x for x in pst["offres"] if x["quote_id"] == qid)
            qs.append({"texte": f"Votre quantité ({o['quantite']:g} {o['unite'] or ''}) s'écarte de la référence "
                                f"({pst['quantite_reference']:g}) : confirmer le métré retenu.".replace(".", ",", 0),
                       "objet": f"Poste « {pst['designation']} »", "theme": "metre", "source": {"line_id": o["line_id"]}})
        for pr in presumes:
            if pr["quote_id"] == qid:
                qs.append({"texte": f"Confirmer que votre ligne « {pr['designation_offre']} » répond au poste « "
                                    f"{pr['designation_reference']} ».", "objet": "Rattachement de ligne", "theme": "appariement",
                           "source": {"line_id": pr["line_id"]}})
        # dédoublonnage (une même question par objet)
        vu: dict[str, dict] = {}
        uniq = []
        for x in qs:
            if x["texte"] in vu:
                prev = vu[x["texte"]]
                if x["objet"] not in prev["objet"]:
                    prev["objet"] += " ; " + x["objet"]
                    prev.setdefault("autres_sources", []).append(x["source"])
                continue
            vu[x["texte"]] = x
            uniq.append(x)
        if uniq:
            corps = "\n".join(f"{i}. {x['objet']} : {x['texte']}" for i, x in enumerate(uniq, 1))
            courrier = (f"Objet : demande de précisions sur votre offre — {lot_label or 'lot'}\n\n"
                        f"Madame, Monsieur,\n\nL'analyse de votre offre appelle les précisions suivantes :\n\n{corps}\n\n"
                        "Merci de joindre les fiches techniques des produits proposés. Ces précisions sont nécessaires pour "
                        "comparer les offres à prestation égale ; elles ne préjugent pas de la suite donnée à votre offre.\n")
            demandes.append({"quote_id": qid, "entreprise": nom, "questions": uniq, "courrier": courrier})

    return {
        "version": VERSION, "lot": lot_label,
        "parametres": {**T.PARAMETRES, "tolerance_quantite": float(M.TOLERANCE_QUANTITE), "ecart_departage": ECART_DEPARTAGE,
                       "poids_equilibre": POIDS_EQUILIBRE, "points_risque": POINTS_RISQUE, "score_cctp": SCORE_CCTP},
        "appariements_presumes": presumes,
        "comparabilite": comparabilite,
        "cctp": articles,
        "metres": croise,
        "recalage": recal,
        "budgets": budg,
        "indicateurs": ind,
        "lectures": lectures,
        "decision_proposee": decision,
        "demandes": demandes,
        "limites": [
            "Seul ce qui est écrit dans les pièces est lu : aucune conductivité, résistance, norme ou DTU n'est supposé.",
            "R = e / λ est une résistance calculée pour l'isolant seul ; elle n'est pas la performance de la paroi et ne "
            "remplace pas la valeur certifiée du produit.",
            "Un écart à une prescription n'est une non-conformité que si l'offre écrit une performance inférieure au minimum "
            "ou une solution que le CCTP exclut ; elle reste « présumée » jusqu'à confirmation par le maître d'œuvre.",
            "Les cinq lectures et la décision proposée sont une aide : la décision appartient aux personnes habilitées.",
        ],
        "avertissement": "Aide à la décision : l'analyse ne retient aucune entreprise. Toute décision doit être validée par une personne.",
    }


def total_budget(analyses: list[dict]) -> dict:
    """Cumul, sur les lots d'un projet, des budgets plancher et probable (un comparatif par lot)."""
    plancher = sum((Decimal(str(a["budgets"]["plancher"]["montant_ht"])) for a in analyses
                    if a.get("budgets", {}).get("plancher")), Decimal("0"))
    probable = sum((Decimal(str(a["budgets"]["probable"]["montant_ht"])) for a in analyses
                    if a.get("budgets", {}).get("probable")), Decimal("0"))
    return {"plancher_ht": float(M.money(plancher)), "probable_ht": float(M.money(probable)),
            "ecart_ht": float(M.money(probable - plancher))}
