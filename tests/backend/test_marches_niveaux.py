"""Phase 7 — trois niveaux d'analyse, base de connaissances et scénarios.

Recette du plan : le cas « isolation à 65 / 78 / 85 €/m² » produit, à partir des seules pièces importées, le raisonnement
en trois niveaux attendu par le cahier des charges et sa synthèse. Mesure : tests/reports/recette_trois_niveaux.json.

Garde-fous vérifiés : chaque élément est typé (fait, calcul, interprétation, hypothèse, estimation, recommandation,
validation) et relié à une source réelle (ligne d'offre ou article du CCTP) ; aucune norme ni aucun DTU n'apparaît ;
un complément n'est chiffré que depuis une autre offre ; les sommes des scénarios sont exactes au centime ; les offres,
comparatifs et décisions d'origine ne sont jamais modifiés.
"""
import copy
import json
import re
import sys
from decimal import Decimal

import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "database" / "seeds"))
from cas_isolation_65_78_85 import ATTENDU, generate  # noqa: E402

from ai.analysis import connaissances as K  # noqa: E402
from ai.analysis import scenarios as S  # noqa: E402

REPORT = ROOT / "tests" / "reports" / "recette_trois_niveaux.json"
NORMES = re.compile(r"\b(DTU|NF\s?[A-Z]{0,2}\s?\d|EN\s?\d{3,}|ISO\s?\d{3,})", re.I)


def _post(client, h, path, url, **form):
    with open(path, "rb") as fh:
        field = "files" if "quotes/import" in url else "file"
        return client.post(url, files={field: (path.name, fh.read())}, data=form, headers=h)


@pytest.fixture(scope="module")
def cas(tmp_path_factory):
    out = tmp_path_factory.mktemp("cas_65_78_85")
    return out, generate(out)


@pytest.fixture(scope="module")
def projet(client, cas):
    from conftest import new_agency

    out, m = cas
    a = new_agency(("admin", "viewer"))
    h = a["admin"]
    pid = client.post("/api/projects", json={"code": "ISO", "name": "Cas isolation 65/78/85 (fictif)"}, headers=h).json()["id"]
    lots = {}
    for lt in m["lots"]:
        r = client.post("/api/lots", json={"project_id": pid, "code": lt["code"], "name": lt["name"], "budget": lt["budget"]}, headers=h)
        assert r.status_code == 201, r.text
        lots[lt["code"]] = r.json()
        assert _post(client, h, out / lt["cctp"], "/api/cctp/import", project_id=pid, lot_id=lots[lt["code"]]["id"]).status_code == 201
    for p in m["pieces"]:
        assert client.post("/api/companies", json={"name": p["entreprise"], "siret": p["siret"]}, headers=h).status_code == 201
        r = _post(client, h, out / p["fichier"], "/api/quotes/import", project_id=pid, lot_id=lots[p["lot"]]["id"])
        assert r.status_code == 201, r.text
    cmps = {}
    for code, lt in lots.items():
        r = client.post("/api/comparisons", json={"project_id": pid, "lot_id": lt["id"]}, headers=h)
        assert r.status_code == 201, r.text
        cmps[code] = r.json()
    return {"a": a, "h": h, "pid": pid, "lots": lots, "cmps": cmps}


def _lignes(client, h, pid):
    ids = {}
    for q in client.get(f"/api/quotes?project_id={pid}", headers=h).json():
        for ln in client.get(f"/api/quotes/{q['id']}", headers=h).json()["lines"]:
            ids[ln["id"]] = ln
    return ids


