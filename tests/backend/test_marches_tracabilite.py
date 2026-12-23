"""Phase 5 — annotation visuelle et traçabilité bidirectionnelle.

Recette du plan : sur le jeu fictif, l'analyse propose des observations sourcées (document, version, page, position de
la ligne) et des annotations « à valider » ; de chaque observation on remonte à la source, et de chaque annotation à ses
observations. Mesure enregistrée dans tests/reports/recette_tracabilite.json (la vérification à l'écran, dans les deux
sens, est faite par tests/e2e/tracabilite.cjs).

Garde-fous vérifiés : rien n'est posé définitivement sans une personne ; une position inconnue n'est jamais inventée ;
le fichier original n'est pas modifié ; une nouvelle version du document fait passer ses observations « à revoir » ;
aucune observation ne qualifie une pièce d'irrégulière.
"""
import hashlib
import json
import sys

import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "database" / "seeds"))
from charger_jeu_analyse_marches import charger  # noqa: E402
from jeu_analyse_marches import generate  # noqa: E402

from ai.analysis import tracabilite as T  # noqa: E402

REPORT = ROOT / "tests" / "reports" / "recette_tracabilite.json"


# =========================================================================== règles pures
def test_position_jamais_inventee():
    assert T.bbox_of({"page": 2, "bbox": [0.1, 0.2, 0.5, 0.25]}) == {"x": 0.096, "y": 0.196, "w": 0.408, "h": 0.058}
    for bad in (None, {}, {"page": 1}, {"feuille": "DPGF", "ligne": 4}, {"page": 1, "bbox": [0.5, 0.2, 0.1, 0.3]},
                {"page": 1, "bbox": ["a", 0, 1, 1]}, {"page": 1, "bbox": [0, 0, 1.5, 1]}):
        assert T.bbox_of(bad) is None
    src = T.source_ligne(document_id="d" * 36, version=1, location={"feuille": "Devis", "ligne": 7}, excerpt="Plinthes 18 m²")
    assert src == [{"type": "document", "document_id": "d" * 36, "version": 1, "excerpt": "Feuille « Devis », ligne 7 : Plinthes 18 m²"}]
    # sans position connue : aucune zone proposée
    o = T.depuis_anomalie_devis({"code": "calcul_ligne", "message": "Écart"}, quote={"id": "q", "label": "devis X"},
                                line={"id": "l", "position": 3, "location": {"page": 1}}, document_id="d" * 36, version=1)
    assert T.annotation_proposee(o) is None and o["missing_info"]
    assert "position" not in o["sources"][0] or "bbox" not in o["sources"][0]


def test_types_et_correspondances():
    assert set(T.TYPES) == {"erreur", "omission", "prix_suspect", "question", "recommandation", "valide", "a_verifier"}
    assert all(len(v) == 3 and v[1].startswith("#") for v in T.TYPES.values())  # couleur ET marque courte, jamais la couleur seule
    for table in (T.DEVIS, T.FACTURES):
        for code, (nature, atype, level, conf, title) in table.items():
            assert atype in T.TYPES and 0 < conf <= 1 and level in (1, 2, 3) and title
    assert T.fil(lot="Lot 05", entreprise="Durand", page=2, ligne=14) == "Lot 05 › Durand › p. 2 › l. 14"
    assert T.fil(lot=None, entreprise="Durand", page=None, ligne=None) == "Durand"
    assert T.fingerprint("a", 1, None) == T.fingerprint("a", "1", "") and T.fingerprint("a") != T.fingerprint("b")


# =========================================================================== jeu fictif, par l'API
@pytest.fixture(scope="module")
def jeu5(client, tmp_path_factory):
    from conftest import new_agency

    out = tmp_path_factory.mktemp("jeu_am_p5")
    m = generate(out)
    a = new_agency(("admin", "viewer", "member"))
    rep = charger(client, a["admin"], out)
    for o in rep["offres"]:
        if o["kind_attendu"] == "situation":
            assert client.post(f"/api/quotes/{o['quote_id']}/classify", json={"doc_kind": "situation"}, headers=a["admin"]).status_code == 200
    # analyse comparative de chaque lot (phase 3) : ses demandes de précision deviennent des observations proposées
    for code, lid in sorted(rep["lots"].items()):
        r = client.post("/api/comparisons", json={"project_id": rep["project_id"], "lot_id": lid}, headers=a["admin"])
        assert r.status_code in (201, 422), r.text
    r = client.post("/api/analysis/proposer", json={"project_id": rep["project_id"]}, headers=a["admin"])
    assert r.status_code == 200, r.text
    return a, rep, m, r.json()


