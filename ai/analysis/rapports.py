"""Rapports de l'analyse des marchés (phase 6) : fonctions pures, testables sans base de données.

Un rapport est une liste de blocs au format commun des exports (services/exports.py : h1, h2, h3, p, bullets, kv, table,
note, image, pagebreak). Ces fonctions ne lisent qu'un « dossier » : un dictionnaire préparé par
services/rapport_analyse.py à partir des comparaisons (phase 3), des pièces financières (phase 4) et des observations
(phase 5). Elles n'appellent aucune IA et ne produisent aucun montant nouveau : les seuls calculs sont des sommes, des
médianes et des écarts sur des montants déjà calculés par les phases précédentes, faits en décimal.

Règles tenues dans chaque rapport :
- chaque remarque renvoie à sa source : la référence de l'observation (A41-OBS-…), le document, la version, la page et
  la ligne ; une remarque de l'analyse comparative renvoie à l'offre et à la page de la ligne citée ;
- une observation que personne n'a validée est écrite « proposée, à valider » ;
- une partie sans données le dit, avec la raison ; rien n'est inventé pour la remplir (pas de norme, pas de DTU, pas de
  prix, pas de planning supposé) ;
- l'analyse ne retient aucune entreprise : les décisions proposées sont des aides, validées par une personne.
"""
from __future__ import annotations

from decimal import Decimal
from statistics import median
from typing import Any

from .decision import _eur, _pct
from .observations import NATURES, STATUTS

VERSION = "phase6-1"

PARTIES_GENERAL = (
    "Présentation du projet", "Liste des entreprises consultées", "Documents analysés", "Méthodologie", "Synthèse financière",
    "Analyse détaillée par lot", "Comparaison des entreprises", "Analyse des prix unitaires", "Prestations manquantes",
    "Incohérences et erreurs détectées", "Analyse des interfaces", "Risques techniques", "Risques économiques",
    "Questions à adresser aux entreprises", "Recommandations", "Scénarios de décision", "Conclusion",
)
RUBRIQUES_LOT = (
    "Description du lot", "Entreprises consultées", "Montants comparés", "Analyse poste par poste", "Comparaison des prestations",
    "Écarts de prix", "Prestations non chiffrées", "Réserves", "Risques", "Observations", "Recommandation argumentée",
)
PARTIES_TECHNIQUE = (
    "Présentation de l'ouvrage", "Description des prestations", "Analyse du CCTP", "Analyse des offres",
    "Vérification des caractéristiques techniques", "Analyse des matériaux", "Analyse des performances",
    "Vérification des quantités", "Analyse de la mise en œuvre", "Analyse des interfaces",
    "Prestations manquantes ou incertaines", "Incompatibilités", "Risques techniques", "Conséquences économiques",
    "Incidences sur le planning", "Questions à adresser aux entreprises", "Recommandations", "Conclusion technique",
)
SECTIONS_MOA = (
    "Vue d'ensemble", "Du moins-disant au budget probable", "Comparaison lot par lot", "Synthèse par entreprise",
    "Décisions et prochaines étapes", "Questions aux entreprises",
)

CCTP_ETATS = {"conforme_apparent": "Conforme en apparence", "equivalence_possible": "Équivalence possible",
              "a_clarifier": "À clarifier", "non_renseigne": "Non renseigné", "proposition_non_retrouvee": "Proposition non retrouvée",
              "non_conforme_presume": "Non-conformité présumée, à confirmer", "non_evalue": "Non évalué"}
STATUT_LIGNE = {"inclus": "Inclus", "omis": "Omis", "exclu": "Exclu", "optionnel": "Option", "variante": "Variante",
                "a_verifier": "À vérifier", "non_valorisable": "Non valorisable"}


# --------------------------------------------------------------------------- petits outils
def D(v: Any) -> Decimal:
    return Decimal(str(v or 0))


def ref(o: dict) -> str:
    return o.get("reference") or "—"


def statut(o: dict) -> str:
    return STATUTS.get(o.get("status"), o.get("status") or "—")


def source_txt(s: dict | None) -> str:
    """« Devis_Lot05.pdf · v1 · p. 2 · l. 14 » ; ce qui manque est dit (« page non lue », « position non disponible »)."""
    if not s:
        return "source non disponible"
    parts = [s.get("document") or "document introuvable"]
    if s.get("version"):
        parts.append(f"v{s['version']}")
    parts.append(f"p. {s['page']}" if s.get("page") else "page non lue")
    if s.get("ligne"):
        parts.append(f"l. {s['ligne']}")
    if not s.get("bbox"):
        parts.append("position non disponible")
    return " · ".join(parts)


def obs_item(o: dict, *, avec_question: bool = False) -> str:
    """Une observation dans un rapport : référence, constat, statut et source, sur une ligne."""
    txt = f"**{ref(o)}** – {o.get('title')} : {o.get('observation')}"
    if avec_question and o.get("question") and o.get("question") != o.get("observation"):
        txt += f" Question : {o['question']}"
    return f"{txt} ({statut(o)} ; source : {source_txt(o.get('source'))})"


def obs_rows(obs: list[dict]) -> list[list]:
    return [[ref(o), o.get("lot_code") or "—", o.get("entreprise") or "—", o.get("title"), NATURES.get(o.get("nature"), o.get("nature")),
             _pct(o.get("confidence") or 0), statut(o), source_txt(o.get("source")), (o.get("source") or {}).get("excerpt") or "—"]
            for o in obs]


OBS_COLS = ["Référence", "Lot", "Entreprise", "Constat", "Nature", "Confiance", "Statut", "Source", "Texte lu à la source"]


def registre(obs: list[dict]) -> list[dict]:
    """Registre des observations : une ligne par observation, avec sa source. Feuille « Observations » en Excel."""
    return [{"type": "h2", "text": "Registre des observations"},
            {"type": "p", "text": "Chaque référence renvoie à une observation de l'application ; la source donne le document, "
                                  "la version, la page et la ligne d'où vient le constat."},
            {"type": "table", "sheet": "Observations", "columns": OBS_COLS, "rows": obs_rows(obs),
             "empty": "Aucune observation pour ce périmètre."}]


def _analyse(lot: dict) -> dict:
    return lot.get("analyse") or {}


def _nom(lot: dict, qid: str | None) -> str:
    for q in lot.get("offres") or []:
        if q["id"] == qid:
            return q["entreprise"]
    return "—"


def _offre(lot: dict, qid: str | None) -> dict | None:
    return next((q for q in lot.get("offres") or [] if q["id"] == qid), None)


def _src_offre(lot: dict, qid: str | None, page: int | None = None) -> str:
    q = _offre(lot, qid)
    if not q:
        return "offre introuvable"
    return " · ".join(x for x in [q.get("document") or "document non rattaché", f"v{q['version']}" if q.get("version") else None,
                                  f"p. {page}" if page else None] if x)


def lot_titre(lot: dict) -> str:
    return f"Lot {lot['code']} – {lot['name']}"


def obs_du_lot(d: dict, lot: dict) -> list[dict]:
    return [o for o in d.get("observations") or [] if o.get("lot_id") == lot["id"]]


def sans_comparatif(lot: dict) -> list[dict]:
    return [{"type": "note", "text": "Aucun comparatif enregistré pour ce lot : les offres n'ont pas encore été comparées. "
                                     "Lancez la comparaison dans « Devis et marchés » pour compléter cette partie."}]


# --------------------------------------------------------------------------- calculs (décimal, déterministes)
def prix_unitaires(lot: dict) -> list[dict]:
    """Par poste de référence : PU de chaque offre (tels qu'écrits), minimum, médiane, maximum, écart max / médiane."""
    out = []
    for r in lot.get("rows") or []:
        pus = [(qid, D(c["unit_price"])) for qid, c in (r.get("cells") or {}).items()
               if c and c.get("unit_price") not in (None, "") and c.get("status") in (None, "inclus")]
        if not pus:
            continue
        vals = sorted(v for _, v in pus)
        med = Decimal(str(median(vals)))
        ecart = (vals[-1] - vals[0]) / med if med else None
        out.append({"code": r.get("code"), "designation": r.get("designation"), "unite": r.get("unit"), "nb": len(vals),
                    "min": vals[0], "mediane": med, "max": vals[-1], "ecart": ecart,
                    "min_par": [_nom(lot, q) for q, v in pus if v == vals[0]], "max_par": [_nom(lot, q) for q, v in pus if v == vals[-1]],
                    "estimation": D(r["estimated_unit_price"]) if r.get("estimated_unit_price") not in (None, "") else None})
    return out