def test_recette_isolation_trois_niveaux(client, projet, cas):
    _, m = cas
    h, pid = projet["h"], projet["pid"]
    lot = projet["lots"]["05"]
    avant = copy.deepcopy(client.get(f"/api/comparisons/{projet['cmps']['05']['id']}", headers=h).json()["result"])
    r = client.get(f"/api/analysis/niveaux?project_id={pid}&lot_id={lot['id']}", headers=h)
    assert r.status_code == 200, r.text
    n = r.json()
    assert n["disponible"] and set(n["vues"]) == {"1", "2", "3", "4"}

    E = {e["id"]: e for e in n["elements"]}
    # ---- niveau 1 : les faits des pièces, chacun relié à son élément
    v1 = n["vues"]["1"]
    assert {o["entreprise"] for o in v1["offres"]} == set(ATTENDU["montants"])
    assert all(o["elements"] and all(i in E for i in o["elements"]) for o in v1["offres"])
    # ---- niveau 3 (montants) : prix annoncé, coût estimé, coût potentiel
    v3 = n["vues"]["3"]
    mt = {x["entreprise"]: x for x in v3["montants"]}
    montants = {k: v["prix_annonce_ht"] for k, v in mt.items()}
    assert montants == ATTENDU["montants"]
    for x in mt.values():
        assert Decimal(str(x["cout_potentiel_ht"])) == Decimal(str(x["cout_estime_ht"])) + Decimal(str(x["complements_chiffres_ht"]))
    assert mt[ATTENDU["moins_disant"]]["non_chiffrables"], "les prestations absentes sans prix ne sont pas inventées"
    # ---- niveau 2 : performances écrites, calculées ou absentes
    v2 = n["vues"]["2"]
    perf = {E[i]["sources"][0]["entreprise"]: E[i] for p in v2["postes"] for i in p["performances"]}
    assert perf["Isolation Alpha SARL"]["type"] == "fait" and "ni la résistance thermique R ni la conductivité" in perf["Isolation Alpha SARL"]["texte"]
    assert perf["Bêta Plâtrerie Ouest"]["type"] == "fait" and "R 3,75" in perf["Bêta Plâtrerie Ouest"]["texte"]
    g = perf["Gamma Écomatériaux"]
    assert g["type"] == "calcul" and ATTENDU["r_calcule_gamma"] in g["texte"] and g["calcul"]["formule"] == "R = e / λ"
    impl = {x["entreprise"]: {i["id"]: i["statut"] for i in x["prestations"]} for x in v2["implicites"]}
    assert impl["Isolation Alpha SARL"]["pare_vapeur"] in ("a_confirmer", "non_identifie")
    assert impl["Bêta Plâtrerie Ouest"]["pare_vapeur"] == "inclus"
    assert impl["Gamma Écomatériaux"]["jonctions_menuiseries"] == "inclus"
    itf = next(x for x in v2["interfaces"] if x["id"] == "isolation_menuiserie")
    calf = next(p for p in itf["points"] if p["id"] == "calfeutrement")
    cotes = {c["lot"][:6]: c for c in calf["cotes"]}
    assert [x["entreprise"] for x in cotes["Lot 05"]["portent"]] == ["Gamma Écomatériaux"]
    assert [x["entreprise"] for x in cotes["Lot 06"]["portent"]] == ["Delta Menuiseries"]
    assert [x["entreprise"] for x in cotes["Lot 06"]["excluent"]] == ["Epsilon Fermetures"]
    # ---- niveau 3 (risques) : probabilité, gravité, prévention
    assert v3["risques"] and all(x.get("probabilite") and x.get("gravite") and x.get("prevention") for x in v3["risques"])
    # ---- vue 4 : la synthèse attendue
    texte = " ".join(p["texte"] for p in n["vues"]["4"]["phrases"])
    for attendu in ATTENDU["synthese"]:
        assert attendu in texte, attendu
    assert texte.startswith(ATTENDU["moins_disant"])

    # ---- traçabilité : chaque élément typé, sourcé, sans norme inventée
    lignes = _lignes(client, h, pid)
    cctp = {c["id"] for c in client.get(f"/api/cctp?project_id={pid}", headers=h).json()} if client.get(
        f"/api/cctp?project_id={pid}", headers=h).status_code == 200 else set()
    sans_source, sources_ok = [], 0
    for e in n["elements"]:
        assert e["type"] in ("fait", "calcul", "interpretation", "hypothese", "estimation", "recommandation", "validation")
        assert not NORMES.search(e["texte"]), e["texte"]
        if e["type"] in ("fait", "calcul") and not e.get("sources"):
            sans_source.append(e["id"])
        for s in e.get("sources") or []:
            if s.get("line_id"):
                assert s["line_id"] in lignes, s
                sources_ok += 1
            elif s.get("document_id") and cctp:
                assert s["document_id"] in cctp or s.get("type") == "cctp", s
    assert not sans_source, f"faits ou calculs sans source : {sans_source}"
    assert not NORMES.search(texte)

    # ---- scénarios livrés d'office
    r = client.get(f"/api/analysis/scenarios?project_id={pid}", headers=h)
    assert r.status_code == 200, r.text
    sc = r.json()
    pre = {x["id"]: x["resultat"] for x in sc["predefinis"]}
    assert set(pre) == {"economique", "equilibre", "qualitatif"}
    eco = pre["economique"]
    l05 = next(x for x in eco["lots"] if x["code"] == "05")
    assert l05["entreprise"] == ATTENDU["moins_disant"] and l05["prix_annonce_ht"] == 16250
    for res in pre.values():
        assert Decimal(str(res["totaux"]["cout_estime_ht"])) == sum(Decimal(str(x["cout_estime_ht"])) for x in res["lots"])
        assert Decimal(str(res["totaux"]["prix_annonce_ht"])) == sum(Decimal(str(x["prix_annonce_ht"])) for x in res["lots"])
        assert res["totaux"]["budget_ht"] == 30000
    assert next(x for x in pre["qualitatif"]["lots"] if x["code"] == "05")["entreprise"] != ATTENDU["moins_disant"]

    # ---- un scénario de l'utilisateur : regrouper, modifier une quantité, hausse de 4 %
    qa = next(o["quote_id"] for o in next(c for c in sc["catalogue"] if c["code"] == "05")["offres"]
              if o["entreprise"] == ATTENDU["moins_disant"])
    poste = next(c for c in sc["catalogue"] if c["code"] == "05")["postes"][0]
    ops = [{"op": "choisir", "lot_id": lot["id"], "quote_id": qa},
           {"op": "quantite", "lot_id": lot["id"], "poste_key": poste["key"], "quantite": 262},
           {"op": "hausse", "taux": 0.04},
           {"op": "ajouter", "lot_id": lot["id"], "designation": "Calfeutrement des menuiseries (devis à obtenir)", "montant": 900}]
    assert client.post("/api/analysis/scenarios", json={"project_id": pid, "name": "A avec calfeutrement", "operations": ops},
                       headers=projet["a"]["viewer"]).status_code == 403
    r = client.post("/api/analysis/scenarios", json={"project_id": pid, "name": "A avec calfeutrement", "base": "equilibre",
                                                    "operations": ops, "reference": "equilibre"}, headers=h)
    assert r.status_code == 201, r.text
    perso = r.json()
    l = next(x for x in perso["resultat"]["lots"] if x["code"] == "05")
    attendu = ((Decimal(262) * Decimal(65) + Decimal(900)) * Decimal("1.04")).quantize(Decimal("0.01"))
    assert Decimal(str(l["prix_annonce_ht"])) == attendu
    assert {a["origine"] for a in l["ajustements"]} == {"calcule", "saisi"}
    assert perso["resultat"]["totaux"]["economie_ht"] is not None
    assert client.post("/api/analysis/scenarios", json={"project_id": pid, "name": "X", "operations": [{"op": "inventer"}]},
                       headers=h).status_code == 422
    cmp = client.get(f"/api/analysis/scenarios/comparer?project_id={pid}&a=economique&b={perso['id']}", headers=h)
    assert cmp.status_code == 200, cmp.text

    # ---- les données d'origine sont intactes
    apres = client.get(f"/api/comparisons/{projet['cmps']['05']['id']}", headers=h).json()["result"]
    assert apres == avant

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps({
        "cas": m["cas"], "verification": "import des pièces (PDF et Excel) → comparatifs des deux lots → trois niveaux → scénarios",
        "synthese": [p["texte"] for p in n["vues"]["4"]["phrases"]],
        "manquants": n["vues"]["4"]["manquants"],
        "niveau_1": {"montants": montants},
        "niveau_2": {"performances": {k: {"type": v["type"], "texte": v["texte"]} for k, v in perf.items()}, "implicites": impl,
                     "interface_calfeutrement": calf},
        "niveau_3": {"montants": mt, "risques": [{k: x.get(k) for k in ("libelle", "entreprise", "probabilite", "gravite")} for x in v3["risques"]]},
        "types": n["types"], "elements": len(n["elements"]), "sources_lignes_verifiees": sources_ok,
        "scenarios": {k: {"totaux": v["totaux"], "lots": [(x["code"], x["entreprise"], x["cout_estime_ht"]) for x in v["lots"]]}
                      for k, v in pre.items()},
        "scenario_utilisateur": {"operations": ops, "lot_05": l, "totaux": perso["resultat"]["totaux"]},
        "base_connaissances": K.charger()["bases"],
        "donnees_origine_inchangees": True, "avertissement": m["avertissement"]}, ensure_ascii=False, indent=2), encoding="utf-8")


