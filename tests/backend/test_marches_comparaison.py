"""Phase 3 — comparaison économique et technique.

Recette du plan : le cas « doublages A / B / C » du cahier des charges donne la conclusion attendue, « offres non
comparables en l'état, précisions demandées ». Mesure enregistrée dans tests/reports/recette_doublages_abc.json.

Les tests vérifient aussi les garde-fous : rien n'est inventé (λ, R, normes), R = e / λ seulement si les deux valeurs
sont écrites, pas de non-conformité définitive quand une équivalence reste possible, moins-disant jamais confondu avec
mieux-disant, décision proposée par des règles lisibles et validée par une personne.
"""
import copy
import json
import sys
from decimal import Decimal

import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "database" / "seeds"))
from cas_doublages_abc import ATTENDU, generate as generate_abc  # noqa: E402
from charger_jeu_analyse_marches import charger  # noqa: E402
from jeu_analyse_marches import ENTREPRISES, generate  # noqa: E402

from ai.analysis import decision as DEC  # noqa: E402
from ai.analysis import metres as M  # noqa: E402
from ai.analysis import technique as T  # noqa: E402
from ai.document_analysis.comparator import compare  # noqa: E402

REPORT = ROOT / "tests" / "reports" / "recette_doublages_abc.json"
ART_ABC = {"article": "12.1", "title": "Doublages isolants des murs de façade", "page": 1, "document_id": "cctp",
           "text": "Doublage isolant posé sur ossature métallique, parement en plaque de plâtre BA13, avec pare-vapeur. "
                   "Résistance thermique de l'isolant R ≥ 3,7 m².K/W."}
ART_05 = {"article": "5.1", "title": "Doublages des murs extérieurs", "page": 1, "document_id": "cctp",
          "text": "Doublage en laine minérale de 120 mm, résistance thermique R ≥ 3,7 m².K/W, posé sur ossature métallique "
                  "avec pare-vapeur. Les isolants PSE collés ne sont pas admis."}


def _q(i, comp, lines, **kw):
    out_lines, tot = [], Decimal("0")
    for n, (des, pu, qty, *rest) in enumerate(lines):
        unit = rest[0] if rest else "m²"
        amount = (Decimal(str(pu)) * Decimal(str(qty))).quantize(Decimal("0.01"))
        tot += amount
        out_lines.append({"id": f"{i}-{n}", "code": None, "designation": des, "unit": unit, "quantity": qty, "unit_price": pu,
                          "total": float(amount), "amount": float(amount), "status": "inclus", "vat_rate": 20, "page": 1 + n})
    return {"id": i, "company": comp, "computed": {"total_ht": float(tot), "total_ttc": float(tot * Decimal("1.2"))},
            "anomalies": [], "exclusions": [], "reserves": [], "delay_days": None, "lines": out_lines, **kw}


def _abc():
    return [_q("A", "Entreprise A", [("Doublage 100 mm laine minérale", 65, 250)]),
            _q("B", "Entreprise B", [("Doublage 120 mm laine minérale", 72, 250)]),
            _q("C", "Entreprise C", [("Doublage 140 mm isolant biosourcé", 89, 250)])]


def _analyse(quotes, cctp=None, reference=None, **kw):
    res = compare(quotes, reference or [], cctp or [])
    return res, DEC.analyser(res, quotes, cctp or [], lot_label="Lot d'essai", **kw)


# =========================================================================== calculs déterministes
def test_resistance_thermique_e_sur_lambda():
    assert T.resistance_thermique(140, 0.035) == 4.0
    assert T.resistance_thermique(120, 0.032) == 3.75
    with pytest.raises(ValueError):
        T.resistance_thermique(0, 0.035)
    with pytest.raises(ValueError):
        T.resistance_thermique(100, 0)


def test_rien_n_est_invente():
    """Une épaisseur seule ne donne ni λ ni R : aucune valeur « usuelle » n'est supposée."""
    c = T.caracteristiques("Doublage 100 mm laine minérale")
    assert c.valeurs["epaisseur"]["valeur"] == 100
    assert c.materiau["famille"] == "laine_minerale"
    assert c.r is None and "lambda" not in c.valeurs and "r_thermique" not in c.valeurs
    c = T.caracteristiques("Doublage 140 mm isolant biosourcé")
    assert c.materiau["famille"] == "biosource" and c.r is None