def omissions(lot: dict) -> list[dict]:
    """Postes omis ou exclus par une offre, valorisés au recalage (phase 3) avec leur base de calcul."""
    out = []
    for o in (_analyse(lot).get("recalage") or {}).get("offres") or []:
        for x in o.get("detail") or []:
            if x.get("statut") not in ("inclus", None):
                out.append({"entreprise": o.get("entreprise"), "quote_id": o.get("quote_id"), "designation": x.get("designation"),
                            "statut": x.get("statut"), "montant": x.get("montant"), "base": x.get("base"),
                            "provenance": x.get("provenance")})
    return out


def scenarios(d: dict) -> list[dict]:
    """Scénarios calculés sur les lots comparés, sans rien modifier : plancher, probable, meilleur équilibre, décisions
    validées. Chaque total est une somme de montants déjà établis ; la composition par lot est donnée."""
    lots = [x for x in d.get("lots") or [] if x.get("analyse")]
    sc = {"plancher": [], "probable": [], "equilibre": [], "retenu": []}
    for lot in lots:
        a = _analyse(lot)
        b = a.get("budgets") or {}
        if b.get("plancher"):
            sc["plancher"].append((lot["code"], b["plancher"].get("entreprise"), D(b["plancher"]["montant_ht"])))
        if b.get("probable"):
            sc["probable"].append((lot["code"], b["probable"].get("entreprise"), D(b["probable"]["montant_ht"])))
        lec = next((x for x in a.get("lectures") or [] if x.get("code") == "meilleur_equilibre"), None)
        ind = {i.get("quote_id"): i for i in a.get("indicateurs") or []}
        if lec and lec.get("quote_id") in ind and ind[lec["quote_id"]].get("montant_recale_ht") is not None:
            sc["equilibre"].append((lot["code"], lec.get("entreprise"), D(ind[lec["quote_id"]]["montant_recale_ht"])))
        dec = lot.get("decision") or {}
        if dec.get("budget_retenu_ht") is not None:
            sc["retenu"].append((lot["code"], dec.get("entreprise"), D(dec["budget_retenu_ht"])))
    lib = {"plancher": ("Économique : moins-disant de chaque lot", "Montant le plus bas de chaque lot, offre telle que présentée, "
                        "sans correction de périmètre. C'est un plancher, pas un budget."),
           "probable": ("Même périmètre : budget probable", "Plus bas montant recalé de chaque lot : quantités de référence, "
                        "omissions valorisées (phase 3)."),
           "equilibre": ("Équilibré : meilleur équilibre de chaque lot", "Offre en tête de la lecture « meilleur équilibre » "
                         "(prix, conformité, complétude, risque), à son montant recalé."),
           "retenu": ("Décisions validées", "Montants recalés des offres retenues par une décision validée par une personne.")}
    out = []
    for k, rows in sc.items():
        out.append({"code": k, "titre": lib[k][0], "definition": lib[k][1], "lots": rows, "total": sum((r[2] for r in rows), Decimal("0")),
                    "couverture": f"{len(rows)} lot(s) sur {len(lots)} comparé(s)"})
    return out


# --------------------------------------------------------------------------- phase 7 : trois niveaux et base de connaissances
SANS_NIVEAUX = ("Aucun lot comparé : la matrice des interfaces, le registre des risques et les dépendances de planning "
                "se lisent à partir des comparatifs des lots (onglet « Trois niveaux »).")
CAT_TECHNIQUES = ("technique", "reglementaire", "coordination", "retard", "maintenance")


def _niv(lot: dict) -> dict:
    return lot.get("niveaux") or {}


def _qui(c: dict) -> str:
    ents = [x.get("entreprise") for x in c.get("portent") or []] + [f"{x.get('entreprise')} (exclu)" for x in c.get("excluent") or []]
    return f"{c.get('lot')} : " + (", ".join(e for e in ents if e) or "aucune mention")


def interfaces_table(lots: list[dict]) -> list[dict]:
    """Matrice des interfaces et des responsabilités, lue dans les offres des lots concernés (base de connaissances)."""
    vus, rows = set(), []
    for lot in lots:
        for itf in (_niv(lot).get("vues") or {}).get("2", {}).get("interfaces") or []:
            for pt in itf.get("points") or []:
                k = (itf.get("id"), pt.get("id"))
                if k in vus:
                    continue
                vus.add(k)
                rows.append([itf.get("libelle"), pt.get("libelle"), pt.get("libelle_statut"),
                             " ; ".join(_qui(c) for c in pt.get("cotes") or []) or "—", pt.get("question") or "—"])
    if not any(_niv(x) for x in lots):
        return [{"type": "note", "text": SANS_NIVEAUX}]
    return [{"type": "table", "sheet": "Interfaces", "columns": ["Interface", "Point", "Statut", "Qui le mentionne", "Question"],
             "rows": rows, "empty": "Aucune interface de la base de connaissances ne concerne les lots comparés."},
            {"type": "note", "text": "Lecture des offres des lots concernés, sans attribution automatique : la répartition des "
                                     "responsabilités se décide entre la maîtrise d'œuvre et les entreprises."}]


def risques_kb_table(lots: list[dict], categories: tuple[str, ...] | None = None, *, avec_lot: bool = True) -> list[dict]:
    """Registre des risques : catégorie, probabilité (constatée ou possible), gravité et prévention, chaque risque relié au
    fait qui le fonde dans l'analyse en trois niveaux."""
    rows = []
    for lot in lots:
        for r in (_niv(lot).get("vues") or {}).get("3", {}).get("risques") or []:
            if categories and r.get("categorie") not in categories:
                continue
            rows.append(([f"Lot {lot['code']}"] if avec_lot else []) + [
                r.get("libelle_categorie"), r.get("libelle") + (f" – {r['objet']}" if r.get("objet") else ""),
                r.get("entreprise") or "Lots concernés", r.get("probabilite"), r.get("gravite"), r.get("prevention")])
    if not any(_niv(x) for x in lots):
        return [{"type": "note", "text": SANS_NIVEAUX}]
    return [{"type": "table", "sheet": "Registre des risques",
             "columns": (["Lot"] if avec_lot else []) + ["Catégorie", "Risque", "Entreprise", "Probabilité", "Gravité", "Prévention"],
             "rows": rows, "empty": "Aucun risque de ces catégories relevé par la base de connaissances."}]


def planning_table(lot: dict) -> list[dict]:
    deps = [x for x in (_niv(lot).get("vues") or {}).get("3", {}).get("planning") or [] if x.get("type") != "delai"]
    if not _niv(lot):
        return [{"type": "note", "text": SANS_NIVEAUX}]
    return [{"type": "table", "columns": ["Avant", "Après", "Nature", "Motif", "Durée"],
             "rows": [[", ".join(y.get("lot") for y in x.get("avant") or []) or "—", ", ".join(y.get("lot") for y in x.get("apres") or []) or "—",
                       x.get("type"), x.get("motif"), x.get("duree") or "—"] for x in deps],
             "empty": "Aucune dépendance de planning de la base de connaissances avec les autres lots du projet."},
            {"type": "note", "text": "Les dépendances disent l'ordre d'intervention à organiser ; aucune durée n'est supposée : "
                                     "elle s'obtient du CCTP, du planning ou des offres."}]


def synthese_croisee(lot: dict) -> list[dict]:
    v4 = (_niv(lot).get("vues") or {}).get("4") or {}
    if not v4.get("phrases"):
        return []
    return [{"type": "h2", "text": "Synthèse croisée des trois niveaux"},
            {"type": "bullets", "items": [p["texte"] for p in v4["phrases"]]}]


