"""Phase 4 — factures, situations et répartition multi-lots.

Recette du plan : la facture plomberie + chauffage du jeu fictif est répartie entre ses lots ; les chevauchements sont
signalés. Mesure enregistrée dans tests/reports/recette_factures_multi_lots.json.

Les tests vérifient aussi les garde-fous : une facture qui couvre plusieurs lots n'est jamais affectée en entier à un
seul lot ; aucun écart n'est qualifié d'irrégulier (tout est « à examiner ») ; le document original n'est pas modifié ;
les calculs sont déterministes et chaque montant est vérifiable.
"""
import json
import sys
from decimal import Decimal

import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "database" / "seeds"))
from charger_jeu_analyse_marches import charger  # noqa: E402
from jeu_analyse_marches import generate  # noqa: E402

from ai.analysis import factures as F  # noqa: E402

REPORT = ROOT / "tests" / "reports" / "recette_factures_multi_lots.json"
LOTS = {"L07": {"code": "07", "name": "Plomberie"}, "L08": {"code": "08", "name": "Chauffage"}}


def _ln(pos, des, q, pu, tot=None, vat="10", lot=None, code=None, unit="u", **kw):
    tot = tot if tot is not None else str(Decimal(str(q)) * Decimal(str(pu)))
    return {"position": pos, "code": code or str(pos + 1), "designation": des, "quantity": str(q), "unit": unit,
            "unit_price": str(pu), "total_ht": str(tot), "vat_rate": vat, "page": 1, "lot_id": lot, **kw}


def _msgs(alertes):
    return " ".join(a["message"] + " " + (a.get("action") or "") for a in alertes).lower()


# =========================================================================== moteur (fonctions pures)
def test_calculs_de_la_piece():
    lines = [_ln(0, "Radiateurs", 10, 398), _ln(1, "Réseau cuivre", 90, 37, tot="3300")]
    a = F.controler_calculs(lines, {"ht": "7280", "tva": "800", "ttc": "8000"})
    codes = {x["code"] for x in a}
    assert codes == {"calcul_ligne", "tva", "ttc"}
    ligne = next(x for x in a if x["code"] == "calcul_ligne")
    assert ligne["lignes"] == [1] and ligne["valeurs"] == {"attendu": "3330.00", "ecrit": "3300.00"}
    tva = next(x for x in a if x["code"] == "tva")
    assert tva["valeurs"]["attendu"] == "728.00"  # 10 % × 7 280,00 lus sur la pièce
    # pièce juste : aucune alerte
    ok = [_ln(0, "Radiateurs", 10, 398), _ln(1, "Réseau cuivre", 90, 37)]
    assert F.controler_calculs(ok, {"ht": "7310", "tva": "731", "ttc": "8041"}) == []
    # total HT différent de la somme des lignes
    assert [x["code"] for x in F.controler_calculs(ok, {"ht": "7400"})] == ["total_ht"]


def test_ventilation_multi_lots_jamais_un_seul_lot():
    lines = [_ln(0, "Salles d'eau", 2, 2480, lot="L07"), _ln(1, "Évacuations", 60, 33, lot="L07"),
             _ln(2, "Radiateurs", 10, 398, lot="L08"), _ln(3, "Réseau cuivre", 90, 37, lot="L08")]
    v = F.ventiler(lines, LOTS)
    assert v["multi_lots"] and v["complete"] and v["nombre_lots"] == 2
    assert {p["lot_id"]: (p["ht"], p["tva"], p["ttc"], p["lignes"]) for p in v["par_lot"]} == {
        "L07": ("6940.00", "694.00", "7634.00", [0, 1]), "L08": ("7310.00", "731.00", "8041.00", [2, 3])}
    # une ligne sans lot n'est rattachée à rien : la pièce n'est pas complète
    lines[3]["lot_id"] = None
    v = F.ventiler(lines, LOTS)
    assert not v["complete"] and v["non_ventile"]["lignes"] == [3] and v["non_ventile"]["ht"] == "3330.00"