def test_lot_sans_comparatif(client, projet):
    h, pid = projet["h"], projet["pid"]
    r = client.post("/api/lots", json={"project_id": pid, "code": "09", "name": "Peinture"}, headers=h).json()
    n = client.get(f"/api/analysis/niveaux?project_id={pid}&lot_id={r['id']}", headers=h).json()
    assert n["disponible"] is False and "comparaison" in n["motif"]
    assert client.get(f"/api/analysis/niveaux?project_id={pid}&lot_id=inconnu", headers=h).status_code == 404


def test_scenario_crud_et_isolement(client, projet):
    from conftest import new_agency

    h, pid = projet["h"], projet["pid"]
    r = client.post("/api/analysis/scenarios", json={"project_id": pid, "name": "Hausse 3 %", "operations": [{"op": "hausse", "taux": 0.03}]},
                    headers=h)
    assert r.status_code == 201
    sid = r.json()["id"]
    assert client.put(f"/api/analysis/scenarios/{sid}", json={"operations": [{"op": "hausse", "taux": 5}]}, headers=h).status_code == 422
    assert client.put(f"/api/analysis/scenarios/{sid}", json={"reference": sid}, headers=h).status_code == 422
    r = client.put(f"/api/analysis/scenarios/{sid}", json={"name": "Hausse 2 %", "operations": [{"op": "hausse", "taux": 0.02}]}, headers=h)
    assert r.status_code == 200 and r.json()["name"] == "Hausse 2 %"
    autre = new_agency(("admin",))["admin"]
    assert client.get(f"/api/analysis/scenarios?project_id={pid}", headers=autre).status_code in (403, 404)
    assert client.delete(f"/api/analysis/scenarios/{sid}", headers=autre).status_code == 404
    assert client.delete(f"/api/analysis/scenarios/{sid}", headers=h).status_code == 200
    assert sid not in [s["id"] for s in client.get(f"/api/analysis/scenarios?project_id={pid}", headers=h).json()["scenarios"]]