def scenarios_p7_blocks(d: dict) -> list[dict]:
    sc = d.get("scenarios_p7") or []
    if not sc:
        return []
    rows = []
    for s in sc:
        t = (s.get("resultat") or {}).get("totaux") or {}
        if not t:
            continue
        rows.append([s.get("nom"), "livré" if s.get("predefini") else "personnalisé", _eur(t.get("prix_annonce_ht")),
                     _eur(t.get("cout_estime_ht")), _eur(t.get("cout_potentiel_ht")),
                     _eur(t.get("ecart_budget_ht")) if t.get("ecart_budget_ht") is not None else "—"])
    b = [{"type": "h2", "text": "Scénarios simulés (prix annoncé, coût estimé, coût potentiel)"},
         {"type": "table", "sheet": "Scénarios simulés", "columns": ["Scénario", "Type", "Prix annoncé HT", "Coût estimé HT",
                                                                       "Coût potentiel HT", "Écart au budget"], "rows": rows}]
    for s in sc:
        r = s.get("resultat") or {}
        if r.get("lots"):
            b += [{"type": "h3", "text": s.get("nom")},
                  {"type": "table", "columns": ["Lot", "Entreprise", "Motif", "Coût estimé HT", "Écart au budget"],
                   "rows": [[f"Lot {x['code']}", x.get("entreprise") or "—", x.get("motif") or "—", _eur(x.get("cout_estime_ht")),
                             _eur(x["ecart_budget_ht"]) if x.get("ecart_budget_ht") is not None else "—"] for x in r["lots"]]}]
    return b


# --------------------------------------------------------------------------- blocs communs
def tete(d: dict, titre: str, parties: tuple[str, ...]) -> list[dict]:
    p = d.get("projet") or {}
    return [{"type": "kv", "items": [("Projet", f"{p.get('code')} – {p.get('name')}"), ("Adresse", p.get("adresse") or "non renseignée"),
                                     ("Maître d'ouvrage", p.get("client") or "non renseigné"), ("Édité le", d.get("date")),
                                     ("Par", d.get("auteur")), ("Version de l'analyse", VERSION)]},
            {"type": "note", "text": "Aide à la décision. Les calculs (quantités, totaux, TVA, écarts) sont faits par des fonctions "
                                     "déterministes de l'application ; aucune IA n'a produit de montant. Les observations "
                                     "« proposées, à valider » n'ont pas encore été examinées par une personne. L'analyse ne retient "
                                     "aucune entreprise."},
            {"type": "h2", "text": "Sommaire"},
            {"type": "bullets", "items": [f"{i}. {t}" for i, t in enumerate(parties, 1)]}]


def h1(n: int, t: str) -> dict:
    return {"type": "h1", "text": f"{n}. {t}"}


def table_budgets(d: dict) -> list[dict]:
    rows, tp, tq = [], Decimal("0"), Decimal("0")
    for lot in d.get("lots") or []:
        a = _analyse(lot)
        b = a.get("budgets") or {}
        dec = lot.get("decision") or {}
        if not a:
            rows.append([f"Lot {lot['code']}", lot["name"], "—", "—", "—", "Pas de comparatif", "—"])
            continue
        pl, pr = b.get("plancher") or {}, b.get("probable") or {}
        tp += D(pl.get("montant_ht")); tq += D(pr.get("montant_ht"))
        rows.append([f"Lot {lot['code']}", lot["name"], f"{_eur(pl.get('montant_ht'))} ({pl.get('entreprise') or '—'})",
                     f"{_eur(pr.get('montant_ht'))} ({pr.get('entreprise') or '—'})", _eur(b.get("ecart_ht")),
                     (a.get("decision_proposee") or {}).get("libelle") or "—",
                     f"{dec.get('libelle')} : {dec.get('entreprise') or '—'}" if dec.get("etat") == "validee" else "Non validée"])
    return [{"type": "table", "sheet": "Budgets", "columns": ["Lot", "Intitulé", "Plancher HT (moins-disant)", "Probable HT (même périmètre)",
                                                               "Écart HT", "Décision proposée", "Décision validée"], "rows": rows},
            {"type": "totals", "items": [("Budget plancher HT", _eur(tp)), ("Écart de périmètre HT", _eur(tq - tp)),
                                         ("Budget probable HT", _eur(tq))]}]


def graphique(d: dict) -> list[dict]:
    g = d.get("graphique")
    if not g:
        return []
    return [{"type": "image", "data": g["png"], "width_mm": 170, "caption": g["legende"]}]


def lectures_blocks(lot: dict) -> list[dict]:
    a = _analyse(lot)
    rows = []
    for x in a.get("lectures") or []:
        conf = x.get("confiance") or {}
        rows.append([x.get("titre"), x.get("entreprise") or "—", x.get("explication") or "—",
                     f"{conf.get('niveau', '—')} : {conf.get('motif', '')}".strip(" :"),
                     "; ".join(_src_offre(lot, s.get("quote_id")) for s in x.get("sources") or [] if s.get("quote_id")) or "—"])
    return [{"type": "table", "columns": ["Lecture", "En tête", "Explication", "Confiance", "Source"], "rows": rows,
             "empty": "Lectures non disponibles."}]


def decision_blocks(lot: dict) -> list[dict]:
    a = _analyse(lot)
    dp = a.get("decision_proposee") or {}
    dec = lot.get("decision") or {}
    out = [{"type": "kv", "items": [("Décision proposée par les règles", dp.get("libelle") or "—"),
                                    ("Offre concernée", dp.get("entreprise") or (dp.get("candidate") or {}).get("entreprise") or "aucune"),
                                    ("Décision validée", f"{dec.get('libelle')} – {dec.get('entreprise') or '—'} (par {dec.get('par_nom') or '—'}, "
                                                         f"le {(dec.get('le') or '—')[:10]})" if dec.get("etat") == "validee"
                                     else "Aucune : à valider par une personne habilitée")]}]
    if dp.get("regles"):
        out += [{"type": "h3", "text": "Règles appliquées"},
                {"type": "bullets", "items": [f"{r.get('texte')} → {r.get('libelle_effet')}" for r in dp["regles"]]}]
    if dp.get("reserves"):
        out += [{"type": "h3", "text": "Réserves"}, {"type": "bullets", "items": list(dp["reserves"])}]
    if dp.get("explication"):
        out.append({"type": "note", "text": dp["explication"]})
    return out


def limites_blocks(lot: dict) -> list[dict]:
    lim = _analyse(lot).get("limites") or []
    return [{"type": "h3", "text": "Limites de l'analyse"}, {"type": "bullets", "items": list(lim)}] if lim else []


def demandes_entreprise(d: dict) -> dict[str, list[dict]]:
    """Questions groupées par entreprise, tous lots confondus : {entreprise: [{lot, objet, texte, source, references}]}."""
    out: dict[str, list[dict]] = {}
    for lot in d.get("lots") or []:
        lobs = obs_du_lot(d, lot)
        for dm in _analyse(lot).get("demandes") or []:
            for q in dm.get("questions") or []:
                refs = [ref(o) for o in lobs if o.get("quote_id") == dm.get("quote_id") and o.get("question") == q.get("texte")]
                src = q.get("source") or {}
                out.setdefault(dm.get("entreprise") or "—", []).append({
                    "lot": lot_titre(lot), "objet": q.get("objet"), "texte": q.get("texte"), "references": refs,
                    "source": _src_offre(lot, dm.get("quote_id"), src.get("page"))})
    return dict(sorted(out.items()))


def questions_blocks(d: dict, lots: list[dict] | None = None) -> list[dict]:
    dd = demandes_entreprise({**d, "lots": lots if lots is not None else d.get("lots")})
    if not dd:
        return [{"type": "p", "text": "Aucune précision à demander d'après l'analyse comparative des lots."}]
    rows = [[ent, q["lot"], q["objet"] or "—", q["texte"], ", ".join(q["references"]) or "—", q["source"]]
            for ent, qs in dd.items() for q in qs]
    return [{"type": "table", "sheet": "Questions", "columns": ["Entreprise", "Lot", "Objet", "Question", "Observation", "Source"], "rows": rows}]