def test_rapprochement_et_ecarts_a_examiner():
    contrat = [{"piece_id": "M", "piece": "Marché M-1", "code": "8.1", "designation": "Radiateurs à eau chaude en acier",
                "unit": "u", "quantity": "40", "unit_price": "390"},
               {"piece_id": "M", "piece": "Marché M-1", "code": "7.3", "designation": "Salles d'eau complètes (receveur, paroi, lavabo, WC)",
                "unit": "u", "quantity": "8", "unit_price": "2650"}]
    lines = [_ln(0, "Radiateurs à eau chaude en acier", 10, 398), _ln(1, "Salles d'eau complètes – 2 logements", 2, 2480),
             _ln(2, "Reprise de seuil de porte d'entrée", 1, 1240, unit="ft")]
    r = F.rapprocher(lines, contrat)
    assert [x["correspondance"]["code"] if x["correspondance"] else None for x in r] == ["8.1", "7.3", None]
    deja = {F.cle_contrat(contrat[0]): Decimal("35")}
    a = F.controler_contrat(lines, r, base="marche", deja=deja)
    codes = sorted(x["code"] for x in a)
    assert codes == ["hors_pieces_contractuelles", "prix_superieur", "quantite_depassee"]
    q = next(x for x in a if x["code"] == "quantite_depassee")
    assert q["valeurs"] == {"cumul": "45", "contrat": "40"} and "dont 35" in q["message"]
    hors = next(x for x in a if x["code"] == "hors_pieces_contractuelles")
    assert "à examiner" in hors["message"].lower() and "ordre de service" in hors["action"]
    assert "irrégul" not in _msgs(a) and "irregul" not in _msgs(a)
    # sans marché : comparaison indicative avec le devis, au niveau « info », et c'est dit
    a2 = F.controler_contrat(lines, r, base="devis")
    assert {x["niveau"] for x in a2} == {"info"} and "aucun marché enregistré" in _msgs(a2)
    # une ligne d'avancement global n'est pas rapprochée poste par poste
    g = F.rapprocher([_ln(0, "Avancement cumulé 70 % du marché et de l'avenant n° 1", 1, 1000, unit="ft")], contrat)
    assert g[0]["globale"] and F.controler_contrat([], g, base="marche") == []


def test_situations():
    s1 = {"id": "s1", "numero": 1, "label": "Situation n° 1", "ht": "14827.12",
          "mentions": {"montant_cumule": {"valeur": "14827.12", "page": 1}, "cumul_anterieur": {"valeur": "0", "page": 1}}}
    s2 = {"id": "s2", "numero": 2, "label": "Situation n° 2", "ht": "16827.12",
          "mentions": {"montant_cumule": {"valeur": "29654.24", "page": 1}, "cumul_anterieur": {"valeur": "12827.12", "page": 1},
                       "montant_situation": {"valeur": "16827.12", "page": 1}, "avancement_pct": {"valeur": "70", "page": 1}}}
    a = F.controler_situation(s2, [s1], Decimal("42363.20"))
    assert [x["code"] for x in a] == ["situation_cumul_anterieur"]
    x = a[0]
    assert x["valeurs"]["ecart"] == "-2000.00" and "majoré" in x["message"] and x["pieces"] == ["s1"]
    assert x["source"] == {"page": 1}
    # soustraction fausse, dépassement du montant actualisé, avancement incohérent
    bad = {**s2, "mentions": {**s2["mentions"], "montant_cumule": {"valeur": "45000", "page": 1},
                              "cumul_anterieur": {"valeur": "14827.12", "page": 1}}}
    codes = {y["code"] for y in F.controler_situation(bad, [s1], Decimal("42363.20"))}
    assert {"situation_soustraction", "situation_depassement", "situation_avancement"} <= codes
    # situation n° 2 sans la n° 1 : le cumul antérieur n'est pas vérifiable, et c'est dit
    assert [y["code"] for y in F.controler_situation(s2, [], None)] == ["situation_precedente_absente"]
    # même numéro deux fois
    assert "situation_numero" in {y["code"] for y in F.controler_situation({**s2, "numero": 1}, [s1], None)}