def test_r_calcule_seulement_si_e_et_lambda_ecrits():
    c = T.caracteristiques("Doublage fibre de bois 120 mm λ 0,032 sur ossature")
    assert c.r == {"valeur": 3.75, "origine": "calcule", "detail": c.r["detail"]} and "e / λ" in c.r["detail"]
    # R écrit et cohérent avec e / λ : pas d'alerte ; incohérent : alerte, sans corriger la valeur écrite
    assert not T.caracteristiques("Laine de verre 120 mm λ 0,032 R 3,75").alertes
    inco = T.caracteristiques("Laine de verre 120 mm λ 0,032 R 4,5")
    assert inco.r["origine"] == "ecrit" and inco.r["valeur"] == 4.5 and "incohérent" in inco.alertes[0]
    # garde-fou de lecture : λ hors plage plausible n'est pas utilisé
    bad = T.caracteristiques("Isolant 120 mm λ 32")
    assert bad.r is None and "hors de la plage" in bad.alertes[0]


def test_prescriptions_du_cctp_lues_avec_leur_texte():
    p = T.prescriptions(ART_05)
    r = next(v for v in p["valeurs"] if v["critere"] == "r_thermique")
    assert (r["operateur"], r["valeur"]) == (">=", 3.7) and "R ≥ 3,7" in r["texte"]
    assert next(v for v in p["valeurs"] if v["critere"] == "epaisseur")["valeur"] == 120
    assert p["materiau"]["famille"] == "laine_minerale" and p["pose"]["id"] == "ossature"
    assert [a["id"] for a in p["accessoires"]] == ["pare_vapeur"]
    ex = p["exclusions"][0]
    assert ex["materiau"]["famille"] == "polystyrene_expanse" and ex["pose"]["id"] == "colle"
    assert "PSE collés ne sont pas admis" in ex["texte"]


def test_pas_de_non_conformite_definitive_si_equivalence_possible():
    ln = lambda d: {"designation": d, "page": 3, "line_id": "l1", "code": "5.1"}  # noqa: E731
    # matériau différent : équivalence possible, jamais « non conforme »
    bio = T.confronter(ART_05, ln("Doublage fibre de bois 140 mm sur ossature avec pare-vapeur"))
    assert bio["etat"] != "non_conforme_presume"
    assert next(c for c in bio["controles"] if c["critere"] == "materiau")["etat"] == "equivalence_possible"
    # épaisseur inférieure, R inconnu : à clarifier, avec la question sur R et λ
    a = T.confronter(ART_05, ln("Doublage 100 mm laine minérale"))
    assert a["etat"] == "a_clarifier" and T.Q_PERFORMANCE in a["questions"]
    assert next(c for c in a["controles"] if c["critere"] == "epaisseur")["etat"] == "equivalence_possible"
    # R calculé inférieur : à clarifier (le calcul ne vaut pas la valeur certifiée)
    calc = T.confronter(ART_05, ln("Doublage laine minérale 120 mm λ 0,035 sur ossature avec pare-vapeur"))
    rc = next(c for c in calc["controles"] if c["critere"] == "r_thermique")
    assert rc["etat"] == "a_clarifier" and rc["ecart"]["valeur"] == pytest.approx(3.43 - 3.7)
    # solution expressément exclue et R écrit inférieur : non-conformité PRÉSUMÉE, à confirmer
    pse = T.confronter(ART_05, ln("Doublage collé PSE 100 mm R 3,15"))
    assert pse["etat"] == "non_conforme_presume"
    assert {c["critere"] for c in pse["controles"] if c["etat"] == "non_conforme_presume"} == {"r_thermique", "exclusion"}
    assert all("confirmer" in c["explication"] for c in pse["controles"] if c["etat"] == "non_conforme_presume")
    # prescription retrouvée (page) et proposition retrouvée (page) sont rendues avec l'écart calculé
    ok = T.confronter(ART_05, ln("Doublage laine minérale 120 mm R 3,7 sur ossature avec pare-vapeur"))
    assert ok["etat"] == "conforme_apparent" and ok["prescription"]["page"] == 1 and ok["proposition"]["page"] == 3
    assert next(c for c in ok["controles"] if c["critere"] == "r_thermique")["ecart"]["valeur"] == 0


