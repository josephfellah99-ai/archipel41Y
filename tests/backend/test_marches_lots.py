"""Analyse des marchés, phase 2 : référentiel de lots, classement des lignes par leur contenu, file « À valider ».

Recette du plan : taux de bon classement mesuré sur le jeu fictif ; aucune ligne incertaine classée sans validation.
Mesure enregistrée dans tests/reports/classement_lots_jeu.json.
"""
import json
import sys
from decimal import Decimal

import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "database" / "seeds"))
from charger_jeu_analyse_marches import charger  # noqa: E402
from jeu_analyse_marches import LOTS, generate  # noqa: E402

from ai.analysis import lexique  # noqa: E402
from ai.analysis.lots import SEUIL_DEFAUT, classer_ligne, referentiel  # noqa: E402

REPORT = ROOT / "tests" / "reports" / "classement_lots_jeu.json"
SPECIAUX = {"commune", "ambigue", "sans_lot", "non_reconnue"}


@pytest.fixture(scope="module")
def jeu(tmp_path_factory):
    out = tmp_path_factory.mktemp("jeu_am_p2")
    return out, generate(out)


def _refs(with_dpgf=True):
    lots = [{"id": c, "code": c, "name": t} for c, t, _ in LOTS]
    postes = [{"id": f"{c}-{pc}", "lot_id": c, "code": pc, "designation": d, "unit": u}
              for c, _, items in LOTS for pc, d, u, _, _ in items] if with_dpgf else []
    return referentiel(lots, postes)


def _mesure(lines, refs, contexte=None, attendu=lambda ln: ln["attendu"]):
    m = {"lignes": 0, "classees_seules": 0, "justes": 0, "fausses": [], "file": 0, "file_proposition_juste": 0,
         "file_speciaux_bien_reperes": 0, "speciaux": 0}
    for ln in lines:
        r = classer_ligne(ln["designation"], refs, unit=ln.get("unit"), contexte_lot_id=contexte)
        att, prop = attendu(ln), (r["proposition"] or {}).get("code")
        m["lignes"] += 1
        if att in SPECIAUX:
            m["speciaux"] += 1
            assert r["statut"] == "a_valider", (ln["designation"], r)
            m["file_speciaux_bien_reperes"] += r["motif_file"] == att
        if r["statut"] == "classee":
            m["classees_seules"] += 1
            if prop == att:
                m["justes"] += 1
            else:
                m["fausses"].append({"ligne": ln["designation"], "attendu": att, "classee": prop})
        else:
            m["file"] += 1
            m["file_proposition_juste"] += prop == att
    return m


# --------------------------------------------------------------------------- moteur
def test_devis_tce_par_le_contenu(jeu):
    """Devis d'une entreprise générale, ses propres libellés, sans lot déclaré : aucune ligne mal classée sans validation,
    et chaque cas particulier (commune, ambiguë, sans lot, non reconnue) part en validation avec le bon motif."""
    _, m = jeu
    lines = m["devis_tce"]["lines"]
    for with_dpgf in (True, False):
        r = _mesure(lines, _refs(with_dpgf))
        assert not r["fausses"], r["fausses"]
        assert r["file_speciaux_bien_reperes"] == r["speciaux"] == 8
        assert r["classees_seules"] >= 38, r  # mesuré : 42 avec la DPGF, 41 sans
    assert len(lines) == 51


def test_lignes_des_devis_de_lot(jeu):
    _, m = jeu
    refs = _refs()
    for p in (x for x in m["pieces"] if x["kind"] == "devis"):
        r = _mesure(p["lines"], refs, contexte=p["lot"], attendu=lambda ln, p=p: p["lot"])
        assert not r["fausses"], (p["fichier"], r["fausses"])


def test_facture_multi_lots_ligne_par_ligne(jeu):
    """La facture plomberie + chauffage n'est pas affectée à un seul lot : chaque ligne va au sien."""
    _, m = jeu
    refs = _refs()
    fact = next(p for p in m["pieces"] if p["kind"] == "facture" and any("lot_attendu" in ln for ln in p["lines"]))
    got = [classer_ligne(ln["designation"], refs, unit=ln["unit"]) for ln in fact["lines"]]
    assert [(g["proposition"] or {}).get("code") for g in got] == [ln["lot_attendu"] for ln in fact["lines"]]
    assert len({(g["proposition"] or {}).get("code") for g in got}) == 2
    # sans la DPGF, le réseau en cuivre est ambigu (plomberie ou chauffage) : il attend une personne
    r = classer_ligne("Réseau de distribution en cuivre", _refs(False))
    assert r["statut"] == "a_valider" and r["motif_file"] == "ambigue" and r["ambiguite"]


