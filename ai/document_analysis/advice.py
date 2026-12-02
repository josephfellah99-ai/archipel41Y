"""Recommandations argumentées issues d'une comparaison d'offres.

Chaque recommandation indique :
1. le constat (fait observé, chiffré) ;
2. la donnée source (entreprise, poste, ligne et page du devis lorsqu'elles sont connues) ;
3. le risque ou l'incidence potentielle ;
4. l'action recommandée ;
5. le niveau de confiance et la nature de l'affirmation (fait / interprétation).

Aucune recommandation ne désigne d'entreprise à retenir : l'outil éclaire la décision, il ne la prend pas.
Rien n'est inventé : sans donnée, aucune recommandation n'est produite.
"""
from __future__ import annotations

from datetime import date, timedelta


def _eur(v) -> str:
    return "—" if v is None else f"{float(v):,.2f} €".replace(",", " ").replace(".", ",")


def recommendations(result: dict, quotes: list[dict]) -> list[dict]:
    pages = {ln["id"]: ln.get("page") for q in quotes for ln in q.get("lines", [])}
    names = {q["id"]: q["company"] for q in quotes}
    out: list[dict] = []

    def add(theme, constat, source, risque, action, confiance, nature="fait", gravite="moyenne"):
        out.append({"id": f"R{len(out) + 1:02d}", "theme": theme, "constat": constat, "source": source, "risque": risque,
                    "action": action, "confiance": confiance, "nature": nature, "gravite": gravite})

    summaries = result.get("summaries", [])
    priced = [s for s in summaries if s.get("total_ht")]
    if len(priced) >= 2:
        lo = min(priced, key=lambda s: s["total_ht"])
        hi = max(priced, key=lambda s: s["total_ht"])
        gap = hi["total_ht"] - lo["total_ht"]
        add("synthese", f"Offre la plus basse : {lo['company']} ({_eur(lo['total_ht'])} HT recalculé) ; la plus élevée : "
            f"{hi['company']} ({_eur(hi['total_ht'])} HT), soit un écart de {_eur(gap)} ({gap / lo['total_ht'] * 100:.1f} %).",
            {"entreprises": [lo["company"], hi["company"]]},
            "Le prix seul ne dit rien du périmètre : une offre basse peut omettre des prestations.",
            "Comparer à périmètre égal (voir prestations manquantes et coût ajusté) avant toute conclusion.", "élevée", gravite="info")
    for s in summaries:
        q = s["company"]
        if s.get("declared_gap_ht") and abs(s["declared_gap_ht"]) > 1:
            add("calcul", f"{q} : total annoncé {_eur(s['declared_ht'])} HT, total recalculé à partir des lignes "
                f"{_eur(s['total_ht'])} HT (écart {_eur(s['declared_gap_ht'])}).", {"entreprise": q, "quote_id": s["quote_id"]},
                "Le montant engagé dépendrait de la valeur retenue ; une erreur de calcul fausse la comparaison.",
                "Demander à l'entreprise de confirmer le montant ou de produire un devis rectificatif. La valeur annoncée est conservée.",
                "élevée", gravite="haute")
        for a in s.get("anomaly_details", []):
            if a.get("code") in ("calcul_ligne", "taux_tva", "doublon"):
                add("calcul", f"{q} : {a.get('message') or a.get('code')}", {"entreprise": q, "quote_id": s["quote_id"],
                                                                              "ligne": a.get("line_id"), "page": pages.get(a.get("line_id"))},
                    "Montant de ligne erroné ou compté deux fois.", "Faire vérifier la ligne par l'entreprise (devis rectificatif si besoin).",
                    "élevée", gravite="haute" if a.get("severity") == "haute" else "moyenne")
        if len(s.get("vat_rates") or []) > 1:
            add("tva", f"{q} : plusieurs taux de TVA appliqués ({', '.join(f'{r:g} %' for r in s['vat_rates'])}).",
                {"entreprise": q, "quote_id": s["quote_id"]}, "Un taux réduit suppose des conditions d'éligibilité à justifier.",
                "Vérifier l'éligibilité des taux réduits (attestation) et comparer les offres en HT.", "moyenne", "interprétation")
        for r in s.get("reserves") or []:
            add("reserves", f"{q} : réserve formulée « {r} ».", {"entreprise": q, "quote_id": s["quote_id"]},
                "Une réserve peut reporter un coût ou un risque sur le maître d'ouvrage.",
                "Examiner la réserve et demander sa levée ou son chiffrage.", "élevée")
        if s.get("quote_date") and s.get("validity_days"):
            try:
                end = date.fromisoformat(str(s["quote_date"])[:10]) + timedelta(days=int(s["validity_days"]))
                if end < date.today():
                    add("validite", f"{q} : offre valable jusqu'au {end:%d/%m/%Y}, échue à ce jour.", {"entreprise": q, "quote_id": s["quote_id"]},
                        "Les prix ne sont plus garantis.", "Demander la confirmation ou l'actualisation de l'offre.", "élevée")
            except (ValueError, TypeError):
                pass
    delays = [s for s in summaries if s.get("delay_days")]
    if len(delays) >= 2:
        dmin = min(s["delay_days"] for s in delays)
        for s in delays:
            if s["delay_days"] >= max(dmin * 1.5, dmin + 14):
                add("delai", f"{s['company']} : délai annoncé {s['delay_days']} jours contre {dmin} jours pour l'offre la plus rapide.",
                    {"entreprise": s["company"], "quote_id": s["quote_id"], "texte": s.get("delay_text")},
                    "Délai potentiellement incompatible avec le planning de l'opération.",
                    "Vérifier la compatibilité avec le planning et demander un engagement de délai.", "moyenne", "interprétation")
    for row in result.get("rows", []):
        for qid, c in row["cells"].items():
            src = {"entreprise": names.get(qid), "quote_id": qid, "poste": row["designation"], "ligne": c.get("line_id"),
                   "page": pages.get(c.get("line_id"))}
            if row.get("extra") and c["status"] in ("non_renseigne", "non_inclus"):
                continue
            if c["status"] == "non_renseigne":
                cost = row.get("median") or row.get("estimate")
                add("perimetre", f"{names.get(qid)} : « {row['designation']} » ne figure pas dans l'offre (ni chiffré, ni exclu).",
                    src, f"Coût potentiellement non couvert{(' (ordre de grandeur : ' + _eur(cost) + ' HT, médiane des autres offres)') if cost else ''}.",
                    "Demander à l'entreprise de préciser si la prestation est incluse, exclue ou à chiffrer.", "élevée")
            elif c["status"] == "non_inclus":
                add("perimetre", f"{names.get(qid)} : « {row['designation']} » expressément exclu. {c.get('note') or ''}".strip(), src,
                    "Prestation à faire réaliser par ailleurs ou à reprendre dans un autre lot.",
                    "Clarifier la prise en charge de cette prestation (autre lot, maître d'ouvrage, option chiffrée).", "élevée")
            elif c["status"] == "a_verifier":
                add("correspondance", f"{names.get(qid)} : correspondance incertaine pour « {row['designation']} » "
                    f"(ligne de l'offre : « {c.get('designation') or '—'} »).", src, "Comparaison possiblement faussée.",
                    "Confirmer la correspondance des postes avant de conclure.", "faible", "interprétation", gravite="info")
            elif c["status"] == "non_comparable":
                add("correspondance", f"{names.get(qid)} : « {row['designation']} » chiffré dans une autre unité. {c.get('note') or ''}".strip(),
                    src, "Prix non comparables en l'état.", "Demander le prix dans l'unité de référence.", "élevée")
            elif c["status"] == "compris_ailleurs":
                add("perimetre", f"{names.get(qid)} : « {row['designation']} » déclaré compris dans un autre poste.", src,
                    "Le prix du poste porteur intègre plusieurs prestations : écarts par poste trompeurs.",
                    "Faire décomposer le prix du poste porteur si la comparaison détaillée l'exige.", "moyenne", "interprétation",
                    gravite="info")
            if c.get("quantity_gap"):
                add("quantites", f"{names.get(qid)} : {c.get('note')} (« {row['designation']} »).", src,
                    "Écart de quantité : métré différent ou erreur, avec incidence sur le montant.",
                    "Vérifier la quantité (métré de référence) et faire corriger l'offre si nécessaire.", "élevée")
            if c.get("flag") == "ecart_fort" and c.get("deviation") is not None:
                d = c["deviation"] * 100
                add("prix", f"{names.get(qid)} : « {row['designation']} » à {_eur(c.get('amount'))}, soit {d:+.0f} % par rapport à la médiane "
                    f"des offres ({_eur(row.get('median'))}).", src,
                    "Prix anormalement bas (risque de prestation incomplète ou d'avenant) ou anormalement élevé." if d < 0
                    else "Prix anormalement élevé sur ce poste.",
                    "Vérifier la cohérence du prix unitaire et le contenu exact de la prestation.", "moyenne", "interprétation")
    for s in summaries:
        if (s.get("variants_ht") or 0) > 0:
            add("variantes", f"{s['company']} propose des variantes ({_eur(s['variants_ht'])} HT) en plus de l'offre de base.",
                {"entreprise": s["company"], "quote_id": s["quote_id"]}, "Une variante peut modifier le périmètre ou la qualité.",
                "Comparer la variante avec l'offre de base, à prestations équivalentes, avant de l'envisager.", "élevée", gravite="info")
    order = {"haute": 0, "moyenne": 1, "info": 2}
    out.sort(key=lambda r: order.get(r["gravite"], 3))
    for i, r in enumerate(out, 1):
        r["id"] = f"R{i:02d}"
    return out