def test_retenue_et_acomptes():
    p = {"kind": "situation", "ht": "16827.12", "mentions": {"montant_situation": {"valeur": "16827.12", "page": 1}}}
    a = F.retenue(p, Decimal("5"), {"piece": "Marché M-1", "page": 1})
    assert a[0]["code"] == "retenue_non_mentionnee" and a[0]["valeurs"]["attendu"] == "841.36" and a[0]["niveau"] == "info"
    assert "Marché M-1, page 1" in a[0]["message"] and "à confirmer" in a[0]["message"]
    p["mentions"]["retenue_montant"] = {"valeur": "800", "page": 1}
    assert F.retenue(p, Decimal("5"), None)[0]["code"] == "retenue_ecart"
    assert F.retenue(p, None, None) == []  # aucun taux lu dans le marché : rien n'est supposé
    f = {"kind": "facture", "mentions": {}}
    assert F.acomptes(f, Decimal("3000"))[0]["code"] == "acompte_non_deduit"
    f["mentions"]["acompte_deduit"] = {"valeur": "3000", "page": 1}
    assert F.acomptes(f, Decimal("3000")) == []
    assert F.acomptes({"kind": "facture", "mentions": {}}, Decimal("0")) == []


def test_doublons_et_chevauchements():
    a = {"id": "a", "kind": "facture", "company_id": "C", "reference": "F-2027-014", "date": "2027-04-20", "ttc": "15675", "sha256": "x", "label": "A"}
    b = {**a, "id": "b", "sha256": "y", "label": "B"}
    assert F.doublons(a, [a, b])[0]["valeurs"]["motif"] == "même émetteur, même référence"
    c = {**b, "reference": None}
    assert F.doublons(a, [c])[0]["valeurs"]["motif"] == "même émetteur, même date, même montant TTC"
    assert F.doublons(a, [{**c, "company_id": "D", "sha256": "x"}])[0]["valeurs"]["motif"] == "même fichier"
    assert F.doublons(a, [{**c, "date": "2027-05-01"}]) == []
    # entre lots : deux lots presque à égalité
    ln = _ln(3, "Réseau de distribution en cuivre", 90, 37, lot="L08", company_id="C",
             classification={"candidats": [{"lot_id": "L08", "code": "08", "score": 0.993}, {"lot_id": "L07", "code": "07", "score": 0.93}]})
    ch = F.chevauchements([ln], [], LOTS)
    assert ch[0]["code"] == "chevauchement_lots" and set(ch[0]["valeurs"]["lots"]) == {"L07", "L08"}
    assert "indice 0,99" in ch[0]["message"]
    # entre pièces : même prestation déjà facturée par le même émetteur
    autre = {**ln, "piece_id": "P0", "piece": "Facture F-2027-009"}
    assert "chevauchement_pieces" in {x["code"] for x in F.chevauchements([ln], [autre], LOTS)}
    ln2 = {**ln, "classification": {"candidats": [{"lot_id": "L08", "score": 0.99}, {"lot_id": "L07", "score": 0.6}]}}
    assert F.chevauchements([ln2], [], LOTS) == []


def test_mentions_lues_avec_leur_page():
    pages = [{"number": 1, "text": "SITUATION DE TRAVAUX N° 2 Date : 30/04/2027\nMontant cumulé : 29 654,24 € HT\n"
                                    "Cumul antérieur : 12 827,12 € HT\nMontant de la situation : 16 827,12 € HT"},
             {"number": 2, "text": "Retenue de garantie : 5 %.\nOffre de référence : devis D02-2702."}]
    m = F.lire_mentions(pages)
    assert m["numero"]["valeur"] == "2" and m["montant_cumule"]["valeur"] == "29654.24"
    assert m["cumul_anterieur"] == {"valeur": "12827.12", "page": 1, "texte": "Cumul antérieur : 12 827,12 € HT"}
    assert m["retenue_garantie_pct"]["valeur"] == "5" and m["retenue_garantie_pct"]["page"] == 2
    assert m["offre_reference"]["valeur"] == "D02-2702" and "retenue_montant" not in m
    assert F.lire_mentions([{"number": 1, "text": "Facture sans mention particulière"}]) == {}