# --------------------------------------------------------------------------- 1) rapport général en 17 parties
def rapport_general(d: dict) -> list[dict]:
    lots, obs = d.get("lots") or [], d.get("observations") or []
    compares = [x for x in lots if x.get("analyse")]
    b: list[dict] = tete(d, "Rapport général", PARTIES_GENERAL)
    p = d.get("projet") or {}

    b += [h1(1, PARTIES_GENERAL[0]),
          {"type": "kv", "items": [("Code", p.get("code")), ("Intitulé", p.get("name")), ("Programme", p.get("programme") or "non renseigné"),
                                   ("Adresse", p.get("adresse") or "non renseignée"), ("Maître d'ouvrage", p.get("client") or "non renseigné"),
                                   ("Surface", f"{p['surface']:g} m²".replace(".", ",") if p.get("surface") else "non renseignée"),
                                   ("Budget initial HT", _eur(p.get("budget_initial")) if p.get("budget_initial") else "non renseigné"),
                                   ("Lots", f"{len(lots)} lot(s), dont {len(compares)} comparé(s)")]}]
    if p.get("description"):
        b.append({"type": "p", "text": p["description"]})

    b += [h1(2, PARTIES_GENERAL[1])]
    ents: dict[str, list[str]] = {}
    for lot in lots:
        for q in lot.get("offres") or []:
            ents.setdefault(q["entreprise"], []).append(f"Lot {lot['code']}")
    b.append({"type": "table", "sheet": "Entreprises", "columns": ["Entreprise", "Lots consultés", "Nombre d'offres"],
              "rows": [[e, ", ".join(sorted(set(l))), str(len(l))] for e, l in sorted(ents.items())], "empty": "Aucune offre importée."})

    b += [h1(3, PARTIES_GENERAL[2]),
          {"type": "table", "sheet": "Documents", "columns": ["Document", "Nature", "Version", "Pages", "Lot", "Lecture"],
           "rows": [[x["name"], x["nature"], str(x.get("version") or "—"), str(x.get("pages") or "—"), x.get("lot") or "—",
                     x.get("lecture") or "—"] for x in d.get("documents") or []], "empty": "Aucun document analysé."}]

    b += [h1(4, PARTIES_GENERAL[3]),
          {"type": "bullets", "items": [
              "Lecture des pièces sur le poste : texte natif, tableaux, reconnaissance de caractères (OCR) pour les scans ; chaque ligne "
              "garde sa page et sa position sur la page. Aucun document n'est envoyé à l'extérieur.",
              "Contrôle arithmétique de chaque devis : quantité × prix unitaire, sommes, TVA, HT + TVA = TTC.",
              "Classement de chaque ligne dans son lot par son contenu, avec un niveau de confiance ; les lignes incertaines sont "
              "validées par une personne.",
              "Appariement des postes à la DPGF, contrôle de comparabilité technique (épaisseurs, matériaux, performances, unités), "
              "confrontation au CCTP avec ses pages.",
              "Croisé des métrés et recalage : chaque offre est recalculée sur les quantités de référence ; une omission est valorisée "
              "au prix unitaire médian des autres offres, avec sa base de calcul.",
              "Cinq lectures distinctes (moins-disant, plus conforme, plus complet, moins risqué, meilleur équilibre) ; le moins-disant "
              "n'est jamais présenté comme le mieux-disant.",
              "Décision proposée par des règles explicites, puis validée ou non par une personne habilitée.",
              "Lecture ligne par ligne des factures et situations ; une facture couvrant plusieurs lots est répartie ligne par ligne.",
              "Observations sourcées : chaque constat porte une référence (A41-OBS-…) et renvoie au document, à la version, à la page "
              "et à la ligne d'origine."]},
          {"type": "note", "text": "Les normes et DTU ne sont pas reproduits : leurs textes sont protégés. Aucune référence normative "
                                   "n'est citée par l'application sans être écrite dans les pièces du dossier."}]

    b += [h1(5, PARTIES_GENERAL[4])] + table_budgets(d) + graphique(d)
    b.append({"type": "p", "text": "Budget plancher : cumul des moins-disants, offres telles que présentées. Budget probable : cumul "
                                   "des plus bas montants recalés (même périmètre). L'écart mesure ce que coûte la remise des offres "
                                   "au même périmètre ; il est négatif quand une offre chiffre plus que les quantités de référence."})

    b += [h1(6, PARTIES_GENERAL[5])]
    for lot in lots:
        a = _analyse(lot)
        b.append({"type": "h2", "text": lot_titre(lot)})
        if not a:
            b += sans_comparatif(lot)
            continue
        cmpb = a.get("comparabilite") or {}
        b.append({"type": "kv", "items": [("Offres", str(len(lot.get("offres") or []))),
                                          ("Comparabilité", f"{cmpb.get('libelle', '—')} : {cmpb.get('explication', '')}".strip(" :")),
                                          ("Décision proposée", (a.get("decision_proposee") or {}).get("libelle") or "—")]})
        b += lectures_blocks(lot)
        lobs = obs_du_lot(d, lot)
        if lobs:
            b += [{"type": "h3", "text": "Observations du lot"}, {"type": "bullets", "items": [obs_item(o) for o in lobs]}]

    b += [h1(7, PARTIES_GENERAL[6])]
    rows = []
    for lot in compares:
        for i in _analyse(lot).get("indicateurs") or []:
            rows.append([i.get("entreprise"), f"Lot {lot['code']}", _eur(i.get("montant_calcule_ht")), _eur(i.get("montant_recale_ht")),
                         _eur(i.get("montant_ajoute_ht")), _pct(i.get("completude") or 0),
                         str(i.get("risque") if i.get("risque") is not None else "—"),
                         f"{i['equilibre']:g}".replace(".", ",") if i.get("equilibre") is not None else "—"])
    rows.sort(key=lambda r: (r[0] or "", r[1]))
    b += [{"type": "table", "sheet": "Entreprises comparées", "columns": ["Entreprise", "Lot", "Montant HT calculé", "Montant HT recalé",
                                                                        "Omissions valorisées", "Complétude", "Points de risque", "Équilibre /100"],
           "rows": rows, "empty": "Aucune offre comparée."},
          {"type": "note", "text": "Montant calculé : somme des lignes de l'offre, recalculée. Montant recalé : même offre sur les "
                                   "quantités de référence, omissions valorisées. Les points de risque et l'indice d'équilibre sont "
                                   "calculés par des règles dont les poids figurent dans les paramètres de l'analyse."}]

    b += [h1(8, PARTIES_GENERAL[7])]
    rows = []
    for lot in compares:
        for x in prix_unitaires(lot):
            rows.append([f"Lot {lot['code']}", x["code"] or "—", x["designation"], x["unite"] or "—", str(x["nb"]), _eur(x["min"]),
                         _eur(x["mediane"]), _eur(x["max"]), _pct(float(x["ecart"])) if x["ecart"] is not None else "—",
                         ", ".join(x["min_par"])])
    b += [{"type": "table", "sheet": "Prix unitaires", "columns": ["Lot", "Poste", "Désignation", "Unité", "Offres", "PU min", "PU médian",
                                                                 "PU max", "Écart max/médian", "PU le plus bas"], "rows": rows,
           "empty": "Aucun prix unitaire comparable."},
          {"type": "p", "text": "Prix unitaires tels qu'écrits dans les offres, pour les lignes incluses. L'écart rapporte la "
                                "différence entre le plus haut et le plus bas au prix médian ; un prix bas n'est pas, à lui seul, "
                                "un avantage : il se lit avec la comparabilité de la prestation."}]

    b += [h1(9, PARTIES_GENERAL[8])]
    rows = [[f"Lot {lot['code']}", x["entreprise"], x["designation"], STATUT_LIGNE.get(x["statut"], x["statut"]), _eur(x["montant"]),
             x["base"] or "—"] for lot in compares for x in omissions(lot)]
    b += [{"type": "table", "sheet": "Prestations manquantes", "columns": ["Lot", "Entreprise", "Prestation", "Statut", "Valorisation HT", "Base de calcul"],
           "rows": rows, "empty": "Aucune prestation manquante détectée sur les postes de référence."},
          {"type": "note", "text": "La valorisation d'une omission est une estimation : quantité de référence × prix unitaire médian des "
                                   "autres offres. Elle sert à comparer à périmètre égal ; elle ne vaut pas devis."}]
    om_obs = [o for o in obs if o.get("nature") == "omission_possible"]
    if om_obs:
        b.append({"type": "bullets", "items": [obs_item(o) for o in om_obs]})

    b += [h1(10, PARTIES_GENERAL[9])]
    err = [o for o in obs if (o.get("rule_id") or "").startswith(("devis.", "piece."))]
    b.append({"type": "bullets", "items": [obs_item(o) for o in err]} if err else
             {"type": "p", "text": "Aucune incohérence ni erreur relevée par les contrôles des devis et des pièces financières."})
    b.append({"type": "note", "text": "Une incohérence relevée n'est pas une irrégularité : elle est à examiner avec les pièces "
                                      "justificatives et les conditions contractuelles. La lecture du document (OCR, tableau) peut "
                                      "elle-même être en cause : vérifiez sur l'original."})

    b += [h1(11, PARTIES_GENERAL[10])]
    inter = [o for o in obs if "chevauchement" in (o.get("rule_id") or "") or "lots" in (o.get("rule_id") or "")]
    pres = [(lot, x) for lot in compares for x in _analyse(lot).get("appariements_presumes") or []]
    items = [obs_item(o) for o in inter] + [
        f"Lot {lot['code']} : ligne « {x.get('designation_offre') or '—'} » de {_nom(lot, x.get('quote_id'))} rattachée au poste "
        f"« {x.get('designation_reference') or '—'} » ({x.get('motif') or 'libellés proches'} ; appariement présumé, à confirmer)"
        for lot, x in pres]
    b.append({"type": "bullets", "items": items} if items else {"type": "p", "text": "Aucun chevauchement entre lots relevé dans les pièces lues."})
    b += interfaces_table(compares)

    b += [h1(12, PARTIES_GENERAL[11])]
    items = []
    for lot in compares:
        a = _analyse(lot)
        for pst in (a.get("comparabilite") or {}).get("postes") or []:
            if pst.get("verdict") not in ("comparable", None):
                items.append(f"Lot {lot['code']}, poste {pst.get('code') or '—'} « {pst.get('designation')} » : {pst.get('libelle')} – "
                             + "; ".join(m.get("libelle") for m in pst.get("motifs") or []))
        for art in a.get("cctp") or []:
            for qid, o in (art.get("offres") or {}).items():
                if o.get("etat") in ("non_conforme_presume", "a_clarifier", "proposition_non_retrouvee"):
                    items.append(f"Lot {lot['code']}, article {art.get('article')} du CCTP « {art.get('titre')} » (p. {art.get('page')}) : "
                                 f"{_nom(lot, qid)} – {CCTP_ETATS.get(o.get('etat'), o.get('etat'))} "
                                 f"(source : {_src_offre(lot, qid, (o.get('proposition') or {}).get('page'))})")
    b.append({"type": "bullets", "items": items} if items else {"type": "p", "text": "Aucun risque technique relevé par la comparabilité et la confrontation au CCTP."})
    b.append({"type": "note", "text": "Une non-conformité reste « présumée » tant qu'une équivalence de performance est possible : "
                                      "elle est à confirmer par le maître d'œuvre au vu des fiches techniques."})
    b += risques_kb_table(compares, CAT_TECHNIQUES)

    b += [h1(13, PARTIES_GENERAL[12])]
    rows = []
    for lot in compares:
        for i in _analyse(lot).get("indicateurs") or []:
            for r in i.get("risque_detail") or []:
                rows.append([f"Lot {lot['code']}", i.get("entreprise"), r.get("texte"), str(r.get("nombre")), str(r.get("points"))])
        bud = (_analyse(lot).get("budgets") or {})
        if bud.get("ecart_ht"):
            rows.append([f"Lot {lot['code']}", "Toutes", "Écart entre plancher et budget probable (périmètre)", "—", _eur(bud["ecart_ht"])])
    b += [{"type": "table", "sheet": "Risques économiques", "columns": ["Lot", "Entreprise", "Risque", "Nombre", "Points / montant"],
           "rows": rows, "empty": "Aucun risque économique relevé."}]
    b += risques_kb_table(compares, ("economique", "contractuel"))

    b += [h1(14, PARTIES_GENERAL[13])] + questions_blocks(d)

    b += [h1(15, PARTIES_GENERAL[14])]
    for lot in compares:
        b.append({"type": "h2", "text": lot_titre(lot)})
        b += decision_blocks(lot)

    b += [h1(16, PARTIES_GENERAL[15])]
    sc = scenarios(d)
    b.append({"type": "table", "sheet": "Scénarios", "columns": ["Scénario", "Définition", "Lots couverts", "Total HT"],
              "rows": [[s["titre"], s["definition"], s["couverture"], _eur(s["total"]) if s["lots"] else "—"] for s in sc]})
    for s in sc:
        if s["lots"]:
            b += [{"type": "h3", "text": s["titre"]},
                  {"type": "table", "columns": ["Lot", "Entreprise", "Montant HT"], "rows": [[f"Lot {c}", e or "—", _eur(m)] for c, e, m in s["lots"]]}]
    b += scenarios_p7_blocks(d)
    b.append({"type": "note", "text": "Les scénarios sont calculés sur les montants déjà établis, sans modifier aucune donnée, et "
                                      "aucun ne retient une entreprise. Les scénarios personnalisés (changer d'entreprise, regrouper des "
                                      "lots, retirer ou ajouter une prestation, modifier une quantité, hausse des prix) se construisent "
                                      "dans l'onglet « Scénarios » de la page Devis et marchés."})

    b += [h1(17, PARTIES_GENERAL[16])] + conclusion(d)
    b += [{"type": "pagebreak"}] + registre(obs) + annexes_blocks(d, obs)
    return b