def _obs(client, h, pid, **kw):
    q = "&".join(f"{k}={v}" for k, v in kw.items())
    r = client.get(f"/api/analysis/observations?project_id={pid}" + (f"&{q}" if q else ""), headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _doc_src(o):
    return next(s for s in o["sources"] if s["type"] == "document")


def test_observations_proposees_et_sourcees(client, jeu5):
    a, rep, m, res = jeu5
    h, pid = a["admin"], rep["project_id"]
    obs = _obs(client, h, pid)
    assert res["creees"] == len(obs) >= 20 and res["annotations_proposees"] >= 20
    rules = {o["rule_id"].split(".")[0] for o in obs}
    assert rules == {"devis", "lot", "piece"}  # contrôle des devis, analyse comparative des lots, pièces financières
    for o in obs:
        # rien n'est validé sans une personne ; chaque observation cite le document, sa version et ce qui y est lu
        assert o["status"] == "proposee" and o["origin"] == "regle" and o["rule_id"]
        s = _doc_src(o)
        assert s["version"] >= 1 and 0 < o["confidence"] <= 1
        if "bbox" not in s:
            assert any("position" in x.lower() or "aucune ligne" in x.lower() for x in o["missing_info"]), o["title"]
        txt = " ".join(str(o.get(k) or "") for k in ("title", "observation", "context", "recommendation")).lower()
        assert "irrégulier" not in txt and "irrégulière" not in txt and "fraude" not in txt
    # les constats plantés du jeu fictif sont retrouvés
    titres = " ".join(o["title"] for o in obs)
    for attendu in ("Ligne en double probable – devis D11", "Totaux du devis différents du calcul – devis D06",
                    "Cumul antérieur différent de la situation précédente – Situation de travaux n° 2",
                    "Prestation absente des pièces contractuelles – Facture F-2027-031", "Pièce en double probable – Facture F-2027-014",
                    "Article 5.1 du CCTP", "Plinthes carrelées"):
        assert attendu in titres, attendu
    # relancer l'analyse ne propose pas deux fois le même constat
    r = client.post("/api/analysis/proposer", json={"project_id": pid}, headers=h)
    assert r.json()["creees"] == 0 and r.json()["deja_proposees"] == len(obs)


def test_deux_sens_sur_vingt_observations(client, jeu5):
    """Observation -> document (version, page, zone de la ligne) et annotation -> observation, sur le jeu fictif."""
    a, rep, m, res = jeu5
    h, pid = a["admin"], rep["project_id"]
    obs = [o for o in _obs(client, h, pid) if "bbox" in _doc_src(o)]
    assert len(obs) >= 20
    mesures = []
    for o in obs[:20]:
        src = client.get(f"/api/analysis/observations/{o['id']}/source", headers=h).json()
        s0 = src["sources"][0]
        assert s0["version"] == s0["document"]["current_version"] and not s0["version_depassee"] and s0["position"] == "connue"
        assert s0["page"] >= 1 and s0["fil"] and "› p. " in s0["fil"]
        ann = src["annotations"]
        assert len(ann) == 1 and ann[0]["status"] == "proposee" and ann[0]["origin"] == "regle"
        assert ann[0]["geometry"] == s0["bbox"] and ann[0]["page"] == s0["page"]  # la zone proposée est la position lue de la ligne
        # sens inverse : l'annotation du document ramène à son observation
        doc_ann = client.get(f"/api/analysis/documents/{s0['document']['id']}/annotations", headers=h).json()
        back = next(x for x in doc_ann if x["id"] == ann[0]["id"])
        assert o["id"] in [x["id"] for x in back["observations"]]
        # jamais deux cadres de l'analyse empilés sur la même ligne : une annotation porte alors plusieurs observations
        cadres = [(x["page"], json.dumps(x["geometry"], sort_keys=True)) for x in doc_ann if x["origin"] == "regle"]
        assert len(cadres) == len(set(cadres))
        mesures.append({"observation": o["reference"], "regle": o["rule_id"], "document": s0["document"]["name"],
                        "version": s0["version"], "page": s0["page"], "fil": s0["fil"], "annotation": ann[0]["id"],
                        "type": ann[0]["type_label"], "retour": [x["reference"] for x in back["observations"]]})
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps({"observations_proposees": len(_obs(client, h, pid)), "avec_position": len(obs),
                                  "verifiees_dans_les_deux_sens": len(mesures), "mesures": mesures}, ensure_ascii=False, indent=2),
                      encoding="utf-8")


