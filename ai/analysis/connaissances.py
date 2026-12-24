"""Base de connaissances par corps d'état (phase 7) : prestations implicites, interfaces, risques, planning.

Les règles sont rangées dans des fichiers JSON versionnés (``ai/connaissances/*.json``). Un fichier de même ``id``
déposé dans ``<dossier de données>/connaissances/`` le remplace : l'agence met ses règles à jour sans reconstruire
l'application. Chaque fichier porte sa version, sa source et son statut (« proposition » tant que l'agence ne l'a pas
validé).

Ce module applique les règles aux pièces, de façon déterministe :

- ``classer_implicites`` : pour un ouvrage, chaque prestation implicite est classée *inclus* (mentionnée dans l'offre,
  avec la ligne), *exclu* (écrit dans les exclusions ou « non compris »), *à confirmer* (prescrite par le CCTP, absente
  de l'offre), *non identifié* (ni dans l'offre ni dans le CCTP) ou *sans objet* (la condition de la règle n'est pas
  remplie dans les pièces). « Inclus » veut dire « mentionné » : la mention est citée pour qu'une personne la vérifie ;
- ``matrice_interfaces`` : pour chaque interface entre deux lots du projet, qui porte chaque point d'après les offres
  (un lot, les deux, aucun) ;
- ``dependances_planning`` : l'ordre d'intervention entre les lots présents, sans aucune durée inventée.

Aucune norme, aucun DTU, aucune valeur réglementaire n'est contenue ni produite ici.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from ai.document_analysis.numbers import fold

VERSION = "phase7-1"
DOSSIER = Path(__file__).resolve().parent.parent / "connaissances"
STATUTS_IMPLICITE = {
    "inclus": "Inclus (mentionné dans l'offre)",
    "exclu": "Exclu par l'entreprise",
    "a_confirmer": "À confirmer (prescrit par le CCTP, absent de l'offre)",
    "non_identifie": "Non identifié dans l'offre",
    "sans_objet": "Sans objet pour ce projet",
}
STATUTS_INTERFACE = {
    "attribue": "Porté par un lot (écrit dans une offre)",
    "doublon": "Chiffré des deux côtés (doublon possible)",
    "exclu": "Exclu, sans reprise par l'autre lot",
    "non_attribue": "Sans responsable écrit : à préciser",
    "a_organiser": "À organiser au planning",
}
CATEGORIES_RISQUE = {
    "technique": "Technique", "economique": "Économique", "contractuel": "Contractuel", "reglementaire": "Réglementaire",
    "coordination": "Coordination", "retard": "Retard", "maintenance": "Maintenance",
}
_NEGATION = re.compile(r"\b(?:non\s+compris|non\s+inclus|hors\s+(?:lot|marche|prestation)|exclus?|a\s+la\s+charge\s+d[eu]"
                       r"|ne\s+comprend\s+pas|sauf|non\s+prevus?)\b")
_cache: dict = {}


def _f(t: str | None) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", fold(t or "").replace("²", "2")).strip() + " "


def _dossiers() -> list[Path]:
    out = [DOSSIER]
    data = os.environ.get("ARCHIPEL_DATA_DIR")
    if data and (Path(data) / "connaissances").is_dir():
        out.append(Path(data) / "connaissances")
    return out


def charger() -> dict:
    """Fusion des bases : un fichier de l'agence remplace le fichier livré de même ``id``."""
    # dossier livré d'abord, dossier de l'agence ensuite : l'agence l'emporte quel que soit l'ordre des chemins
    fichiers = [p for d in _dossiers() for p in sorted(d.glob("*.json"))]
    cle = tuple((str(p), p.stat().st_mtime) for p in fichiers)
    if _cache.get("cle") == cle:
        return _cache["base"]
    bases: dict[str, dict] = {}
    for p in fichiers:
        try:
            b = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(b, dict):
            continue
        b["_fichier"] = p.name
        b["id"] = b.get("id") or p.stem
        # une entrée sans identifiant est écartée, et la base le dit
        ecartes = 0
        for k in ("ouvrages", "interfaces", "risques", "planning"):
            v = [x for x in (b.get(k) or []) if isinstance(x, dict) and x.get("id")]
            ecartes += len(b.get(k) or []) - len(v)
            b[k] = v
        if ecartes:
            b["avertissement"] = ((b.get("avertissement") or "") + f" {ecartes} entrée(s) sans identifiant écartée(s) au chargement.").strip()
        bases[b["id"]] = b
    base = {"bases": [{k: b.get(k) for k in ("id", "titre", "version", "statut", "source", "avertissement", "_fichier")}
                      for b in bases.values()],
            "ouvrages": [o | {"base": b["id"]} for b in bases.values() for o in b.get("ouvrages", [])],
            "interfaces": [i | {"base": b["id"]} for b in bases.values() for i in b.get("interfaces", [])],
            "risques": {r["id"]: r | {"base": b["id"]} for b in bases.values() for r in b.get("risques", [])},
            "planning": [p | {"base": b["id"]} for b in bases.values() for p in b.get("planning", [])]}
    _cache.update(cle=cle, base=base)
    return base