def conclusion(d: dict) -> list[dict]:
    lots, obs = d.get("lots") or [], d.get("observations") or []
    compares = [x for x in lots if x.get("analyse")]
    nc = [x for x in compares if (_analyse(x).get("comparabilite") or {}).get("conclusion") not in ("comparables", None)]
    valid = [x for x in lots if (x.get("decision") or {}).get("etat") == "validee"]
    a_val = [o for o in obs if o.get("status") in ("proposee", "a_revoir")]
    nq = sum(len(v) for v in demandes_entreprise(d).values())
    sc = {s["code"]: s for s in scenarios(d)}
    items = [f"{len(compares)} lot(s) comparé(s) sur {len(lots)} ; {len(lots) - len(compares)} sans comparatif.",
             f"Budget plancher HT : {_eur(sc['plancher']['total'])} ; budget probable HT (même périmètre) : {_eur(sc['probable']['total'])}.",
             f"{len(nc)} lot(s) dont les offres ne sont pas comparables en l'état : "
             + (", ".join(f"lot {x['code']}" for x in nc) if nc else "aucun") + ".",
             f"{nq} précision(s) à demander aux entreprises avant de conclure sur ces lots.",
             f"{len(a_val)} observation(s) encore à valider ou à revoir par une personne.",
             f"{len(valid)} lot(s) avec une décision validée."]
    return [{"type": "bullets", "items": items},
            {"type": "p", "text": "Ces constats sont établis à partir des seules pièces du dossier. Les décisions par lot restent à "
                                  "prendre par les personnes habilitées, au vu des réponses des entreprises."}]