# =========================================================================== recette : doublages A / B / C (moteur)
@pytest.mark.parametrize("avec_cctp", [False, True])
def test_doublages_abc_offres_non_comparables(avec_cctp):
    quotes = _abc()
    _, a = _analyse(quotes, [ART_ABC] if avec_cctp else [])
    comp = a["comparabilite"]
    assert comp["conclusion"] == ATTENDU["conclusion"] and comp["libelle"] == ATTENDU["libelle"]
    poste = comp["postes"][0]
    assert len(poste["offres"]) == 3  # C est rattachée au même poste malgré un libellé différent (présumé, à confirmer)
    assert a["appariements_presumes"] and a["appariements_presumes"][0]["quote_id"] == "C"
    assert {m["code"] for m in poste["motifs"] if m["bloquant"]} >= {"materiau", "epaisseur", "performance"}
    # les 13 points d'examen sont rendus pour chaque offre, avec ce qui est écrit (ou « non renseigné »)
    pts = poste["points_examen"]["A"]
    assert len(pts) == 13 and {p["point"]: p["renseigne"] for p in pts}["r_thermique"] is False
    # décision : à départager, la règle de comparabilité est lisible
    d = a["decision_proposee"]
    assert d["statut"] == ATTENDU["decision"] and d["quote_id"] is None
    assert d["regles"][0]["code"] == "comparabilite" and "non comparables en l'état" in d["regles"][0]["texte"]
    # A n'est pas déclarée meilleure parce qu'elle est la moins chère : le moins-disant est nommé comme tel
    lect = {x["code"]: x for x in a["lectures"]}
    assert list(lect) == ["moins_disant", "plus_conforme", "plus_complet", "moins_risque", "meilleur_equilibre"]
    assert lect["moins_disant"]["entreprise"] == "Entreprise A"
    assert "n'est pas le mieux-disant" in lect["moins_disant"]["explication"]
    assert lect["meilleur_equilibre"]["confiance"]["niveau"] == "faible"
    assert all("provisoire" in x["explication"] for x in a["lectures"] if x["explication"] and x["code"] != "plus_conforme" or avec_cctp)
    # des précisions sont demandées à chaque entreprise, dont R et λ
    dem = {x["entreprise"]: x for x in a["demandes"]}
    assert set(dem) == {"Entreprise A", "Entreprise B", "Entreprise C"}
    for x in dem.values():
        assert len(x["questions"]) >= ATTENDU["questions_par_entreprise_min"]
        assert any(q["texte"] == T.Q_PERFORMANCE for q in x["questions"])
        assert "ne préjugent pas" in x["courrier"]
    if avec_cctp:
        art = a["cctp"][0]
        assert art["page"] == 1 and all(c["proposition"]["page"] == 1 for c in art["offres"].values())
        assert all(c["etat"] != "non_conforme_presume" for c in art["offres"].values())
        assert any("équivalence" in q["texte"] or "R" in q["texte"] for q in dem["Entreprise C"]["questions"])


def test_doublages_complets_deviennent_comparables():
    """Avec R écrit, même mode de pose et même parement, les offres se comparent : la décision peut être proposée."""
    des = "Doublage {} 120 mm R 3,7 sur ossature, plaque BA13, avec pare-vapeur"
    quotes = [_q("A", "Entreprise A", [(des.format("laine minérale"), 64, 250)]),
              _q("B", "Entreprise B", [(des.format("laine de verre"), 72, 250)])]
    _, a = _analyse(quotes, [ART_ABC])
    assert a["comparabilite"]["conclusion"] == "comparables"
    assert all(c["etat"] == "conforme_apparent" for c in a["cctp"][0]["offres"].values())
    d = a["decision_proposee"]
    assert d["statut"] == "retenir" and d["entreprise"] == "Entreprise A"
    assert [r["code"] for r in d["regles"]] == ["aucune_reserve"]
    # la même entreprise en tête de plusieurs lectures : chaque lecture la nomme quand même
    lect = {x["code"]: x for x in a["lectures"]}
    assert lect["moins_disant"]["entreprise"] == lect["meilleur_equilibre"]["entreprise"] == "Entreprise A"
    assert lect["plus_conforme"]["ex_aequo"] == ["Entreprise A", "Entreprise B"]