def test_chaine_et_solde():
    marche = {"label": "Marché M", "ht": "1000", "lignes": [_ln(0, "Dallage béton", 10, 100, code="2.3", unit="m2")]}
    av = {"label": "Avenant 1", "ht": "200", "lignes": [_ln(0, "Ouverture supplémentaire en mur porteur", 1, 200, code="2.7")]}
    f1 = {"label": "Facture 1", "kind": "facture", "ht": "600", "lignes": [_ln(0, "Dallage béton", 6, 100, code="2.3", unit="m2")]}
    f2 = {"label": "Facture 2", "kind": "facture", "ht": "50", "lignes": [_ln(0, "Reprise de seuil", 1, 50, unit="ft")]}
    av_ = {"label": "Avoir", "ht": "-50", "lignes": []}
    c = F.chaine(offre=None, marche=marche, avenants=[av], facturees=[f1, f2], avoirs=[av_])
    t = c["totaux"]
    assert (t["marche_ht"], t["avenants_ht"], t["actualise_ht"], t["demande_ht"], t["avoirs_ht"], t["net_demande_ht"], t["solde_ht"]) == (
        "1000.00", "200.00", "1200.00", "650.00", "50.00", "600.00", "650.00")
    assert t["hors_contrat_ht"] == "50.00" and t["avancement_pct"] == 45.8  # 550 / 1 200 : le hors-contrat ne consomme pas le marché
    assert any("ne sont pas déduits du solde du marché" in n for n in c["notes"])
    p = {r["code"]: r for r in c["postes"]}
    assert p["2.3"]["facture_qte"] == "6" and p["2.3"]["reste_ht"] == "400.00" and p["2.7"]["origine"] == "avenant"
    assert next(r for r in c["postes"] if r["origine"] == "hors_contrat")["reste_ht"] is None
    assert "solde ne peut pas être calculé" in " ".join(F.chaine(offre=None, marche=None, avenants=[], facturees=[f1], avoirs=[])["notes"])


# =========================================================================== jeu fictif, par l'API
@pytest.fixture(scope="module")
def jeu4(client, tmp_path_factory):
    from conftest import new_agency

    out = tmp_path_factory.mktemp("jeu_am_p4")
    m = generate(out)
    a = new_agency(("admin", "viewer", "member"))
    rep = charger(client, a["admin"], out)
    # les situations restent « à classer » à l'import (phase 1) : une personne confirme leur nature
    for o in rep["offres"]:
        if o["kind_attendu"] == "situation":
            r = client.post(f"/api/quotes/{o['quote_id']}/classify", json={"doc_kind": "situation"}, headers=a["admin"])
            assert r.status_code == 200 and r.json()["piece"]["lignes"] == 1, r.text
    return a, rep, m


def _pieces(client, h, pid):
    r = client.get(f"/api/analysis/pieces?project_id={pid}", headers=h)
    assert r.status_code == 200, r.text
    return {(p["document"] or {}).get("name"): p for p in r.json()}