def test_moteur_scenarios_pur():
    """Le moteur ne modifie jamais ses entrées et refuse les opérations hors bornes."""
    a = {"indicateurs": [{"quote_id": "A", "montant_calcule_ht": 100, "montant_recale_ht": 120},
                         {"quote_id": "B", "montant_calcule_ht": 150, "montant_recale_ht": 150}],
         "recalage": {"offres": []}, "comparabilite": {"postes": []},
         "lectures": [{"code": "moins_disant", "quote_id": "A", "titre": "Moins-disant"},
                      {"code": "meilleur_equilibre", "quote_id": "B", "titre": "Meilleur équilibre"}]}
    lots = [{"id": "L1", "code": "01", "libelle": "Lot 01", "analyse": a, "summaries": [{"quote_id": "A", "company": "A"},
                                                                                       {"quote_id": "B", "company": "B"}]}]
    gel = copy.deepcopy(lots)
    r = S.calculer(lots, [{"op": "regrouper", "lot_ids": ["L1"], "entreprise": "a"}], base="equilibre")
    assert r["lots"][0]["entreprise"] == "A" and r["totaux"]["cout_estime_ht"] == 120
    assert lots == gel
    with pytest.raises(S.ErreurScenario):
        S.calculer(lots, [{"op": "hausse", "taux": 2}])
    with pytest.raises(S.ErreurScenario):
        S.calculer(lots, [{"op": "choisir", "lot_id": "L1", "quote_id": "Z"}])
    r = S.calculer(lots, [{"op": "retirer", "lot_id": "L1", "poste_key": "x"}])
    assert r["lots"][0]["alertes"]