def test_r_different_comparable_sous_reserve_et_ecart_de_prix_a_departager():
    quotes = [_q("A", "Entreprise A", [("Doublage laine de roche 120 mm R 3,7 sur ossature", 70, 100)]),
              _q("B", "Entreprise B", [("Doublage laine de roche 140 mm R 4,35 sur ossature", 72, 100)])]
    _, a = _analyse(quotes)
    assert a["comparabilite"]["postes"][0]["verdict"] == "comparable_sous_reserve"
    assert {m["code"] for m in a["comparabilite"]["postes"][0]["motifs"]} == {"epaisseur", "r_different"}
    d = a["decision_proposee"]
    assert d["statut"] == "a_departager" and any(r["code"] == "ecart_prix" and "< 5 %" in r["texte"] for r in d["regles"])


def test_autres_ouvrages_caracteristique_differente():
    quotes = [_q("A", "Maçon A", [("Voile béton C25/30 ép. 20 cm", 150, 40)]),
              _q("B", "Maçon B", [("Voile béton C20/25 ép. 20 cm", 135, 40)])]
    _, a = _analyse(quotes)
    p = a["comparabilite"]["postes"][0]
    assert p["famille"] == "generique" and p["verdict"] == "non_comparable_en_l_etat"
    assert any(m["code"] == "classe_beton" and m["bloquant"] for m in p["motifs"])


def test_unite_differente_non_comparable():
    quotes = [_q("A", "A", [("Plinthes bois", 12, 80, "ml")]), _q("B", "B", [("Plinthes bois", 30, 32, "m²")])]
    _, a = _analyse(quotes)
    assert a["comparabilite"]["postes"][0]["verdict"] == "non_comparable_en_l_etat"


# =========================================================================== croisé des métrés et recalage
def _res(ref_q, qtys, pus=None, has_ref=True, unit="m2", est=None):
    pus = pus or [10] * len(qtys)
    cells = {}
    for i, (q, pu) in enumerate(zip(qtys, pus)):
        if q is None:
            cells[f"q{i}"] = {"status": "non_renseigne", "quantity": None, "unit_price": None, "amount": None, "unit": None}
        else:
            cells[f"q{i}"] = {"status": "inclus", "quantity": q, "unit_price": pu, "amount": round(q * pu, 2), "unit": unit,
                              "line_id": f"l{i}"}
    return {"has_reference": has_ref, "summaries": [{"quote_id": f"q{i}", "company": f"E{i}",
                                                      "total_ht": sum(c["amount"] or 0 for k, c in cells.items() if k == f"q{i}")}
                                                     for i in range(len(qtys))],
            "rows": [{"key": "r1", "code": "1", "designation": "Poste", "unit": unit, "quantity": ref_q,
                      "estimated_unit_price": est, "cells": cells}]}


@pytest.mark.parametrize("ref,qtys,diag", [
    (160, [185, 185, 185, 185], "metre_reference_a_verifier"),
    (42, [42, 42, 24, 42], "ecart_isole"),
    (100, [100, 130, 100, 130], "ecarts_partages"),
    (100, [100, 103, 98], "ok"),
    (100, [130], "une_seule_offre"),
])
def test_croise_des_metres(ref, qtys, diag):
    c = M.croise_metres(_res(ref, qtys))
    p = c["postes"][0]
    assert p["diagnostic"] == diag and p["libelle"] == M.DIAGNOSTICS[diag]
    if diag == "ecart_isole":
        assert p["isolees"] == ["q2"]


def test_croise_sans_metre_de_reference():
    c = M.croise_metres(_res(None, [185, 185, 120], has_ref=False))
    assert c["postes"][0]["quantite_reference"] == 185 and c["postes"][0]["diagnostic"] == "ecart_isole"
    assert "médiane" in c["limite"]


def test_recalage_deterministe_et_source():
    r = _res(160, [185, 150, None], pus=[46, 50, None], est=47)
    rec = {o["quote_id"]: o for o in M.recaler(r)["offres"]}
    assert rec["q0"]["montant_recale_ht"] == 7360.0            # 160 × 46
    assert rec["q1"]["montant_recale_ht"] == 8000.0            # 160 × 50
    assert rec["q2"]["montant_recale_ht"] == 7680.0            # poste omis : 160 × médiane(46 ; 50) = 160 × 48
    assert rec["q2"]["montant_ajoute_ht"] == 7680.0 and "PU médian des autres offres" in rec["q2"]["detail"][0]["base"]
    assert rec["q0"]["detail"][0]["provenance"] == "calcule" and rec["q2"]["detail"][0]["provenance"] == "estime"
    b = M.budgets(r, M.recaler(r))
    assert b["plancher"]["entreprise"] == "E2" or b["plancher"]["montant_ht"] == min(s["total_ht"] for s in r["summaries"] if s["total_ht"])
    assert b["probable"]["montant_ht"] == 7360.0 and b["probable"]["fourchette"] == [7360.0, 8000.0]