def test_recette_facture_multi_lots(client, jeu4):
    a, rep, m = jeu4
    h, pid = a["admin"], rep["project_id"]
    lots = rep["lots"]
    ps = _pieces(client, h, pid)
    attendu = next(x for x in m["anomalies"] if x["type"] == "facture_multi_lots")
    orig_name = "Facture_ThermoPlomb_F-2027-014.pdf"
    scan_name = "Facture_ThermoPlomb_F-2027-014_scan.pdf"
    assert {orig_name, scan_name, "Marche_Lot02.pdf", "Avenant1_Lot02.pdf", "Situation1_Lot02.pdf", "Situation2_Lot02.pdf",
            "Facture_Lot02_F-2027-031.pdf"} <= set(ps)
    p = client.get(f"/api/analysis/pieces/{ps[orig_name]['id']}", headers=h).json()
    # 1. chaque ligne a son lot, la pièce est répartie entre les lots 07 et 08 selon le manifeste
    rep_lue = {x["lot_id"]: x["ht"] for x in p["ventilation"]["par_lot"]}
    assert rep_lue == {lots[k]: str(Decimal(v).quantize(Decimal("0.01"))) for k, v in attendu["repartition"].items()}
    assert p["ventilation"]["multi_lots"] and p["ventilation"]["complete"]
    assert [ln["lot_id"] for ln in p["lignes"]] == [lots[ln["lot_attendu"]] for ln in next(
        d for d in m["pieces"] if d["fichier"] == orig_name)["lines"]]
    # 2. chevauchements signalés : le réseau en cuivre à la frontière des lots 07 et 08, et le second envoi (scan)
    codes = {x["code"]: x for x in p["alertes"]}
    assert codes["chevauchement_lots"]["lignes"] == [3] and set(codes["chevauchement_lots"]["valeurs"]["lots"]) == {lots["07"], lots["08"]}
    assert codes["doublon"]["pieces"] == [ps[scan_name]["id"]] and scan_name in codes["doublon"]["message"]
    scan = client.get(f"/api/analysis/pieces/{ps[scan_name]['id']}", headers=h).json()
    assert {x["lot_id"]: x["ht"] for x in scan["ventilation"]["par_lot"]} == rep_lue  # le scan est lu par l'OCR à l'identique
    # 3. l'enregistrement refuse un doublon non examiné ; le scan est écarté, motif écrit
    r = client.post(f"/api/analysis/pieces/{p['id']}/enregistrer", json={}, headers=h)
    assert r.status_code == 422 and "doublon" in r.json()["detail"]["message"]
    assert client.post(f"/api/analysis/pieces/{scan['id']}/ecarter", json={}, headers=h).status_code == 422
    r = client.post(f"/api/analysis/pieces/{scan['id']}/ecarter", json={"motif": "Second envoi (scan) de la facture F-2027-014"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "ecartee"
    p = client.get(f"/api/analysis/pieces/{p['id']}", headers=h).json()
    assert "doublon" not in {x["code"] for x in p["alertes"]}
    # 4. une écriture par lot dans le suivi financier, jamais la facture entière sur un seul lot
    r = client.post(f"/api/analysis/pieces/{p['id']}/enregistrer", json={"version": p["version"]}, headers=h)
    assert r.status_code == 200, r.text
    entries = r.json()["entries"]
    assert sorted((e["lot_id"], e["amount_ht"], e["vat_rate"], e["amount_ttc"]) for e in entries) == sorted([
        (lots["07"], 6940.0, 10.0, 7634.0), (lots["08"], 7310.0, 10.0, 8041.0)])
    assert all(e["reference"] == "F-2027-014" and e["document_id"] == p["document_id"] and e["kind"] == "facture" for e in entries)
    assert all("part du lot" in e["label"] for e in entries)
    ctrl = client.get(f"/api/finances/control?project_id={pid}", headers=h).json()
    assert not [x for x in ctrl["alerts"] if x["code"] == "doublon"]  # les deux parts d'une même pièce ne sont pas des doublons
    # la ventilation d'une pièce enregistrée ne change plus ; l'enregistrement se défait avec un motif
    ln0 = p["lignes"][0]
    r = client.post(f"/api/analysis/pieces/lignes/{ln0['id']}/lot", json={"action": "corriger", "lot_id": lots["08"]}, headers=h)
    assert r.status_code == 409
    assert client.post(f"/api/analysis/pieces/{p['id']}/enregistrer", json={}, headers=h).status_code == 409
    report = {"objet": "Recette de la phase 4 : facture plomberie + chauffage du jeu fictif répartie entre ses lots, "
                       "chevauchements signalés.",
              "facture": "F-2027-014 (Thermo Plomb SAS)", "repartition_attendue": attendu["repartition"],
              "repartition_lue": {next(k for k, v in lots.items() if v == lid): ht for lid, ht in rep_lue.items()},
              "lots_par_ligne": [(ln["designation"], ln["lot"]) for ln in p["lignes"]],
              "chevauchements": [x["message"] for x in client.get(f"/api/analysis/pieces/{ps[orig_name]['id']}", headers=h).json()["alertes"]
                                 if x["code"].startswith("chevauchement")] + [codes["doublon"]["message"]],
              "ecritures_creees": [{"lot": next(k for k, v in lots.items() if v == e["lot_id"]), "ht": e["amount_ht"],
                                    "ttc": e["amount_ttc"], "libelle": e["label"]} for e in entries]}
    assert client.post(f"/api/analysis/pieces/{p['id']}/annuler-enregistrement", json={}, headers=h).status_code == 422
    r = client.post(f"/api/analysis/pieces/{p['id']}/annuler-enregistrement", json={"motif": "Essai de recette"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "lue" and r.json()["entries"] == []
    left = [e for e in client.get(f"/api/finance-entries?project_id={pid}", headers=h).json() if e["document_id"] == p["document_id"]]
    assert left == []
    # le document original n'a pas été modifié : une seule version, celle de l'import
    doc = client.get(f"/api/documents/{p['document_id']}", headers=h).json()
    assert doc["current_version"] == 1
    report["annulation"] = "Enregistrement annulé avec motif : écritures supprimées (suppression logique), pièce revenue à « lue »."
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


def test_jeu_chaine_lot02_et_situations(client, jeu4):
    a, rep, m = jeu4
    h, pid, lots = a["admin"], rep["project_id"], rep["lots"]
    ps = _pieces(client, h, pid)
    s2 = client.get(f"/api/analysis/pieces/{ps['Situation2_Lot02.pdf']['id']}", headers=h).json()
    x = next(x for x in s2["alertes"] if x["code"] == "situation_cumul_anterieur")
    planted = next(y for y in m["anomalies"] if y["type"] == "situation_cumul_anterieur_faux")
    assert x["valeurs"]["ecrit"] == planted["ecrit"] and x["valeurs"]["attendu"] == planted["attendu"] and x["niveau"] == "haute"
    assert x["pieces"] == [ps["Situation1_Lot02.pdf"]["id"]]
    assert "retenue_non_mentionnee" in {y["code"] for y in s2["alertes"]}  # 5 % lus dans le marché, page 1
    assert s2["ventilation"]["par_lot"][0]["lot_id"] == lots["02"]
    ch = client.get(f"/api/analysis/chaine?project_id={pid}&lot_id={lots['02']}", headers=h).json()
    e = ch["entreprises"][0]
    t = e["totaux"]
    assert (t["marche_ht"], t["avenants_ht"], t["actualise_ht"]) == ("40413.20", "1950.00", "42363.20")
    assert t["offre_ht"] == "40413.20" and "offre de référence citée par le marché" in e["etapes"][0]["pieces"][0]
    assert any("2\u202f000,00 €" in n and "à examiner" in n for n in e["notes"])
    assert [r["code"] for r in e["postes"]] == ["2.1", "2.2", "2.3", "2.4", "2.5", "2.6", "2.7"]


def test_jeu_facture_hors_marche_a_examiner(client, jeu4):
    a, rep, m = jeu4
    h, pid, lots = a["admin"], rep["project_id"], rep["lots"]
    ps = _pieces(client, h, pid)
    p = client.get(f"/api/analysis/pieces/{ps['Facture_Lot02_F-2027-031.pdf']['id']}", headers=h).json()
    hors = next(x for x in p["alertes"] if x["code"] == "hors_pieces_contractuelles")
    assert hors["niveau"] == "moyenne" and "à examiner" in hors["message"].lower()
    # la ligne (seuil de porte) ressemble au lot 04 mais la pièce relève du lot 02 : une personne décide
    ln = p["lignes"][0]
    assert ln["lot_id"] is None and ln["classification"]["motif_file"] == "lot_different"
    r = client.post(f"/api/analysis/pieces/{p['id']}/enregistrer", json={}, headers=h)
    assert r.status_code == 422 and r.json()["detail"]["lignes"] == [1]
    r = client.post(f"/api/analysis/pieces/lignes/{ln['id']}/lot", json={"action": "corriger", "lot_id": lots["02"],
                                                                           "version": ln["version"]}, headers=h)
    assert r.status_code == 200 and r.json()["lignes"][0]["lot_id"] == lots["02"]
    r = client.post(f"/api/analysis/pieces/lignes/{ln['id']}/lot", json={"action": "annuler"}, headers=h)
    assert r.json()["lignes"][0]["lot_id"] is None
    client.post(f"/api/analysis/pieces/lignes/{ln['id']}/lot", json={"action": "corriger", "lot_id": lots["02"]}, headers=h)
    ch = client.get(f"/api/analysis/chaine?project_id={pid}&lot_id={lots['02']}", headers=h).json()
    t = ch["entreprises"][0]["totaux"]
    assert t["hors_contrat_ht"] == "1240.00" and t["solde_ht"] == "10708.96"  # 42 363,20 − 31 654,24 : la facture hors marché n'est pas déduite
    # aucun message n'emploie « irrégulier » : sur toutes les pièces du jeu
    for d in ps.values():
        full = client.get(f"/api/analysis/pieces/{d['id']}", headers=h).json()
        assert "irrégul" not in _msgs(full["alertes"]) and "irregul" not in _msgs(full["alertes"])


def test_enregistrement_rattache_au_marche_et_droits(client, jeu4):
    a, rep, m = jeu4
    h, pid, lots = a["admin"], rep["project_id"], rep["lots"]
    ps = _pieces(client, h, pid)
    # lecture seule : aucune action
    v = a["viewer"]
    pid_m = ps["Marche_Lot02.pdf"]["id"]
    assert client.get(f"/api/analysis/pieces/{pid_m}", headers=v).status_code == 200
    assert client.post(f"/api/analysis/pieces/{pid_m}/enregistrer", json={}, headers=v).status_code == 403
    # un collaborateur sans droit de modifier les Finances ne peut pas enregistrer dans le suivi financier
    from app.db import SessionLocal
    from app.models import User

    db = SessionLocal()
    u = db.get(User, a["member_id"])
    u.permissions = {"modules": {"finances": "read", "devis": "write"}}
    db.commit()
    db.close()
    r = client.post(f"/api/analysis/pieces/{pid_m}/enregistrer", json={}, headers=a["member"])
    assert r.status_code == 403 and "Finances" in r.json()["detail"]
    # le marché, puis la situation n° 1 : la situation est rattachée au marché du lot, avec son numéro et son avancement
    assert client.post(f"/api/analysis/pieces/{pid_m}/enregistrer", json={}, headers=h).status_code == 200
    r = client.post(f"/api/analysis/pieces/{ps['Situation1_Lot02.pdf']['id']}/enregistrer", json={}, headers=h)
    assert r.status_code == 200, r.text
    e = r.json()["entries"][0]
    marche = next(x for x in client.get(f"/api/finance-entries?project_id={pid}", headers=h).json() if x["kind"] == "marche")
    assert e["parent_id"] == marche["id"] and e["situation_number"] == 1 and e["progress_percent"] == 35.0
    assert e["lot_id"] == lots["02"] and e["amount_ht"] == 14827.12
    # relire un document déjà lu : refusé, avec la fiche existante ; une pièce qui n'est pas financière : refusée
    r = client.post("/api/analysis/pieces/lire", json={"document_id": ps["Marche_Lot02.pdf"]["document_id"]}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["piece_id"] == pid_m
    devis_doc = next(o for o in rep["offres"] if o["kind_attendu"] == "devis")["document_id"]
    assert client.post("/api/analysis/pieces/lire", json={"document_id": devis_doc}, headers=h).status_code == 422
    # un document financier déjà dans le projet peut être lu à la demande (ici : après suppression de la fiche)
    from app.models import FinancePiece

    db = SessionLocal()
    fp = db.get(FinancePiece, ps["Avenant1_Lot02.pdf"]["id"])
    fp.deleted = True
    db.commit()
    db.close()
    r = client.post("/api/analysis/pieces/lire", json={"document_id": ps["Avenant1_Lot02.pdf"]["document_id"]}, headers=h)
    assert r.status_code == 201 and r.json()["kind"] == "avenant" and r.json()["numero"] == 1
    assert r.json()["ventilation"]["par_lot"][0]["ht"] == "1950.00"
    # autre agence : rien n'est visible
    from conftest import new_agency

    other = new_agency(("admin",))
    assert client.get(f"/api/analysis/pieces/{pid_m}", headers=other["admin"]).status_code == 404