def test_base_connaissances_sans_norme():
    b = K.charger()
    # l'avertissement de chaque base dit justement qu'elle ne contient ni norme ni DTU : on contrôle le contenu
    brut = json.dumps({k: v for k, v in b.items() if k != "bases"}, ensure_ascii=False)
    assert not NORMES.search(brut)
    assert all(x["statut"] == "proposition" for x in b["bases"])
    for o in b["ouvrages"]:
        assert o["implicites"] and all(i.get("question") for i in o["implicites"])
    assert all(r["prevention"] and r["gravite"] for r in b["risques"].values())


def test_rapports_remplis_par_la_phase_7(client, projet):
    """Les rapports de la phase 6 reprennent la matrice des interfaces, le registre des risques, les dépendances de
    planning, la synthèse croisée et les scénarios simulés, au lieu de la mention « prévu en phase 7 »."""
    import io

    import openpyxl

    h, pid = projet["h"], projet["pid"]
    r = client.post("/api/reports", json={"kind": "analyse_generale", "fmt": "xlsx", "project_id": pid}, headers=h)
    assert r.status_code == 201, r.text
    wb = openpyxl.load_workbook(io.BytesIO(client.get(r.json()["download_url"], headers=h).content), read_only=True)
    texte = " ".join(str(c) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for c in row if c)
    assert "prévu en phase 7" not in texte and "prévus en phase 7" not in texte
    for attendu in ("Calfeutrement périphérique des menuiseries", "Chiffré des deux côtés", "Performance de l'isolant non démontrée",
                    "Scénario économique", "Scénario qualitatif et technique", "A avec calfeutrement"):
        assert attendu in texte, attendu
    # la méthodologie dit qu'aucun DTU n'est cité : on contrôle l'absence de toute référence numérotée (comme en phase 6)
    assert not re.search(r"\bDTU\s*\d|NF\s?[A-Z]{1,2}\s?\d{2}|EN\s\d{3,5}", texte)
    r = client.post("/api/reports", json={"kind": "technique_lot", "fmt": "xlsx", "project_id": pid,
                                          "lot_id": projet["lots"]["05"]["id"]}, headers=h)
    assert r.status_code == 201, r.text
    wb = openpyxl.load_workbook(io.BytesIO(client.get(r.json()["download_url"], headers=h).content), read_only=True)
    texte = " ".join(str(c) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for c in row if c)
    assert "Lot 06 – Menuiseries extérieures" in texte and "Les menuiseries sont posées et calfeutrées avant les doublages" in texte
    assert "présente le prix initial le plus faible" in texte


# --------------------------------------------------------------------------- corrections de la revue (phase 7)
def _lot_pur(ind_a: dict, detail_a: list | None = None):
    a = {"indicateurs": [ind_a, {"quote_id": "B", "montant_calcule_ht": 150, "montant_recale_ht": 150}],
         "recalage": {"offres": [{"quote_id": "A", "detail": detail_a or []}]}, "comparabilite": {"postes": []},
         "lectures": [{"code": "moins_disant", "quote_id": "A", "titre": "Moins-disant"},
                      {"code": "meilleur_equilibre", "quote_id": "A", "titre": "Meilleur équilibre"}]}
    return [{"id": "L1", "code": "01", "libelle": "Lot 01", "analyse": a,
             "summaries": [{"quote_id": "A", "company": "A"}, {"quote_id": "B", "company": "B"}]}]


def test_ajout_au_montant_saisi_remplace_la_valorisation_du_recalage():
    """Revue 1 : le recalage a déjà ajouté 1 200 € ; saisi à 1 000 €, le coût estimé baisse de 200 €, sans double compte."""
    lots = _lot_pur({"quote_id": "A", "montant_calcule_ht": 100, "montant_recale_ht": 1300},
                    [{"key": "calf", "ajoute": True, "montant": 1200, "designation": "Calfeutrement"}])
    r = S.calculer(lots, [{"op": "ajouter", "lot_id": "L1", "poste_key": "calf", "montant": 1000}])
    assert r["totaux"]["cout_estime_ht"] == 1100
    assert r["totaux"]["prix_annonce_ht"] == 1100