def test_recalage_sans_base_ne_chiffre_rien():
    r = _res(10, [None, None], pus=[None, None])
    rec = M.recaler(r)["offres"]
    assert all(o["postes_non_valorisables"] == 1 and o["montant_recale_ht"] == 0 for o in rec)
    assert rec[0]["detail"][0]["montant"] is None and rec[0]["detail"][0]["provenance"] == "non_disponible"


def test_analyse_ne_modifie_pas_le_resultat_du_comparateur():
    quotes = _abc()
    res = compare(quotes, [], [])
    avant = copy.deepcopy(res)
    DEC.analyser(res, quotes, [])
    assert res == avant


# =========================================================================== recette par l'API
@pytest.fixture(scope="module")
def abc(tmp_path_factory):
    out = tmp_path_factory.mktemp("cas_abc")
    return out, generate_abc(out)


def _post(client, h, path, url, **form):
    with open(path, "rb") as fh:
        field = "files" if "quotes/import" in url else "file"
        return client.post(url, files={field: (path.name, fh.read())}, data=form, headers=h)


def test_recette_doublages_abc_par_api(client, abc):
    from conftest import new_agency

    out, m = abc
    a = new_agency(("admin", "viewer"))
    h = a["admin"]
    pid = client.post("/api/projects", json={"code": "ABC", "name": "Cas doublages A/B/C (fictif)"}, headers=h).json()["id"]
    lot = client.post("/api/lots", json={"project_id": pid, "code": m["lot"]["code"], "name": m["lot"]["name"]}, headers=h).json()
    for p in m["pieces"]:  # comme le chargeur du jeu : les entreprises existent dans l'annuaire, avec leur SIRET
        assert client.post("/api/companies", json={"name": p["entreprise"], "siret": p["siret"]}, headers=h).status_code == 201
    r = _post(client, h, out / m["cctp"]["fichier"], "/api/cctp/import", project_id=pid, lot_id=lot["id"])
    assert r.status_code == 201, r.text
    for p in m["pieces"]:
        r = _post(client, h, out / p["fichier"], "/api/quotes/import", project_id=pid, lot_id=lot["id"])
        assert r.status_code == 201, r.text
    r = client.post("/api/comparisons", json={"project_id": pid, "lot_id": lot["id"]}, headers=h)
    assert r.status_code == 201, r.text
    cmp = r.json()
    am = cmp["result"]["analyse_marche"]
    d = am["decision_proposee"]
    lect = {x["code"]: x for x in am["lectures"]}
    art = am["cctp"][0]
    mesure = {
        "cas": m["cas"], "attendu": m["attendu"],
        "obtenu": {"conclusion": am["comparabilite"]["conclusion"], "libelle": am["comparabilite"]["libelle"],
                   "explication": am["comparabilite"]["explication"], "decision": d["statut"],
                   "regles": [x["texte"] for x in d["regles"]],
                   "moins_disant": lect["moins_disant"]["entreprise"],
                   "lectures": {k: {"entreprise": v["entreprise"], "ex_aequo": v["ex_aequo"], "confiance": v["confiance"]["niveau"]}
                                for k, v in lect.items()},
                   "budgets": {"plancher": am["budgets"]["plancher"]["montant_ht"], "probable": am["budgets"]["probable"]["montant_ht"]},
                   "cctp": {"article": art["article"], "page": art["page"],
                            "offres": {c["proposition"]["designation"]: {"etat": c["etat"], "page": c["proposition"]["page"]}
                                       for c in art["offres"].values() if c["proposition"]}},
                   "questions": {x["entreprise"]: [q["texte"] for q in x["questions"]] for x in am["demandes"]}},
        "pieces": [p["fichier"] for p in m["pieces"]],
        "verification": "import des pièces (PDF et Excel) → extraction → classement par lot → comparatif → vue de décision",
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(mesure, ensure_ascii=False, indent=2), encoding="utf-8")
    assert am["comparabilite"]["conclusion"] == ATTENDU["conclusion"]
    assert am["comparabilite"]["libelle"] == ATTENDU["libelle"]
    assert d["statut"] == ATTENDU["decision"]
    assert lect["moins_disant"]["entreprise"] == ATTENDU["moins_disant"]
    assert am["budgets"]["plancher"]["montant_ht"] == 16250
    assert len(am["demandes"]) == 3 and all(len(x["questions"]) >= 2 for x in am["demandes"])
    assert art["page"] == 1 and all(c["proposition"] and c["proposition"]["page"] for c in art["offres"].values())
    assert all(c["etat"] != "non_conforme_presume" for c in art["offres"].values())

    # ---- validation de la décision par une personne
    cid = cmp["id"]
    url = f"/api/analysis/comparatifs/{cid}/decision"
    assert client.post(url, json={"statut": "a_departager", "confirmer": True}, headers=a["viewer"]).status_code == 403
    assert client.post(url, json={"statut": "a_departager"}, headers=h).status_code == 422          # confirmation exigée
    qa = next(s["quote_id"] for s in cmp["result"]["summaries"] if s["company"] == ATTENDU["moins_disant"])
    r = client.post(url, json={"statut": "retenir", "quote_id": qa, "confirmer": True}, headers=h)
    assert r.status_code == 422 and "motif" in r.json()["detail"]                                     # s'écarte de la proposition
    r = client.post(url, json={"statut": "a_departager", "confirmer": True, "motif": ""}, headers=h)
    assert r.status_code == 200, r.text
    dec = r.json()
    assert dec["etat"] == "validee" and dec["par_nom"] and dec["le"] and len(dec["versions"]) == 3
    assert client.post(url, json={"statut": "a_departager", "confirmer": True}, headers=h).status_code == 409
    rv = f"/api/analysis/comparatifs/{cid}/decision/rouvrir"
    assert client.post(rv, json={}, headers=h).status_code == 422
    r = client.post(rv, json={"motif": "Précisions reçues des entreprises"}, headers=h)
    assert r.status_code == 200 and r.json()["etat"] == "rouverte" and len(r.json()["historique"]) == 2
    r = client.post(url, json={"statut": "retenir_sous_reserve", "quote_id": qa, "confirmer": True,
                               "motif": "R et λ communiqués par écrit : offre conforme sous réserve"}, headers=h)
    assert r.status_code == 200 and r.json()["budget_retenu_ht"] == 16250.0 and r.json()["ecart_proposition"] is True
    # journal d'activité
    logs = client.get(f"/api/audit?project_id={pid}", headers=h)
    if logs.status_code == 200:
        assert any(x.get("action") == "decision" for x in (logs.json() if isinstance(logs.json(), list) else logs.json().get("items", [])))
    # une nouvelle pièce du lot ne modifie pas la décision : elle est signalée
    p0 = m["pieces"][0]
    _post(client, h, out / p0["fichier"], "/api/quotes/import", project_id=pid, lot_id=lot["id"])
    g = client.get(f"/api/comparisons/{cid}", headers=h).json()
    assert g["result"]["decision"]["etat"] == "validee"
    assert g["apres_decision"] and "Nouvelle pièce reçue après la décision" in g["apres_decision"][0]
    # budget du projet : plancher, probable, retenu
    b = client.get(f"/api/analysis/budget?project_id={pid}", headers=h).json()
    assert b["totaux"]["plancher_ht"] == 16250.0 and b["totaux"]["retenu_ht"] == 16250.0 and b["lots"][0]["decision"]