# --------------------------------------------------------------------------- 2) rapport individuel par lot
def rapport_lot(d: dict, lot: dict) -> list[dict]:
    a = _analyse(lot)
    lobs = obs_du_lot(d, lot)
    b = tete(d, lot_titre(lot), RUBRIQUES_LOT)
    n = iter(range(1, 12))
    b += [h1(next(n), RUBRIQUES_LOT[0]),
          {"type": "kv", "items": [("Lot", lot_titre(lot)), ("Budget du lot HT", _eur(lot.get("budget")) if lot.get("budget") else "non renseigné"),
                                   ("Postes de référence", str(len(lot.get("rows") or []))), ("Offres reçues", str(len(lot.get("offres") or [])))]}]
    b += [h1(next(n), RUBRIQUES_LOT[1]),
          {"type": "table", "columns": ["Entreprise", "Référence", "Date", "Validité", "Délai", "Document"],
           "rows": [[q["entreprise"], q.get("reference") or "—", q.get("date") or "—", f"{q['validite']} j" if q.get("validite") else "—",
                     q.get("delai") or "—", _src_offre(lot, q["id"])] for q in lot.get("offres") or []], "empty": "Aucune offre."}]
    if not a:
        return b + sans_comparatif(lot) + registre(lobs)
    b += [h1(next(n), RUBRIQUES_LOT[2])]
    b.append({"type": "table", "columns": ["Entreprise", "HT déclaré", "HT recalculé", "HT recalé", "Omissions valorisées", "Écart recalé / plancher"],
              "rows": montants_rows(lot)})
    b += [h1(next(n), RUBRIQUES_LOT[3]), postes_table(lot)]
    b += [h1(next(n), RUBRIQUES_LOT[4])] + comparabilite_blocks(lot)
    b += [h1(next(n), RUBRIQUES_LOT[5]),
          {"type": "table", "columns": ["Poste", "Désignation", "Unité", "PU min", "PU médian", "PU max", "Écart", "Le plus bas", "Le plus haut"],
           "rows": [[x["code"] or "—", x["designation"], x["unite"] or "—", _eur(x["min"]), _eur(x["mediane"]), _eur(x["max"]),
                     _pct(float(x["ecart"])) if x["ecart"] is not None else "—", ", ".join(x["min_par"]), ", ".join(x["max_par"])]
                    for x in prix_unitaires(lot)]}]
    b += [h1(next(n), RUBRIQUES_LOT[6]),
          {"type": "table", "columns": ["Entreprise", "Prestation", "Statut", "Valorisation HT", "Base"],
           "rows": [[x["entreprise"], x["designation"], STATUT_LIGNE.get(x["statut"], x["statut"]), _eur(x["montant"]), x["base"] or "—"]
                    for x in omissions(lot)], "empty": "Aucune prestation non chiffrée sur les postes de référence."}]
    b += [h1(next(n), RUBRIQUES_LOT[7])] + reserves_blocks(lot)
    b += [h1(next(n), RUBRIQUES_LOT[8])] + risques_lot(lot)
    b += [h1(next(n), RUBRIQUES_LOT[9]),
          {"type": "bullets", "items": [obs_item(o, avec_question=True) for o in lobs]} if lobs else
          {"type": "p", "text": "Aucune observation pour ce lot."}]
    b += [h1(next(n), RUBRIQUES_LOT[10])] + lectures_blocks(lot) + decision_blocks(lot) + limites_blocks(lot)
    return b + [{"type": "pagebreak"}] + registre(lobs) + annexes_blocks(d, lobs)


def montants_rows(lot: dict) -> list[list]:
    a = _analyse(lot)
    plancher = D(((a.get("budgets") or {}).get("plancher") or {}).get("montant_ht"))
    rows = []
    for i in sorted(a.get("indicateurs") or [], key=lambda x: x.get("montant_recale_ht") or 0):
        rec = i.get("montant_recale_ht")
        rows.append([i.get("entreprise"), _eur(i.get("declared_ht")), _eur(i.get("montant_calcule_ht")), _eur(rec), _eur(i.get("montant_ajoute_ht")),
                     _pct(float((D(rec) - plancher) / plancher)) if plancher and rec is not None else "—"])
    return rows


def postes_table(lot: dict) -> dict:
    offres = lot.get("offres") or []
    cols = ["Poste", "Désignation", "Unité", "Qté réf."] + [q["entreprise"] for q in offres]
    rows = []
    for r in lot.get("rows") or []:
        cells = r.get("cells") or {}
        row = [r.get("code") or "—", r.get("designation"), r.get("unit") or "—", f"{r['quantity']:g}".replace(".", ",") if r.get("quantity") else "—"]
        for q in offres:
            c = cells.get(q["id"]) or {}
            if not c or c.get("amount") in (None, ""):
                row.append(STATUT_LIGNE.get(c.get("status"), "Non chiffré") if c else "Non chiffré")
            else:
                row.append(_eur(c["amount"]) + (" *" if c.get("quantity_gap") else ""))
        rows.append(row)
    return {"type": "table", "sheet": "Postes", "columns": cols, "rows": rows, "empty": "Aucun poste de référence."}


def comparabilite_blocks(lot: dict) -> list[dict]:
    cmpb = _analyse(lot).get("comparabilite") or {}
    rows = []
    for pst in cmpb.get("postes") or []:
        mot = "; ".join(f"{m.get('libelle')}" + (" (bloquant)" if m.get("bloquant") else "") for m in pst.get("motifs") or []) or "—"
        srcs = "; ".join(f"{_nom(lot, o.get('quote_id'))} : p. {o.get('page') or '—'}" for o in pst.get("offres") or [])
        rows.append([pst.get("code") or "—", pst.get("designation"), pst.get("libelle"), mot, srcs or "—"])
    return [{"type": "p", "text": f"{cmpb.get('libelle', '—')} : {cmpb.get('explication', '')}"},
            {"type": "table", "columns": ["Poste", "Désignation", "Verdict", "Motifs", "Pages des lignes"], "rows": rows,
             "empty": "Aucun poste évalué."}]


def reserves_blocks(lot: dict) -> list[dict]:
    items = []
    for s in lot.get("summaries") or []:
        nom = _nom(lot, s.get("quote_id"))
        items += [f"{nom} – exclusion : {x}" for x in s.get("exclusions") or []]
        items += [f"{nom} – réserve : {x}" for x in s.get("reserves") or []]
    items += [f"Réserve de la décision proposée : {x}" for x in (_analyse(lot).get("decision_proposee") or {}).get("reserves") or []]
    return [{"type": "bullets", "items": items}] if items else [{"type": "p", "text": "Aucune réserve ni exclusion écrite dans les offres."}]


def risques_lot(lot: dict) -> list[dict]:
    rows = [[i.get("entreprise"), r.get("texte"), str(r.get("nombre")), str(r.get("points"))]
            for i in _analyse(lot).get("indicateurs") or [] for r in i.get("risque_detail") or []]
    return [{"type": "table", "columns": ["Entreprise", "Risque", "Nombre", "Points"], "rows": rows, "empty": "Aucun risque relevé par les règles."}] \
        + (risques_kb_table([lot], avec_lot=False) if _niv(lot) else [])