def test_decision_et_annotations(client, jeu5):
    a, rep, m, res = jeu5
    h, pid = a["admin"], rep["project_id"]
    o = next(x for x in _obs(client, h, pid) if "bbox" in _doc_src(x) and x["rule_id"] == "devis.doublon")
    src = client.get(f"/api/analysis/observations/{o['id']}/source", headers=h).json()
    ann, doc_id = src["annotations"][0], src["sources"][0]["document"]["id"]
    # droits : consulter ne permet pas de proposer ; modifier ne permet pas d'accepter
    assert client.post("/api/analysis/proposer", json={"project_id": pid}, headers=a["viewer"]).status_code == 403
    assert client.post(f"/api/analysis/annotations/{ann['id']}/accepter", json={}, headers=a["member"]).status_code == 403
    assert client.post(f"/api/analysis/observations/{o['id']}/valider", json={}, headers=a["member"]).status_code == 403
    # valider l'observation accepte son annotation proposée ; annuler la décision (Ctrl Z) la remet « à valider »
    assert client.post(f"/api/analysis/observations/{o['id']}/valider", json={}, headers=h).json()["status"] == "validee"
    assert client.get(f"/api/analysis/observations/{o['id']}/source", headers=h).json()["annotations"][0]["status"] == "validee"
    r = client.post(f"/api/analysis/observations/{o['id']}/annuler_decision", json={}, headers=h)
    assert r.json()["status"] == "proposee" and r.json()["validated_by"] is None
    assert client.get(f"/api/analysis/observations/{o['id']}/source", headers=h).json()["annotations"][0]["status"] == "proposee"
    # rejeter : motif obligatoire ; l'annotation proposée est rejetée et n'est plus affichée sur le document
    assert client.post(f"/api/analysis/observations/{o['id']}/rejeter", json={}, headers=h).status_code == 422
    r = client.post(f"/api/analysis/observations/{o['id']}/rejeter", json={"note": "Deux lignes distinctes (deux pièces)"}, headers=h)
    assert r.json()["status"] == "rejetee"
    assert ann["id"] not in [x["id"] for x in client.get(f"/api/documents/{doc_id}/annotations", headers=h).json()]
    assert ann["id"] not in [x["id"] for x in client.get(f"/api/analysis/documents/{doc_id}/annotations", headers=h).json()]
    # un constat rejeté n'est pas reproposé
    assert client.post("/api/analysis/proposer", json={"project_id": pid}, headers=h).json()["creees"] == 0
    # accepter seule une annotation proposée (sans toucher à l'observation)
    o2 = next(x for x in _obs(client, h, pid) if "bbox" in _doc_src(x) and x["status"] == "proposee")
    a2 = client.get(f"/api/analysis/observations/{o2['id']}/source", headers=h).json()["annotations"][0]
    r = client.post(f"/api/analysis/annotations/{a2['id']}/accepter", json={}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "validee"
    assert client.post(f"/api/analysis/annotations/{a2['id']}/accepter", json={}, headers=h).status_code == 409
    assert client.get(f"/api/analysis/observations/{o2['id']}", headers=h).json()["status"] == "proposee"


def test_annoter_toujours_rattache_a_une_observation(client, jeu5):
    a, rep, m, res = jeu5
    h, pid = a["admin"], rep["project_id"]
    o = next(x for x in _obs(client, h, pid) if "bbox" not in _doc_src(x) and _doc_src(x).get("page"))
    s = _doc_src(o)
    base = {"document_id": s["document_id"], "version_number": s["version"], "page": s["page"]}
    from app.db import SessionLocal
    from app.models import DocumentVersion

    def sha():
        with SessionLocal() as db:
            v = db.query(DocumentVersion).filter(DocumentVersion.document_id == s["document_id"], DocumentVersion.number == 1).one()
            from app.services import storage
            return v.sha256, hashlib.sha256(storage.path_for(v.storage_key).read_bytes()).hexdigest()
    avant = sha()
    # refus : sans observation, type inconnu, flèche trop courte, zone hors page
    for bad, code in (({"annotation_type": "erreur", "kind": "zone", "geometry": {"x": .1, "y": .1, "w": .2, "h": .05}, "text": "x"}, 422),
                      ({"annotation_type": "faux", "observation_ids": [o["id"]], "geometry": {"x": .1, "y": .1, "w": .2, "h": .05}}, 422),
                      ({"annotation_type": "question", "kind": "fleche", "observation_ids": [o["id"]], "arrow": {"x1": .1, "y1": .1, "x2": .1, "y2": .1}}, 422),
                      ({"annotation_type": "question", "observation_ids": [o["id"]], "geometry": {"x": .9, "y": .1, "w": .2, "h": .05}}, 422)):
        assert client.post("/api/analysis/annoter", json={**base, **bad}, headers=h).status_code == code
    # zone posée à la main sur une observation sans position : liée, validée (posée par une personne), du type choisi
    r = client.post("/api/analysis/annoter", json={**base, "annotation_type": "a_verifier", "kind": "zone", "observation_ids": [o["id"]],
                                                   "geometry": {"x": .08, "y": .3, "w": .6, "h": .04}, "text": "Ligne concernée"}, headers=h)
    assert r.status_code == 201, r.text
    zone = r.json()
    assert zone["status"] == "validee" and zone["origin"] == "utilisateur" and zone["mark"] == "!" and zone["observations"][0]["id"] == o["id"]
    # flèche rattachée à une nouvelle observation, dont la source est remplie d'office
    r = client.post("/api/analysis/annoter", json={**base, "annotation_type": "question", "kind": "fleche",
                                                   "arrow": {"x1": .7, "y1": .2, "x2": .5, "y2": .31},
                                                   "observation": {"title": "Montant à confirmer", "observation": "Montant illisible sur le scan."}},
                    headers=h)
    assert r.status_code == 201, r.text
    fl = r.json()
    assert fl["arrow"] == {"x1": .7, "y1": .2, "x2": .5, "y2": .31} and fl["geometry"]["w"] == pytest.approx(.2)
    neuve = client.get(f"/api/analysis/observations/{fl['observations'][0]['id']}", headers=h).json()
    assert neuve["status"] == "proposee" and neuve["origin"] == "utilisateur"
    assert _doc_src(neuve) == {"type": "document", "document_id": s["document_id"], "version": s["version"], "page": s["page"],
                               "bbox": fl["geometry"]}
    # une annotation peut porter plusieurs observations : toutes sont affichées
    r = client.post(f"/api/analysis/annotations/{zone['id']}/lier", json={"observation_id": neuve["id"]}, headers=h)
    assert sorted(x["id"] for x in r.json()["observations"]) == sorted([o["id"], neuve["id"]])
    # rejeter l'une ne fait pas disparaître une annotation qui porte encore l'autre
    client.post(f"/api/analysis/observations/{neuve['id']}/rejeter", json={"note": "Lisible sur l'original"}, headers=h)
    ids = [x["id"] for x in client.get(f"/api/analysis/documents/{s['document_id']}/annotations", headers=h).json()]
    assert zone["id"] in ids
    assert client.post(f"/api/analysis/annotations/{fl['id']}/delier", json={"observation_id": neuve["id"]}, headers=h).status_code == 409
    # le fichier original n'est pas modifié
    assert sha() == avant and avant[0] == avant[1]
    # isolation : une autre agence ne voit ni la source ni les annotations
    from conftest import new_agency

    b = new_agency(("admin",))
    assert client.get(f"/api/analysis/observations/{o['id']}/source", headers=b["admin"]).status_code == 404
    assert client.get(f"/api/analysis/documents/{s['document_id']}/annotations", headers=b["admin"]).status_code == 404
    assert client.post("/api/analysis/annoter", json={**base, "annotation_type": "question", "observation_ids": [o["id"]],
                                                      "geometry": {"x": .1, "y": .1, "w": .1, "h": .1}}, headers=b["admin"]).status_code == 404


def test_nouvelle_version_observations_a_revoir(client, jeu5):
    a, rep, m, res = jeu5
    h, pid = a["admin"], rep["project_id"]
    obs = [x for x in _obs(client, h, pid) if x["status"] in ("proposee", "validee")]
    o = next(x for x in obs if x["rule_id"].startswith("lot.") and "bbox" in _doc_src(x))
    doc_id = _doc_src(o)["document_id"]
    cites = [x for x in obs if any(s.get("document_id") == doc_id for s in x["sources"])]
    autres = [x for x in obs if x not in cites]
    client.post(f"/api/analysis/observations/{o['id']}/valider", json={}, headers=h)
    data = client.get(f"/api/documents/{doc_id}/download", headers=h).content
    d = client.get(f"/api/documents/{doc_id}", headers=h).json()
    r = client.post(f"/api/documents/{doc_id}/versions", files={"file": (d["name"], data + b"\n", "application/octet-stream")},
                    data={"comment": "Version corrigée par l'entreprise"}, headers=h)
    assert r.status_code == 201, r.text
    for x in cites:
        assert client.get(f"/api/analysis/observations/{x['id']}", headers=h).json()["status"] == "a_revoir"
    assert all(client.get(f"/api/analysis/observations/{x['id']}", headers=h).json()["status"] == x["status"] for x in autres[:5])
    s0 = client.get(f"/api/analysis/observations/{o['id']}/source", headers=h).json()["sources"][0]
    assert s0["version_depassee"] and s0["version"] == 1 and s0["document"]["current_version"] == 2
    assert s0["avertissement"] == "Observation établie sur la version 1 ; une version 2 existe."
    # l'annotation reste sur la version qu'elle commente
    assert client.get(f"/api/analysis/documents/{doc_id}/annotations?version=1", headers=h).json()
    assert client.get(f"/api/analysis/documents/{doc_id}/annotations", headers=h).json() == []
    # une observation « à revoir » se valide de nouveau ou se rejette
    assert client.post(f"/api/analysis/observations/{o['id']}/valider", json={}, headers=h).json()["status"] == "validee"