def mots_trouves(texte: str | None, mots: list[str]) -> list[str]:
    t = _f(texte)
    return [m for m in mots if _f(m) != "  " and _f(m) in t]


def ouvrage_de(designation: str, categories_lot: list[str] | None = None, base: dict | None = None) -> dict | None:
    """Ouvrage de la base décrit par une ligne : le plus de mots trouvés, puis la catégorie du lot départage."""
    base = base or charger()
    cats = set(categories_lot or [])
    best, score = None, (0, 0)
    for o in base["ouvrages"]:
        n = len(mots_trouves(designation, o.get("mots", [])))
        s = (n, 1 if cats & set(o.get("categories_lot", [])) else 0)
        if n and s > score:
            best, score = o, s
    return best


def _extrait(texte: str, mot: str, n: int = 90) -> str:
    t = texte or ""
    i = fold(t).find(fold(mot).split()[0]) if mot else -1
    if i < 0 or len(t) <= n:
        return t[:n]
    a = max(0, i - n // 3)
    return ("…" if a else "") + t[a:a + n] + ("…" if a + n < len(t) else "")


def _nie(texte: str, mot: str) -> bool:
    """Le mot figure dans une proposition qui l'exclut (« non compris », « hors lot », « à la charge du lot… »).

    La négation ne vaut que pour la proposition qui porte le mot : « joints compris, hors lot électricité » n'exclut pas
    les joints."""
    for prop in re.split(r"[.;:,()\n]|\s[-–]\s", texte or ""):
        if mots_trouves(prop, [mot]) and _NEGATION.search(fold(prop)):
            return True
    return False


def classer_implicites(ouvrage: dict, lignes: list[dict], *, exclusions: list[str] | None = None,
                       cctp: list[dict] | None = None, contexte: str = "", reserves: list[str] | None = None) -> list[dict]:
    """Prestations implicites d'un ouvrage pour UNE offre.

    ``lignes`` : [{line_id, page, designation}] de l'offre pour cet ouvrage ; ``exclusions`` : exclusions et réserves
    écrites de l'offre ; ``cctp`` : articles [{article, page, texte, document_id}] ; ``contexte`` : textes du lot et du
    projet pour les règles « seulement si ».
    """
    exclusions = exclusions or []
    reserves = reserves or []  # une réserve qui nomme la prestation ne l'exclut pas : elle est « à confirmer »
    cctp = cctp or []
    tout = " ".join(x.get("designation") or "" for x in lignes) + " " + " ".join(a.get("texte") or "" for a in cctp) + " " + contexte
    out = []
    for imp in ouvrage.get("implicites", []):
        mots = imp.get("mots", [])
        item = {"id": imp["id"], "libelle": imp["libelle"], "question": imp.get("question"), "preuve": None, "motif": ""}
        cond = imp.get("seulement_si")
        if cond and not mots_trouves(tout, cond):
            item.update(statut="sans_objet", motif=f"Les pièces ne mentionnent aucun de ces termes : {', '.join(cond[:5])}.")
            out.append(item)
            continue
        ex = next(((e, m) for e in exclusions for m in mots_trouves(e, mots)), None)
        neg = next(((ln, m) for ln in lignes for m in mots_trouves(ln.get("designation"), mots) if _nie(ln.get("designation"), m)), None)
        pos = next(((ln, m) for ln in lignes for m in mots_trouves(ln.get("designation"), mots) if not _nie(ln.get("designation"), m)), None)
        if ex or neg:
            if ex:
                item.update(statut="exclu", motif=f"Exclusion écrite dans l'offre : « {ex[0][:160]} ».",
                            preuve={"type": "exclusion", "texte": ex[0][:200], "mot": ex[1]})
            else:
                ln, m = neg
                item.update(statut="exclu", motif=f"La ligne l'exclut : « {_extrait(ln['designation'], m)} ».",
                            preuve={"type": "ligne", "line_id": ln.get("line_id"), "page": ln.get("page"),
                                    "texte": _extrait(ln["designation"], m), "mot": m})
        elif pos:
            ln, m = pos
            item.update(statut="inclus", motif=f"Mention « {m} » dans la ligne : « {_extrait(ln['designation'], m)} ».",
                        preuve={"type": "ligne", "line_id": ln.get("line_id"), "page": ln.get("page"),
                                "texte": _extrait(ln["designation"], m), "mot": m})
        elif (rs := next(((r, m) for r in reserves for m in mots_trouves(r, mots)), None)):
            item.update(statut="a_confirmer", motif=f"Réserve écrite dans l'offre : « {rs[0][:160]} ».",
                        preuve={"type": "reserve", "texte": rs[0][:200], "mot": rs[1]})
        else:
            art = next(((a, m) for a in cctp for m in mots_trouves(a.get("texte"), imp.get("si_cctp") or mots)), None)
            if art:
                a, m = art
                item.update(statut="a_confirmer",
                            motif=f"Prescrit par l'article {a.get('article') or '?'} du CCTP (p. {a.get('page') or 'n.c.'}), absent de l'offre.",
                            preuve={"type": "cctp", "article": a.get("article"), "page": a.get("page"),
                                    "document_id": a.get("document_id"), "texte": _extrait(a.get("texte") or "", m), "mot": m})
            else:
                item.update(statut="non_identifie", motif="Ni l'offre ni le CCTP ne la mentionnent.")
        out.append(item)
    return out


def interfaces_applicables(categories_par_lot: dict[str, list[str]], base: dict | None = None) -> list[dict]:
    """Interfaces dont au moins deux lots distincts du projet relèvent : [{interface, cotes: {lot_id: [catégories]}}]."""
    base = base or charger()
    out = []
    for itf in base["interfaces"]:
        cats = itf["lots"]
        primaire = cats[0]
        p_lots = [lid for lid, cs in categories_par_lot.items() if primaire in cs]
        autres = [lid for lid, cs in categories_par_lot.items() if set(cs) & set(cats[1:]) and lid not in p_lots]
        if p_lots and autres:
            out.append({"interface": itf, "lots_a": p_lots, "lots_b": autres})
    return out


def matrice_interfaces(lots: list[dict], choix: dict[str, str] | None = None, base: dict | None = None) -> list[dict]:
    """Qui porte chaque point d'interface, d'après les offres.

    ``lots`` : [{id, code, libelle, categories, offres: [{quote_id, entreprise, lignes: [{line_id, page, designation}],
    exclusions: [str]}]}] ; ``choix`` : {lot_id: quote_id} pour ne lire que l'offre retenue d'un lot (scénarios).
    """
    base = base or charger()
    par_id = {lt["id"]: lt for lt in lots}
    out = []
    for app in interfaces_applicables({lt["id"]: lt.get("categories") or [] for lt in lots}, base):
        itf = app["interface"]
        points = []
        for pt in itf["points"]:
            cotes = []
            for lid in app["lots_a"] + app["lots_b"]:
                lt = par_id[lid]
                offres = [o for o in lt.get("offres", []) if not choix or choix.get(lid) in (None, o["quote_id"])]
                porte, exclut = [], []
                for o in offres:
                    if not pt.get("mots"):
                        continue
                    if any(mots_trouves(e, pt["mots"]) for e in o.get("exclusions", [])):
                        exclut.append({"quote_id": o["quote_id"], "entreprise": o["entreprise"]})
                        continue
                    hit = next(((ln, m) for ln in o.get("lignes", []) for m in mots_trouves(ln.get("designation"), pt["mots"])), None)
                    if hit:
                        ln, m = hit
                        if _nie(ln.get("designation"), m):
                            exclut.append({"quote_id": o["quote_id"], "entreprise": o["entreprise"], "line_id": ln.get("line_id"),
                                           "page": ln.get("page")})
                        else:
                            porte.append({"quote_id": o["quote_id"], "entreprise": o["entreprise"], "line_id": ln.get("line_id"),
                                          "page": ln.get("page"), "texte": _extrait(ln.get("designation") or "", m)})
                cotes.append({"lot_id": lid, "lot": lt.get("libelle"), "cote": "a" if lid in app["lots_a"] else "b",
                              "portent": porte, "excluent": exclut, "nb_offres": len(offres)})
            a = any(c["portent"] for c in cotes if c["cote"] == "a")
            b = any(c["portent"] for c in cotes if c["cote"] == "b")
            if not pt.get("mots"):
                statut = "a_organiser"
            elif a and b:
                statut = "doublon"
            elif a or b:
                statut = "attribue"
            elif any(c["excluent"] for c in cotes):
                statut = "exclu"
            else:
                statut = "non_attribue"
            points.append({"id": pt["id"], "type": pt.get("type"), "libelle": pt["libelle"], "question": pt.get("question"),
                           "statut": statut, "libelle_statut": STATUTS_INTERFACE[statut], "cotes": cotes})
        out.append({"id": itf["id"], "libelle": itf["libelle"], "base": itf.get("base"),
                    "lots": [{"lot_id": lid, "lot": par_id[lid].get("libelle")} for lid in app["lots_a"] + app["lots_b"]],
                    "points": points})
    return out


def dependances_planning(categories_par_lot: dict[str, list[str]], libelles: dict[str, str] | None = None,
                         base: dict | None = None) -> list[dict]:
    """Ordre d'intervention entre les lots présents. Aucune durée n'est fournie : elle est « à obtenir »."""
    base = base or charger()
    libelles = libelles or {}
    out = []
    for dep in base["planning"]:
        av = [lid for lid, cs in categories_par_lot.items() if dep["avant"] in cs]
        ap = [lid for lid, cs in categories_par_lot.items() if dep["apres"] in cs]
        if not av or not ap:
            continue
        if dep["avant"] != dep["apres"] and set(av) == set(ap):
            continue  # un seul et même lot : ordre interne à l'entreprise
        out.append({"id": dep["id"], "type": dep["type"], "motif": dep["motif"], "base": dep.get("base"),
                    "avant": [{"lot_id": x, "lot": libelles.get(x)} for x in av],
                    "apres": [{"lot_id": x, "lot": libelles.get(x)} for x in ap],
                    "duree": "à obtenir (CCTP, planning ou offre)"})
    return out


def risque(rid: str, **extra) -> dict:
    r = charger()["risques"].get(rid)
    if not r:
        raise KeyError(rid)
    return {"id": rid, "categorie": r["categorie"], "libelle_categorie": CATEGORIES_RISQUE.get(r["categorie"], r["categorie"]),
            "libelle": r["libelle"], "gravite": r["gravite"], "prevention": r["prevention"], "base": r.get("base"), **extra}