def test_autre_lot_que_celui_de_la_piece():
    r = classer_ligne("Peinture des murs, 2 couches velours", _refs(), contexte_lot_id="05")
    assert r["statut"] == "a_valider" and r["motif_file"] == "lot_different" and r["proposition"]["code"] == "11"


def test_indices_rendus_et_seuil():
    r = classer_ligne("Cloison de distribution en plaques de plâtre 72/48", _refs(False))
    assert r["statut"] == "classee" and r["proposition"]["code"] == "05" and r["confiance"] >= SEUIL_DEFAUT
    ind = r["candidats"][0]["indices"]
    assert ind[0]["type"] == "famille_lot" and "Cloisons en plaques de plâtre" in ind[0]["texte"]
    assert r["famille"]["categorie"] == "platrerie" and r["methode"] == "regles"
    # même ligne, seuil relevé au maximum : elle passe en validation, avec la même proposition
    r2 = classer_ligne("Cloison de distribution en plaques de plâtre 72/48", _refs(False), seuil=0.99)
    assert r2["statut"] == "a_valider" and r2["motif_file"] == "confiance_insuffisante" and r2["proposition"]["code"] == "05"


def test_mot_vague_jamais_classe_seul():
    r = classer_ligne("Tableau récapitulatif", _refs(False))
    assert r["statut"] == "a_valider"


def test_referentiel_configure():
    lots = [{"id": c, "code": c, "name": t} for c, t, _ in LOTS]
    # sans configuration : l'enduit de façade n'a pas de lot (aucun intitulé ne couvre les façades)
    assert classer_ligne("Enduit monocouche sur façade arrière", referentiel(lots))["motif_file"] == "sans_lot"
    # l'agence rattache les façades au lot 02 : la ligne est proposée au lot 02
    lots[1]["categories"] = ["gros_oeuvre", "facade"]
    r = classer_ligne("Enduit monocouche sur façade arrière", referentiel(lots))
    assert r["proposition"]["code"] == "02" and r["statut"] == "classee"
    # exclusion saisie : le lot est écarté et le dit
    lots[1]["exclusions"] = ["facade"]
    r = classer_ligne("Enduit monocouche sur façade arrière", referentiel(lots))
    assert r["proposition"] is None and r["statut"] == "a_valider"
    # mot-clé saisi
    lots[8]["mots_cles"] = ["domotique"]
    r = classer_ligne("Box domotique et programmation", referentiel(lots))
    assert r["proposition"]["code"] == "09" and r["statut"] == "a_valider"


def test_lexique_ecarts_documentes():
    assert lexique.families_of("Contre-cloison isolante")[0][0] == "doublage"
    assert lexique.families_of("Châssis de toit 78 x 118")[0][2] == "couverture"
    assert lexique.families_of("Plinthes en sapin")[0][2] == "menuiserie_int"
    assert lexique.lot_categories("Charpente – couverture") == ["charpente", "couverture"]
    for fid, *_rest, raison in lexique.FAMILIES_PHASE2:
        assert raison
    assert all(v[1] for v in lexique.EXCLUSIONS_PHASE2.values())


# --------------------------------------------------------------------------- recette par l'API
@pytest.fixture(scope="module")
def charge(client, jeu):
    from conftest import new_agency

    out, m = jeu
    a = new_agency(("admin", "viewer"))
    rep = charger(client, a["admin"], out)
    with open(out / m["devis_tce"]["fichier"], "rb") as fh:
        r = client.post("/api/quotes/import", files={"files": (m["devis_tce"]["fichier"], fh.read())},
                        data={"project_id": rep["project_id"]}, headers=a["admin"])
    assert r.status_code == 201, r.text
    rep["tce_quote_id"] = r.json()[0]["quote"]["id"]
    return a, rep, m


def _lines(client, h, qid):
    return client.get(f"/api/quotes/{qid}", headers=h).json()["lines"]