# --------------------------------------------------------------------------- 3) rapport technique par lot (18 parties)
def rapport_technique(d: dict, lot: dict) -> list[dict]:
    a = _analyse(lot)
    lobs = obs_du_lot(d, lot)
    p = d.get("projet") or {}
    b = tete(d, f"Rapport technique – {lot_titre(lot)}", PARTIES_TECHNIQUE)
    n = iter(range(1, 19))
    b += [h1(next(n), PARTIES_TECHNIQUE[0]),
          {"type": "p", "text": f"{lot_titre(lot)} du projet {p.get('code')} – {p.get('name')}"
                                + (f", {p.get('adresse')}" if p.get("adresse") else "") + "."}]
    b += [h1(next(n), PARTIES_TECHNIQUE[1]),
          {"type": "table", "columns": ["Poste", "Désignation", "Unité", "Quantité de référence", "Origine"],
           "rows": [[r.get("code") or "—", r.get("designation"), r.get("unit") or "—",
                     f"{r['quantity']:g}".replace(".", ",") if r.get("quantity") else "—", r.get("origin") or "—"] for r in lot.get("rows") or []],
           "empty": "Aucune DPGF ni poste de référence pour ce lot."}]
    if not a:
        return b + sans_comparatif(lot) + registre(lobs)
    arts = a.get("cctp") or []
    b += [h1(next(n), PARTIES_TECHNIQUE[2])]
    b.append({"type": "table", "columns": ["Article", "Titre", "Page", "Prescription (texte du CCTP du projet)"],
              "rows": [[x.get("article"), x.get("titre"), str(x.get("page") or "—"), (x.get("texte") or "—")[:400]] for x in arts],
              "empty": "Aucun CCTP rattaché à ce lot : les offres n'ont pas pu être confrontées à une prescription."})
    b += [h1(next(n), PARTIES_TECHNIQUE[3])]
    rows = []
    for x in arts:
        for qid, o in (x.get("offres") or {}).items():
            pr = o.get("proposition") or {}
            rows.append([x.get("article"), _nom(lot, qid), pr.get("designation") or "non retrouvée", CCTP_ETATS.get(o.get("etat"), o.get("etat")),
                         _src_offre(lot, qid, pr.get("page"))])
    b.append({"type": "table", "columns": ["Article", "Entreprise", "Proposition retrouvée", "État", "Source"], "rows": rows,
              "empty": "Pas de confrontation au CCTP pour ce lot."})
    b += [h1(next(n), PARTIES_TECHNIQUE[4])]
    rows = []
    for x in arts:
        for qid, o in (x.get("offres") or {}).items():
            for c in o.get("controles") or []:
                ec = c.get("ecart") or {}
                rows.append([x.get("article"), _nom(lot, qid), c.get("prescrit") or "—", c.get("propose") or "—",
                             f"{ec.get('calcul')} = {ec.get('valeur')} {ec.get('unite') or ''}".strip() if ec else "—", c.get("libelle_etat") or "—"])
    b.append({"type": "table", "columns": ["Article", "Entreprise", "Prescrit", "Proposé", "Écart calculé", "État"], "rows": rows,
              "empty": "Aucune caractéristique prescrite comparable aux propositions."})
    postes = (a.get("comparabilite") or {}).get("postes") or []
    b += [h1(next(n), PARTIES_TECHNIQUE[5])]
    b.append(_caract_table(lot, postes, "materiau", "Matériau lu"))
    b += [h1(next(n), PARTIES_TECHNIQUE[6])]
    rows = []
    for pst in postes:
        for qid, c in (pst.get("caracteristiques") or {}).items():
            r = c.get("r") or {}
            vals = "; ".join(f"{k} : {v.get('affiche')}" for k, v in (c.get("valeurs") or {}).items())
            if vals or r:
                rows.append([pst.get("code") or "—", _nom(lot, qid), vals or "—",
                             (f"R = {str(r.get('valeur')).replace('.', ',')} m².K/W ({r.get('detail') or r.get('origine')})" if r.get("valeur") else "—")])
    b.append({"type": "table", "columns": ["Poste", "Entreprise", "Valeurs écrites", "Résistance thermique"], "rows": rows,
              "empty": "Aucune performance écrite dans les offres."})
    b.append({"type": "note", "text": "R = e / λ est une résistance calculée pour l'isolant seul, quand l'épaisseur et la conductivité "
                                      "sont écrites ; elle n'est pas la performance de la paroi et ne remplace pas la valeur certifiée du produit."})
    b += [h1(next(n), PARTIES_TECHNIQUE[7])]
    met = a.get("metres") or {}
    b.append({"type": "table", "columns": ["Poste", "Désignation", "Qté réf.", "Qté médiane des offres", "Offres hors tolérance", "Diagnostic"],
              "rows": [[x.get("code") or "—", x.get("designation"), f"{x['quantite_reference']:g}".replace(".", ",") if x.get("quantite_reference") else "—",
                        f"{x['quantite_mediane']:g}".replace(".", ",") if x.get("quantite_mediane") else "—",
                        f"{x.get('nb_hors_tolerance', 0)} / {x.get('nb_offres', 0)}", x.get("libelle") or "—"] for x in met.get("postes") or []]})
    if met.get("lecture"):
        b.append({"type": "note", "text": met["lecture"]})
    b += [h1(next(n), PARTIES_TECHNIQUE[8]), _caract_table(lot, postes, "pose", "Mode de pose lu")]
    b += [h1(next(n), PARTIES_TECHNIQUE[9])]
    pres = a.get("appariements_presumes") or []
    b.append({"type": "bullets", "items": [f"Appariement présumé : « {x.get('designation_offre') or '—'} » ({_nom(lot, x.get('quote_id'))}) "
                                           f"→ poste « {x.get('designation_reference') or '—'} », {x.get('motif') or 'libellés proches'}, à confirmer"
                                           for x in pres]} if pres else
             {"type": "p", "text": "Aucun appariement présumé entre postes."})
    b += interfaces_table([lot])
    b += [h1(next(n), PARTIES_TECHNIQUE[10]),
          {"type": "table", "columns": ["Entreprise", "Prestation", "Statut", "Valorisation HT", "Base"],
           "rows": [[x["entreprise"], x["designation"], STATUT_LIGNE.get(x["statut"], x["statut"]), _eur(x["montant"]), x["base"] or "—"]
                    for x in omissions(lot)], "empty": "Aucune prestation manquante sur les postes de référence."}]
    unc = [o for o in lobs if o.get("nature") in ("omission_possible", "hypothese")]
    if unc:
        b.append({"type": "bullets", "items": [obs_item(o) for o in unc]})
    b += [h1(next(n), PARTIES_TECHNIQUE[11])]
    items = [f"Poste {pst.get('code') or '—'} « {pst.get('designation')} » : " + "; ".join(
        f"{m.get('libelle')} (" + ", ".join(f"{x.get('entreprise')} : {x.get('valeur')}" for x in m.get("detail") or []) + ")"
        for m in pst.get("motifs") or []) for pst in postes if pst.get("motifs")]
    b.append({"type": "bullets", "items": items} if items else {"type": "p", "text": "Aucune incompatibilité relevée entre les offres."})
    b += [h1(next(n), PARTIES_TECHNIQUE[12])]
    tech = [o for o in lobs if (o.get("level") or 1) >= 2]
    b.append({"type": "bullets", "items": [obs_item(o) for o in tech]} if tech else
             {"type": "p", "text": "Aucun risque technique au-delà des points ci-dessus."})
    b += risques_kb_table([lot], CAT_TECHNIQUES, avec_lot=False)
    b += [h1(next(n), PARTIES_TECHNIQUE[13]),
          {"type": "table", "columns": ["Entreprise", "HT déclaré", "HT recalculé", "HT recalé", "Omissions valorisées", "Écart recalé / plancher"],
           "rows": montants_rows(lot)}]
    b += [h1(next(n), PARTIES_TECHNIQUE[14])]
    rows = [[q["entreprise"], q.get("delai") or "non indiqué", f"{q['delai_jours']} j" if q.get("delai_jours") else "—"] for q in lot.get("offres") or []]
    b += [{"type": "table", "columns": ["Entreprise", "Délai écrit dans l'offre", "Délai en jours"], "rows": rows},
          {"type": "note", "text": "Seuls les délais écrits dans les offres sont repris ; aucune incidence n'est supposée."}]
    b += planning_table(lot)
    b += [h1(next(n), PARTIES_TECHNIQUE[15])] + questions_blocks(d, [lot])
    b += [h1(next(n), PARTIES_TECHNIQUE[16])] + decision_blocks(lot)
    b += [h1(next(n), PARTIES_TECHNIQUE[17])]
    cmpb = a.get("comparabilite") or {}
    nart = {}
    for x in arts:
        for o in (x.get("offres") or {}).values():
            nart[o.get("etat")] = nart.get(o.get("etat"), 0) + 1
    b.append({"type": "bullets", "items": [
        f"Comparabilité : {cmpb.get('libelle', '—')}.",
        f"Confrontation au CCTP : {len(arts)} article(s) ; " + (", ".join(f"{CCTP_ETATS.get(k, k)} : {v}" for k, v in sorted(nart.items())) or "aucune") + ".",
        f"Métrés : {len(met.get('a_verifier') or [])} poste(s) où le métré de référence est à vérifier.",
        f"{sum(len(v) for v in demandes_entreprise({**d, 'lots': [lot]}).values())} précision(s) à demander avant de conclure."]})
    b += synthese_croisee(lot)
    b += limites_blocks(lot)
    return b + [{"type": "pagebreak"}] + registre(lobs) + annexes_blocks(d, lobs)