def test_saisies_non_numeriques_refusees_proprement(client, projet):
    """Revue 3 et 10 : un taux, un délai ou une référence invalides donnent une erreur lisible (422), jamais une 500."""
    for op in ({"op": "hausse", "taux": "5%"}, {"op": "delai", "lot_id": "L1", "jours": "2 semaines"}, {"op": "hausse", "taux": "nan"}):
        with pytest.raises(S.ErreurScenario):
            S.calculer(_lot_pur({"quote_id": "A", "montant_calcule_ht": 100, "montant_recale_ht": 100}), [op])
    h, pid = projet["h"], projet["pid"]
    for body in ({"operations": [{"op": "hausse", "taux": "5%"}]}, {"reference": ["x"]}, {"reference": "x" * 60},
                 {"reference": "inconnu"}):
        r = client.post("/api/analysis/scenarios/calculer", json={"project_id": pid, **body}, headers=h)
        assert r.status_code == 422, (body, r.status_code, r.text)
        r = client.post("/api/analysis/scenarios", json={"project_id": pid, "name": "X", **body}, headers=h)
        assert r.status_code == 422, (body, r.status_code, r.text)


def test_offre_sans_recalage_reprend_le_prix_annonce():
    """Revue 5 : sans montant recalé, le coût estimé n'est pas 0 € : le prix annoncé est repris, et le scénario le dit."""
    r = S.calculer(_lot_pur({"quote_id": "A", "montant_calcule_ht": 100}), [])
    assert r["totaux"]["cout_estime_ht"] == 100
    assert any("pas de recalage" in a for a in r["lots"][0]["alertes"])


def test_reference_d_une_autre_agence_ni_calculee_ni_nommee(client, projet):
    """Revue 2 : le nom d'un scénario d'une autre agence, ou supprimé, n'est jamais renvoyé."""
    from conftest import new_agency

    h, pid = projet["h"], projet["pid"]
    b = new_agency(("admin",))["admin"]
    pid_b = client.post("/api/projects", json={"code": "AUT", "name": "Autre agence (fictif)"}, headers=b).json()["id"]
    sid_b = client.post("/api/analysis/scenarios", json={"project_id": pid_b, "name": "Nom secret de B"}, headers=b).json()["id"]
    r = client.post("/api/analysis/scenarios/calculer", json={"project_id": pid, "reference": sid_b}, headers=h)
    assert r.status_code == 422 and "Nom secret" not in r.text
    sid = client.post("/api/analysis/scenarios", json={"project_id": pid, "name": "Supprimé"}, headers=h).json()["id"]
    assert client.delete(f"/api/analysis/scenarios/{sid}", headers=h).status_code == 200
    r = client.post("/api/analysis/scenarios/calculer", json={"project_id": pid, "reference": sid}, headers=h)
    assert r.status_code == 422 and "Supprimé" not in r.text
    r = client.post("/api/analysis/scenarios/calculer", json={"project_id": pid, "reference": "economique"}, headers=h).json()
    assert r["reference_nom"] == "Scénario économique"
    assert "non_chiffrables" in r["totaux"] and "risques" in r["totaux"]