def test_recette_classement_par_api(client, charge):
    a, rep, m = charge
    h = a["admin"]
    code_of = {v: k for k, v in rep["lots"].items()}
    mesure = {"devis_de_lot": {"lignes": 0, "classees_seules": 0, "justes": 0, "file": 0, "file_proposition_juste": 0},
              "devis_tce": {"lignes": 0, "classees_seules": 0, "justes": 0, "file": 0, "file_proposition_juste": 0}}
    fausses, incertaines_classees = [], []
    by_file = {p["fichier"]: p for p in m["pieces"]}

    def check(ln, attendu, bucket):
        c = ln["lot_classification"] or {}
        b = mesure[bucket]
        b["lignes"] += 1
        if c.get("statut") != "classee" and ln["lot_id"]:
            incertaines_classees.append(ln["designation"])
        if c.get("statut") == "classee":
            if c["confiance"] < c["seuil"]:
                incertaines_classees.append(ln["designation"])
            b["classees_seules"] += 1
            if code_of.get(ln["lot_id"]) == attendu:
                b["justes"] += 1
            else:
                fausses.append({"ligne": ln["designation"], "attendu": attendu, "classee": code_of.get(ln["lot_id"])})
        else:
            b["file"] += 1
            b["file_proposition_juste"] += ((c.get("proposition") or {}).get("code") == attendu)

    for o in rep["offres"]:
        p = by_file[o["fichier"]]
        if p["kind"] != "devis":
            continue
        for ln in _lines(client, h, o["quote_id"]):
            check(ln, p["lot"], "devis_de_lot")
    tce = _lines(client, h, rep["tce_quote_id"])
    attendus = {ln["code"]: ln["attendu"] for ln in m["devis_tce"]["lines"]}
    for ln in tce:
        check(ln, attendus.get(ln["code"]) or attendus.get((ln["code"] or "").replace(" ", "")), "devis_tce")
    for b in mesure.values():
        b["taux_classees_seules"] = round(b["classees_seules"] / b["lignes"], 3)
        b["taux_bon_classement_automatique"] = round(b["justes"] / b["classees_seules"], 3) if b["classees_seules"] else None
        b["taux_proposition_juste_en_file"] = round(b["file_proposition_juste"] / b["file"], 3) if b["file"] else None
    REPORT.write_text(json.dumps({
        "objet": "Classement des lignes par lot sur le jeu fictif (phase 2), par l'import réel (lecture PDF, Excel, OCR).",
        "seuil": SEUIL_DEFAUT, "mesure": mesure, "fausses": fausses, "incertaines_classees": incertaines_classees,
        "remarques": ["Les devis de lot reprennent les intitulés de la DPGF : c'est le cas favorable.",
                      "Le devis tous corps d'état est rédigé avec les mots de l'entreprise, sans lot déclaré : c'est la "
                      "mesure du classement par le contenu.",
                      "Le devis tous corps d'état compte 8 lignes qui doivent aller en validation quoi qu'il arrive : "
                      "4 prestations communes, 1 ambiguë, 2 sans lot du projet, 1 non reconnue."]},
        ensure_ascii=False, indent=1), encoding="utf-8")
    assert not incertaines_classees, incertaines_classees
    assert not fausses, fausses
    assert mesure["devis_tce"]["lignes"] == 51
    assert mesure["devis_tce"]["classees_seules"] >= 38
    assert mesure["devis_de_lot"]["taux_classees_seules"] >= 0.9