def _caract_table(lot: dict, postes: list[dict], cle: str, titre: str) -> dict:
    rows = []
    for pst in postes:
        for qid, c in (pst.get("caracteristiques") or {}).items():
            v = c.get(cle)
            if v:
                rows.append([pst.get("code") or "—", _nom(lot, qid), v.get("libelle") or "—", c.get("texte") or "—",
                             "; ".join(f"p. {o.get('page')}" for o in pst.get("offres") or [] if o.get("quote_id") == qid and o.get("page")) or "—"])
    return {"type": "table", "columns": ["Poste", "Entreprise", titre, "Texte de l'offre", "Page"], "rows": rows,
            "empty": f"Aucune information écrite dans les offres ({titre.lower()})."}


# --------------------------------------------------------------------------- 4) synthèse pour le maître d'ouvrage
def synthese_moa(d: dict) -> list[dict]:
    lots = d.get("lots") or []
    compares = [x for x in lots if x.get("analyse")]
    b = tete(d, "Synthèse", SECTIONS_MOA)
    b += [h1(1, SECTIONS_MOA[0])] + conclusion(d)
    b += [h1(2, SECTIONS_MOA[1])] + table_budgets(d) + graphique(d)
    b += [h1(3, SECTIONS_MOA[2])]
    for lot in compares:
        a = _analyse(lot)
        md = next((x for x in a.get("lectures") or [] if x.get("code") == "moins_disant"), {})
        eq = next((x for x in a.get("lectures") or [] if x.get("code") == "meilleur_equilibre"), {})
        b += [{"type": "h2", "text": lot_titre(lot)},
              {"type": "kv", "items": [("Comparabilité", (a.get("comparabilite") or {}).get("libelle") or "—"),
                                       ("Moins-disant", f"{md.get('entreprise') or '—'} ({_eur(md.get('valeur'))})"),
                                       ("Meilleur équilibre", eq.get("entreprise") or "—"),
                                       ("Décision proposée", (a.get("decision_proposee") or {}).get("libelle") or "—")]}]
        lobs = [o for o in obs_du_lot(d, lot) if o.get("level", 1) >= 1][:6]
        if lobs:
            b.append({"type": "bullets", "items": [obs_item(o) for o in lobs]})
    b += [h1(4, SECTIONS_MOA[3])]
    ents: dict[str, list] = {}
    for lot in compares:
        for i in _analyse(lot).get("indicateurs") or []:
            ents.setdefault(i.get("entreprise"), []).append((lot, i))
    rows = [[e, ", ".join(f"Lot {l['code']}" for l, _ in v), _eur(sum((D(i.get("montant_recale_ht")) for _, i in v), Decimal("0"))),
             ", ".join(x.get("titre") for l, _ in v for x in _analyse(l).get("lectures") or [] if x.get("entreprise") == e) or "—"]
            for e, v in sorted(ents.items())]
    b.append({"type": "table", "sheet": "Entreprises", "columns": ["Entreprise", "Lots", "Total recalé HT", "En tête des lectures"], "rows": rows})
    b += [h1(5, SECTIONS_MOA[4])]
    rows = []
    for lot in lots:
        a = _analyse(lot)
        dec = lot.get("decision") or {}
        dp = a.get("decision_proposee") or {}
        if not a:
            nxt = "Comparer les offres du lot"
        elif dec.get("etat") == "validee":
            nxt = "Préparer la mise au point du marché"
        elif a.get("demandes"):
            nxt = "Envoyer les demandes de précisions, puis relancer la comparaison"
        else:
            nxt = "Faire valider la décision proposée"
        rows.append([f"Lot {lot['code']}", dp.get("libelle") or "—",
                     f"{dec.get('libelle')} – {dec.get('entreprise') or '—'}" if dec.get("etat") == "validee" else "Non validée", nxt])
    b.append({"type": "table", "sheet": "Décisions", "columns": ["Lot", "Décision proposée", "Décision validée", "Prochaine étape"], "rows": rows})
    b += [h1(6, SECTIONS_MOA[5])] + questions_blocks(d)
    b.append({"type": "p", "text": "Un courrier par entreprise, regroupant ses questions sur tous ses lots, peut être édité en Word "
                                   "(rapport « Courriers de questions »)."})
    return b + [{"type": "pagebreak"}] + registre(d.get("observations") or [])


# --------------------------------------------------------------------------- 5) courriers de questions (un par entreprise)
def courriers(d: dict, entreprise: str | None = None) -> list[dict]:
    p = d.get("projet") or {}
    dd = demandes_entreprise(d)
    if entreprise:
        dd = {k: v for k, v in dd.items() if k == entreprise}
    if not dd:
        return [{"type": "p", "text": "Aucune question à adresser" + (f" à {entreprise}" if entreprise else "") + " d'après l'analyse."}]
    b: list[dict] = []
    for i, (ent, qs) in enumerate(dd.items()):
        if i:
            b.append({"type": "pagebreak"})
        lots = sorted({q["lot"] for q in qs})
        b += [{"type": "parties", "left": (d.get("agence") or "Agence", [d.get("auteur") or ""]), "right": (ent, [])},
              {"type": "p", "text": f"Le {d.get('date')}"},
              {"type": "p", "text": f"**Objet : demande de précisions sur votre offre — projet {p.get('code')} {p.get('name')} — "
                                    + ", ".join(lots) + "**"},
              {"type": "p", "text": "Madame, Monsieur,"},
              {"type": "p", "text": "L'analyse de votre offre appelle les précisions suivantes :"}]
        for lot in lots:
            b += [{"type": "h3", "text": lot},
                  {"type": "bullets", "items": [f"{q['texte']}" + (f" ({q['objet']})" if q.get("objet") else "")
                                                + f" — réf. {', '.join(q['references']) or 'analyse du lot'} ; votre offre : {q['source']}"
                                                for q in qs if q["lot"] == lot]}]
        b += [{"type": "p", "text": "Merci de joindre les fiches techniques des produits proposés. Ces précisions sont nécessaires pour "
                                    "comparer les offres à prestation égale ; elles ne préjugent pas de la suite donnée à votre offre."},
              {"type": "p", "text": "Nous vous prions d'agréer, Madame, Monsieur, nos salutations distinguées."},
              {"type": "p", "text": d.get("auteur") or ""}]
    return b


# --------------------------------------------------------------------------- annexes visuelles
def annexes_blocks(d: dict, obs: list[dict]) -> list[dict]:
    refs = {ref(o) for o in obs}
    ann = [x for x in d.get("annexes") or [] if refs & set(x.get("references") or [])]
    if not ann:
        return []
    b = [{"type": "pagebreak"}, {"type": "h2", "text": "Annexes : extraits des pièces annotées"},
         {"type": "p", "text": "Extraits des documents originaux, tels que reçus, avec les surlignages, cadres, flèches et numéros des "
                               "observations. Les annotations en pointillés sont proposées par l'analyse et restent à valider. Le "
                               "document original n'est pas modifié : les annotations sont dessinées sur une copie de l'extrait."}]
    for x in ann:
        b.append({"type": "image", "data": x["png"], "width_mm": 170, "caption": x["legende"],
                  "title": f"{', '.join(r for r in x['references'] if r in refs)} – {x['titre']}"})
    return b


def references_du_rapport(blocks: list[dict]) -> set[str]:
    """Références d'observation citées dans un rapport (pour la recette)."""
    import re

    out: set[str] = set()
    for b in blocks:
        for v in (b.get("text"), *(b.get("items") or []), *(c for r in b.get("rows") or [] for c in r), b.get("caption")):
            if isinstance(v, (tuple, list)):
                v = " ".join(map(str, v))
            out |= set(re.findall(r"A41-OBS-[0-9A-F]{8}", str(v or "")))
    return out