def test_base_de_l_agence_l_emporte_et_tolere_un_risque_retire(client, projet, tmp_path, monkeypatch):
    """Revue 6 et 7 : le dossier de l'agence est lu après le dossier livré, quel que soit l'ordre des chemins ; une base
    qui retire un risque, ou qui contient une entrée sans identifiant, ne fait pas échouer les trois niveaux."""
    livre, agence = tmp_path / "z_livre", tmp_path / "a_agence"
    (agence / "connaissances").mkdir(parents=True)
    livre.mkdir()
    src = json.loads((K.DOSSIER / "second_oeuvre.json").read_text(encoding="utf-8"))
    (livre / "second_oeuvre.json").write_text(json.dumps(src), encoding="utf-8")
    perso = copy.deepcopy(src)
    perso["version"] = "agence-1"
    perso["risques"] = [r for r in perso["risques"] if r["id"] != "prix_anormalement_bas"] + [{"libelle": "sans identifiant"}]
    (agence / "connaissances" / "second_oeuvre.json").write_text(json.dumps(perso), encoding="utf-8")
    monkeypatch.setattr(K, "DOSSIER", livre)
    monkeypatch.setenv("ARCHIPEL_DATA_DIR", str(agence))
    K._cache.clear()
    try:
        b = K.charger()
        assert b["bases"][0]["version"] == "agence-1" and "écartée" in b["bases"][0]["avertissement"]
        assert "prix_anormalement_bas" not in b["risques"]
        h, pid = projet["h"], projet["pid"]
        r = client.get(f"/api/analysis/niveaux?project_id={pid}&lot_id={projet['lots']['05']['id']}", headers=h)
        assert r.status_code == 200, r.text
        assert client.post("/api/analysis/scenarios/calculer", json={"project_id": pid}, headers=h).status_code == 200
    finally:
        K._cache.clear()


def test_negation_limitee_a_la_proposition_et_reserves_a_confirmer():
    """Revue 8 : « joints compris, hors lot électricité » n'exclut pas les joints ; une réserve n'est pas une exclusion."""
    assert not K._nie("Doublage BA13 sur ossature, joints et bandes compris, hors lot électricité", "joints")
    assert K._nie("Doublage BA13, joints non compris", "joints")
    ouv = next(o for o in K.charger()["ouvrages"] if any(i["id"] == "joints" for i in o.get("implicites", [])))
    ln = [{"line_id": "l1", "page": 1, "designation": "Doublage BA13 sur ossature, joints et bandes compris, hors lot électricité"}]
    assert next(x for x in K.classer_implicites(ouv, ln) if x["id"] == "joints")["statut"] == "inclus"
    x = next(x for x in K.classer_implicites(ouv, [], reserves=["Traitement des joints sous réserve de l'état des supports"])
             if x["id"] == "joints")
    assert x["statut"] == "a_confirmer" and x["preuve"]["type"] == "reserve"


def test_appariement_verifie_chaque_offre():
    """Revue 9 : une ligne hors référence chiffrée par A en ml et par B en ens : seule A est rattachée au poste en ml."""
    from ai.analysis import decision as Dc

    vide = {"status": "non_renseigne", "designation": None, "unit": None}
    res = {"rows": [
        {"key": "ref", "designation": "Calfeutrement périphérique des menuiseries", "unit": "ml", "cells": {"A": dict(vide), "B": dict(vide)}},
        {"key": "ex", "extra": True, "designation": "Calfeutrement périphérique menuiseries", "unit": None, "cells": {
            "A": {"status": "inclus", "designation": "Calfeutrement périphérique menuiseries", "unit": "ml", "line_id": "a1", "amount": 1200},
            "B": {"status": "inclus", "designation": "Calfeutrement périphérique menuiseries", "unit": "ens", "line_id": "b1", "amount": 450}}}]}
    out, pres = Dc.apparier_par_nature(res)
    assert [p["quote_id"] for p in pres] == ["A"]
    ref = next(r for r in out["rows"] if r["key"] == "ref")
    assert ref["cells"]["A"].get("appariement_presume") and ref["cells"]["B"]["status"] == "non_renseigne"
    ex = next(r for r in out["rows"] if r["key"] == "ex")
    assert ex["cells"]["B"]["status"] == "inclus" and ex["cells"]["A"]["status"] == "non_renseigne"


def test_motif_de_lecture_sans_guillemet_orphelin():
    """Critique 9 : « lecture « Moins-disant » » ne se coupe pas avant le guillemet fermant (espaces insécables)."""
    r = S.calculer(_lot_pur({"quote_id": "A", "montant_calcule_ht": 100, "montant_recale_ht": 100}), [], base="economique")
    motif = r["lots"][0]["motif"]
    assert motif == "lecture «\u00a0Moins-disant\u00a0»", repr(motif)