def test_file_a_valider_et_decisions(client, charge):
    a, rep, m = charge
    h, pid = a["admin"], rep["project_id"]
    cnt = client.get(f"/api/analysis/a-valider/compteurs?project_id={pid}", headers=h).json()
    items = client.get(f"/api/analysis/a-valider?project_id={pid}", headers=h).json()
    assert cnt["total"] == len(items) >= 8 and cnt["sans_proposition"] >= 4
    for it in items:
        assert it["lot_id"] is None and it["classement"]["statut"] == "a_valider" and it["classement"]["explication"]
        assert it["document_id"] and it["raw"]  # l'extrait source accompagne chaque élément
    tce = [it for it in items if it["quote_id"] == rep["tce_quote_id"]]
    by_code = {it["code"]: it for it in tce}
    # accepter une prestation commune proposée… n'est possible que si une proposition existe : sinon corriger
    inst = next(it for it in tce if "Installation de chantier" in it["designation"])
    r = client.post(f"/api/analysis/lignes/{inst['line_id']}/lot", json={"action": "accepter"}, headers=h)
    assert r.status_code == 422 and "proposition" in r.json()["detail"]
    r = client.post(f"/api/analysis/lignes/{inst['line_id']}/lot", json={"action": "corriger", "lot_id": rep["lots"]["01"]}, headers=h)
    assert r.status_code == 200 and r.json()["lot_id"] == rep["lots"]["01"]
    v = r.json()["classement"]["validation"]
    assert v["etat"] == "confirmee" and v["par"] == a["admin_id"] and v["action"] == "corriger"
    # annuler : la ligne revient dans la file, sans lot
    r = client.post(f"/api/analysis/lignes/{inst['line_id']}/lot", json={"action": "annuler"}, headers=h)
    assert r.status_code == 200 and r.json()["lot_id"] is None and r.json()["classement"]["statut"] == "a_valider"
    # rejeter : la ligne ne relève d'aucun lot du projet (arrosage)
    arr = next(it for it in tce if "Arrosage" in it["designation"])
    r = client.post(f"/api/analysis/lignes/{arr['line_id']}/lot", json={"action": "rejeter", "note": "Hors marché"}, headers=h)
    assert r.json()["classement"]["statut"] == "rejetee" and r.json()["lot_id"] is None
    # un lot d'un autre projet est refusé
    other = client.post("/api/projects", json={"code": "AUTRE", "name": "Autre"}, headers=h).json()
    lot_x = client.post("/api/lots", json={"project_id": other["id"], "code": "99", "name": "Autre lot"}, headers=h).json()
    r = client.post(f"/api/analysis/lignes/{inst['line_id']}/lot", json={"action": "corriger", "lot_id": lot_x["id"]}, headers=h)
    assert r.status_code == 422
    # lecture seule pour un rôle sans écriture
    r = client.post(f"/api/analysis/lignes/{inst['line_id']}/lot", json={"action": "rejeter"}, headers=a["viewer"])
    assert r.status_code == 403
    # une décision humaine n'est jamais recalculée
    r = client.post("/api/analysis/classer", json={"quote_id": rep["tce_quote_id"]}, headers=h)
    assert r.status_code == 200 and r.json()["rejetee"] >= 1
    after = {ln["id"]: ln for ln in _lines(client, h, rep["tce_quote_id"])}
    assert after[arr["line_id"]]["lot_classification"]["statut"] == "rejetee"
    assert by_code  # file non vide pour le devis TCE


def test_correction_apprise_reste_une_proposition(client, charge):
    """Une correction répétée alimente la proposition suivante (même libellé), qui reste une proposition."""
    a, rep, m = charge
    h, pid = a["admin"], rep["project_id"]
    items = client.get(f"/api/analysis/a-valider?project_id={pid}", headers=h).json()
    suj = next(it for it in items if "Sujétions diverses" in it["designation"])
    r = client.post(f"/api/analysis/lignes/{suj['line_id']}/lot", json={"action": "corriger", "lot_id": rep["lots"]["02"]}, headers=h)
    assert r.status_code == 200
    # nouvelle pièce avec le même libellé, sans lot déclaré
    q = client.post("/api/quotes", json={"project_id": pid, "reference": "TEST-APPRIS"}, headers=h)
    assert q.status_code == 201, q.text
    qid = q.json()["id"]
    r = client.put(f"/api/quotes/{qid}/lines", json={"lines": [{"designation": suj["designation"], "status": "inclus",
                                                                  "quantity": 1, "unit_price": 100, "total_ht": 100}]}, headers=h)
    assert r.status_code == 200, r.text
    c = r.json()["lines"][0]["lot_classification"]
    assert c["proposition"]["code"] == "02" and any(e["type"] == "appris" for e in c["candidats"][0]["indices"])
    assert c["statut"] == "a_valider" and r.json()["lines"][0]["lot_id"] is None


def test_validation_en_lot(client, charge):
    a, rep, m = charge
    h, pid = a["admin"], rep["project_id"]
    items = client.get(f"/api/analysis/a-valider?project_id={pid}&motif=confiance_insuffisante", headers=h).json()
    assert items, "au moins une ligne sous le seuil dans le jeu"
    lot = items[0]["classement"]["proposition"]["lot_id"]
    mini = min(it["classement"]["confiance"] for it in items if it["classement"]["proposition"]["lot_id"] == lot)
    ap = client.post("/api/analysis/a-valider/accepter-en-lot", json={"project_id": pid, "lot_id": lot, "confiance_min": max(0.5, mini),
                                                                      "apercu": True}, headers=h).json()
    assert ap["nombre"] >= 1 and "Accepter les" in ap["message"]
    r = client.post("/api/analysis/a-valider/accepter-en-lot", json={"project_id": pid, "lot_id": lot, "confiance_min": max(0.5, mini)},
                    headers=h).json()
    assert r["nombre"] == ap["nombre"]
    # jamais pour une description ambiguë ou une prestation commune
    left = client.get(f"/api/analysis/a-valider?project_id={pid}", headers=h).json()
    assert any(it["classement"]["motif_file"] in ("ambigue", "commune") for it in left)
    r = client.post("/api/analysis/a-valider/accepter-en-lot", json={"project_id": pid, "lot_id": lot, "confiance_min": 0.2}, headers=h)
    assert r.status_code == 422