# =========================================================================== jeu fictif complet
@pytest.fixture(scope="module")
def jeu_charge(client, tmp_path_factory):
    from conftest import new_agency

    out = tmp_path_factory.mktemp("jeu_am_p3")
    m = generate(out)
    a = new_agency(("admin",))
    rep = charger(client, a["admin"], out)
    with open(out / m["devis_tce"]["fichier"], "rb") as fh:
        r = client.post("/api/quotes/import", files={"files": (m["devis_tce"]["fichier"], fh.read())},
                        data={"project_id": rep["project_id"]}, headers=a["admin"])
    rep["tce_quote_id"] = r.json()[0]["quote"]["id"]
    return a, rep, m


def _comparer(client, h, pid, lot_id, ids=None):
    body = {"project_id": pid, "lot_id": lot_id}
    if ids:
        body["quote_ids"] = ids
    r = client.post("/api/comparisons", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_jeu_lot05_metre_suspect_et_pse(client, jeu_charge):
    a, rep, m = jeu_charge
    h = a["admin"]
    cmp = _comparer(client, h, rep["project_id"], rep["lots"]["05"])
    am = cmp["result"]["analyse_marche"]
    p51 = next(p for p in am["metres"]["postes"] if p["code"] == "5.1")
    assert p51["diagnostic"] == "metre_reference_a_verifier"   # DPGF 160 m², toutes les offres 185 m²
    art = next(x for x in am["cctp"] if x["article"] == "5.1")
    pse = ENTREPRISES["05"][2]
    etats = {cmp_s["company"]: art["offres"][cmp_s["quote_id"]]["etat"] for cmp_s in cmp["result"]["summaries"]}
    assert etats[pse] == "non_conforme_presume"
    assert all(e != "non_conforme_presume" for c, e in etats.items() if c != pse)
    d = am["decision_proposee"]
    assert d["candidate"]["entreprise"] != pse or d["statut"] == "a_departager"
    # seule l'offre qui s'écarte de la majorité (PSE collé) doit justifier son matériau et son mode de pose
    dem = {x["entreprise"]: [q["texte"] for q in x["questions"]] for x in am["demandes"]}
    assert any(t.startswith("Justifier les performances du matériau") for t in dem[pse])
    assert any(t.startswith("Confirmer le mode de pose") for t in dem[pse])
    for comp, qs in dem.items():
        if comp != pse:
            assert not any(t.startswith(("Justifier les performances du matériau", "Confirmer le mode de pose")) for t in qs), comp
    # le recalage neutralise l'écart de métré : 160 m² × PU pour tout le monde sur le poste 5.1
    for o in am["recalage"]["offres"]:
        l51 = next(x for x in o["detail"] if x["designation"].startswith("Doublage"))
        assert "quantité de référence (DPGF) 160" in l51["base"]


def test_jeu_lot02_ecart_isole(client, jeu_charge):
    a, rep, m = jeu_charge
    cmp = _comparer(client, a["admin"], rep["project_id"], rep["lots"]["02"])
    am = cmp["result"]["analyse_marche"]
    p23 = next(p for p in am["metres"]["postes"] if p["code"] == "2.3")
    assert p23["diagnostic"] == "ecart_isole"
    names = {s["quote_id"]: s["company"] for s in cmp["result"]["summaries"]}
    assert [names[q] for q in p23["isolees"]] == [ENTREPRISES["02"][3]]
    dem = next(x for x in am["demandes"] if x["entreprise"] == ENTREPRISES["02"][3])
    assert any(q["theme"] == "metre" for q in dem["questions"])


def test_devis_tce_compare_pour_sa_part_du_lot(client, jeu_charge):
    a, rep, m = jeu_charge
    h = a["admin"]
    pid = rep["project_id"]
    lot = rep["lots"]["05"]
    lot_quotes = [q["id"] for q in client.get(f"/api/quotes?project_id={pid}", headers=h).json()
                  if q.get("lot_id") == lot][:2]
    cmp = _comparer(client, h, pid, lot, lot_quotes + [rep["tce_quote_id"]])
    tce = next(s for s in cmp["result"]["summaries"] if s["quote_id"] == rep["tce_quote_id"])
    tce_lines = client.get(f"/api/quotes/{rep['tce_quote_id']}", headers=h).json()["lines"]
    attendu = sum((Decimal(str(ln["total_ht"])) for ln in tce_lines if ln.get("lot_id") == lot and ln.get("total_ht") is not None), Decimal("0"))
    assert attendu > 0
    assert Decimal(str(tce["total_ht"])) == attendu.quantize(Decimal("0.01"))
    assert any("seules les lignes du lot sont comparées" in w for w in cmp["result"]["warnings"])


def test_budget_du_projet(client, jeu_charge):
    a, rep, m = jeu_charge
    h = a["admin"]
    b = client.get(f"/api/analysis/budget?project_id={rep['project_id']}", headers=h).json()
    assert b["lots"] and b["totaux"]["probable_ht"] >= b["totaux"]["plancher_ht"] > 0 or b["totaux"]["probable_ht"] > 0
    assert all(x["budgets"]["plancher"] and x["budgets"]["probable"] for x in b["lots"])
    assert "Cumul des moins-disants" in b["definitions"]["plancher"]