def test_referentiel_par_api(client, charge):
    a, rep, m = charge
    h, pid = a["admin"], rep["project_id"]
    g = client.post("/api/analysis/referentiel-lots/generer", json={"project_id": pid}, headers=h).json()
    assert g["crees"]["projet"] == 1 and g["crees"]["lot"] == 11 and g["crees"]["poste"] == sum(len(x[2]) for x in LOTS)
    again = client.post("/api/analysis/referentiel-lots/generer", json={"project_id": pid}, headers=h).json()
    assert sum(again["crees"].values()) == 0  # rien n'est recréé ni modifié
    nodes = again["noeuds"]
    root = next(n for n in nodes if n["level"] == "projet")
    lot02 = next(n for n in nodes if n["level"] == "lot" and n["code"] == "02")
    assert lot02["categories"] == ["gros_oeuvre"] and again["seuil"] == SEUIL_DEFAUT
    assert all(isinstance(x["categories_postes"], list) for x in again["lots"])
    # seuil : bornes contrôlées
    assert client.put(f"/api/analysis/referentiel-lots/noeuds/{root['id']}", json={"seuil_confiance": 0.3}, headers=h).status_code == 422
    assert client.put(f"/api/analysis/referentiel-lots/noeuds/{root['id']}", json={"seuil_confiance": 0.85}, headers=h).status_code == 200
    assert client.get(f"/api/analysis/referentiel-lots?project_id={pid}", headers=h).json()["seuil"] == 0.85
    # catégories du lot 02 complétées par l'agence : l'enduit de façade du devis TCE y est proposé avec plus de confiance
    r = client.put(f"/api/analysis/referentiel-lots/noeuds/{lot02['id']}", json={"categories": ["gros_oeuvre", "facade"]}, headers=h)
    assert r.status_code == 200
    assert client.put(f"/api/analysis/referentiel-lots/noeuds/{lot02['id']}", json={"categories": ["inconnue"]}, headers=h).status_code == 422
    assert client.put(f"/api/analysis/referentiel-lots/noeuds/{lot02['id']}", json={"name": "x"}, headers=h).status_code == 422
    client.post("/api/analysis/classer", json={"quote_id": rep["tce_quote_id"]}, headers=h)
    enduit = next(ln for ln in _lines(client, h, rep["tce_quote_id"]) if "Enduit monocouche" in ln["designation"])
    assert enduit["lot_id"] == rep["lots"]["02"] and enduit["lot_classification"]["statut"] == "classee"
    # nœuds : création sous un lot, refus d'un niveau impossible, suppression protégée
    sl = client.post("/api/analysis/referentiel-lots/noeuds", json={"parent_id": lot02["id"], "level": "sous_lot", "name": "Façades"},
                     headers=h)
    assert sl.status_code == 201
    assert client.post("/api/analysis/referentiel-lots/noeuds", json={"parent_id": sl.json()["id"], "level": "lot", "name": "x"},
                       headers=h).status_code == 422
    assert client.delete(f"/api/analysis/referentiel-lots/noeuds/{root['id']}", headers=h).status_code == 409
    assert client.delete(f"/api/analysis/referentiel-lots/noeuds/{lot02['id']}", headers=h).status_code == 409
    assert client.delete(f"/api/analysis/referentiel-lots/noeuds/{sl.json()['id']}", headers=h).status_code == 200
    # un autre agence ne voit pas ce référentiel
    from conftest import new_agency

    b = new_agency(("admin",))
    assert client.get(f"/api/analysis/referentiel-lots?project_id={pid}", headers=b["admin"]).status_code in (403, 404)


def test_lot_declare_change_reclasse(client, charge):
    a, rep, m = charge
    h = a["admin"]
    q = client.get(f"/api/quotes/{rep['tce_quote_id']}", headers=h).json()
    r = client.put(f"/api/quotes/{q['id']}", json={"lot_id": rep["lots"]["05"], "version": q["version"]}, headers=h)
    assert r.status_code == 200, r.text
    lines = {ln["code"]: ln for ln in _lines(client, h, q["id"])}
    peint = next(ln for ln in lines.values() if "Mise en peinture des murs" in ln["designation"])
    assert peint["lot_classification"]["motif_file"] == "lot_different" and peint["lot_id"] is None
    cloison = next(ln for ln in lines.values() if "Cloison de distribution" in ln["designation"])
    assert cloison["lot_id"] == rep["lots"]["05"]
    assert Decimal(str(q["declared_ht"])) > 0
