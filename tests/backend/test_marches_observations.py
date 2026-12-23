"""Analyse des marchés, phase 0 : observations sourcées (ai/analysis/observations.py, routeur /api/analysis).

Exigences vérifiées :
- « jamais d'observation sans source » : refus explicite, côté règles ET côté serveur ;
- une source doit exister dans l'agence et dans le projet (document, version, page, ligne, poste, exigence) ;
- une valeur citée porte sa provenance ; une valeur « non disponible » n'a pas de nombre ; une valeur calculée a sa formule ;
- la validation est humaine et réservée aux rôles qui valident ; modifier une observation validée la renvoie en validation ;
- un projet confidentiel reste invisible hors de son équipe.
"""
import pytest

from ai.analysis import observations as rules

from conftest import DEMO, new_agency, upload


def _payload(**kw):
    base = {"level": 1, "nature": "erreur_certaine", "title": "Erreur de multiplication", "confidence": 0.95,
            "observation": "4 × 890,00 = 3 560,00 € ; le devis indique 3 650,00 €.", "origin": "regle", "rule_id": "arith.ligne",
            "values": [{"label": "Total recalculé", "value": 3560.0, "unit": "€ HT", "provenance": "calcule", "formula": "4 × 890,00"}]}
    base.update(kw)
    return base


# ------------------------------------------------------------------ règles pures
def test_aucune_observation_sans_source():
    for sources in (None, [], "doc"):
        with pytest.raises(rules.ObservationInvalide, match="au moins une source"):
            rules.normalise(_payload(sources=sources))


@pytest.mark.parametrize("src,msg", [
    ({"type": "photo"}, "Type de source inconnu"),
    ({"type": "document"}, "document manquant"),
    ({"type": "document", "document_id": "0123456789abcdef", "bbox": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.1}}, "exige le numéro de page"),
    ({"type": "document", "document_id": "0123456789abcdef", "page": 1, "bbox": {"x": 0.9, "y": 0.1, "w": 0.2, "h": 0.1}}, "limites de la page"),
    ({"type": "document", "document_id": "0123456789abcdef", "page": 0}, "page invalide"),
    ({"type": "ligne_devis"}, "ligne de devis manquant"),
])
def test_source_invalide_refusee(src, msg):
    with pytest.raises(rules.ObservationInvalide, match=msg):
        rules.normalise(_payload(sources=[src]))


def test_provenance_des_valeurs():
    src = [{"type": "document", "document_id": "0123456789abcdef", "page": 2}]
    with pytest.raises(rules.ObservationInvalide, match="formule"):
        rules.normalise(_payload(sources=src, values=[{"label": "Total", "value": 10, "provenance": "calcule"}]))
    with pytest.raises(rules.ObservationInvalide, match="aucune valeur"):
        rules.normalise(_payload(sources=src, values=[{"label": "Épaisseur", "value": 100, "provenance": "non_disponible"}]))
    with pytest.raises(rules.ObservationInvalide, match="provenance inconnue"):
        rules.normalise(_payload(sources=src, values=[{"label": "PU", "value": 10, "provenance": "devine"}]))
    with pytest.raises(rules.ObservationInvalide, match="IA ne peut pas"):
        rules.normalise(_payload(sources=src, origin="ia", values=[{"label": "PU", "value": 10, "provenance": "confirme"}]))
    ok = rules.normalise(_payload(sources=src, values=[{"label": "Épaisseur", "provenance": "non_disponible"}]))
    assert ok["values"][0]["value"] is None


def test_nature_niveau_confiance():
    src = [{"type": "poste_dpgf", "dpgf_item_id": "0123456789abcdef"}]
    for kw, msg in (({"nature": "grave"}, "Nature"), ({"level": 4}, "Niveau"), ({"confidence": 1.2}, "compris entre 0 et 1"),
                    ({"confidence": None}, "confiance manquant"), ({"title": " "}, "intitulé")):
        with pytest.raises(rules.ObservationInvalide, match=msg):
            rules.normalise(_payload(sources=src, **kw))


def test_transitions():
    assert rules.transition("proposee", "valider") == "validee"
    assert rules.transition("validee", "resoudre") == "resolue"
    assert rules.transition("validee", "source_modifiee") == "a_revoir"
    with pytest.raises(rules.TransitionInterdite):
        rules.transition("proposee", "resoudre")
    with pytest.raises(rules.TransitionInterdite):
        rules.transition("resolue", "valider")


def test_reference_unique_sans_compteur():
    refs = {rules.new_reference() for _ in range(2000)}
    assert len(refs) == 2000 and all(r.startswith("A41-OBS-") and len(r) == 16 for r in refs)


# ------------------------------------------------------------------ serveur
@pytest.fixture
def devis(client, agency, project):
    lot = client.post("/api/lots", json={"project_id": project["id"], "code": "02", "name": "Gros œuvre"}, headers=agency["admin"]).json()
    r = upload(client, agency["admin"], DEMO / "Devis_BatiOuest_Lot02_GrosOeuvre.pdf", "/api/quotes/import",
               project_id=project["id"], lot_id=lot["id"])
    assert r.status_code == 201, r.text
    q = r.json()[0]["quote"]
    return {"lot": lot, "quote": q, "line": q["lines"][0]}


def _src(devis, **kw):
    q = devis["quote"]
    return [{"type": "document", "document_id": q["document_id"], "version": 1, "page": 1,
             "bbox": {"x": 0.08, "y": 0.31, "w": 0.84, "h": 0.02}, "excerpt": devis["line"]["designation"], **kw},
            {"type": "ligne_devis", "quote_line_id": devis["line"]["id"]}]


def test_creation_et_lecture(client, agency, project, devis):
    body = _payload(project_id=project["id"], lot_id=devis["lot"]["id"], quote_id=devis["quote"]["id"], sources=_src(devis))
    r = client.post("/api/analysis/observations", json=body, headers=agency["member"])
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["status"] == "proposee" and o["reference"].startswith("A41-OBS-") and o["nature_label"] == "Erreur certaine"
    assert o["sources"][0]["bbox"] == {"x": 0.08, "y": 0.31, "w": 0.84, "h": 0.02}
    lst = client.get(f"/api/analysis/observations?project_id={project['id']}&lot_id={devis['lot']['id']}", headers=agency["viewer"]).json()
    assert [x["id"] for x in lst] == [o["id"]]
    assert client.get("/api/analysis/meta", headers=agency["viewer"]).json()["provenances"]["ia"] == "Interprété par l'IA"


def test_serveur_refuse_sans_source(client, agency, project):
    r = client.post("/api/analysis/observations", json=_payload(project_id=project["id"], sources=[]), headers=agency["member"])
    assert r.status_code == 422 and "au moins une source" in r.json()["detail"]


def test_sources_controlees_en_base(client, agency, project, devis):
    def post(sources, h=agency["member"], **kw):
        return client.post("/api/analysis/observations", json=_payload(project_id=project["id"], sources=sources, **kw), headers=h)

    doc = devis["quote"]["document_id"]
    assert "introuvable" in post([{"type": "document", "document_id": "0" * 32}]).json()["detail"]
    assert "version 9" in post([{"type": "document", "document_id": doc, "version": 9}]).json()["detail"]
    assert "page 99" in post([{"type": "document", "document_id": doc, "page": 99}]).json()["detail"]
    assert "ligne de devis" in post([{"type": "ligne_devis", "quote_line_id": "0" * 32}]).json()["detail"]
    # source d'un autre projet de la même agence
    other = client.post("/api/projects", json={"code": "T-02", "name": "Autre projet"}, headers=agency["admin"]).json()
    r = client.post("/api/analysis/observations", json=_payload(project_id=other["id"], sources=_src(devis)), headers=agency["member"])
    assert r.status_code == 422 and "autre projet" in r.json()["detail"]
    # lot d'un autre projet
    assert "n'appartient pas" in post(_src(devis), lot_id=client.post(
        "/api/lots", json={"project_id": other["id"], "code": "01", "name": "X"}, headers=agency["admin"]).json()["id"]).json()["detail"]
    # source d'une autre agence
    b = new_agency(("admin",))
    pb = client.post("/api/projects", json={"code": "B-01", "name": "Projet B"}, headers=b["admin"]).json()
    r = client.post("/api/analysis/observations", json=_payload(project_id=pb["id"], sources=_src(devis)), headers=b["admin"])
    assert r.status_code == 422 and "introuvable" in r.json()["detail"]


def test_validation_humaine_et_droits(client, agency, project, devis):
    o = client.post("/api/analysis/observations", json=_payload(project_id=project["id"], sources=_src(devis)), headers=agency["member"]).json()
    url = f"/api/analysis/observations/{o['id']}"
    assert client.post(url + "/valider", json={}, headers=agency["member"]).status_code == 403
    assert client.post(url + "/valider", json={}, headers=agency["viewer"]).status_code == 403
    assert client.post(url + "/resoudre", json={}, headers=agency["manager"]).status_code == 409  # pas encore validée
    v = client.post(url + "/valider", json={"version": o["version"]}, headers=agency["manager"])
    assert v.status_code == 200 and v.json()["status"] == "validee" and v.json()["validated_by"] == agency["manager_id"]
    # modifier le contenu d'une observation validée la renvoie en validation
    e = client.put(url, json={"version": v.json()["version"], "recommendation": "Demander un devis rectificatif."}, headers=agency["member"])
    assert e.status_code == 200 and e.json()["status"] == "proposee" and e.json()["validated_by"] is None
    # rejeter exige un motif ; une observation validée ne se supprime pas
    assert client.post(url + "/rejeter", json={}, headers=agency["manager"]).status_code == 422
    v2 = client.post(url + "/valider", json={}, headers=agency["manager"]).json()
    assert client.delete(url, headers=agency["admin"]).status_code == 409
    r = client.post(url + "/resoudre", json={"note": "Devis rectificatif reçu le 20/12."}, headers=agency["member"])
    assert r.json()["status"] == "resolue" and v2["status"] == "validee"
    assert client.put(url, json={"title": "Autre"}, headers=agency["member"]).status_code == 409
    assert client.post(url + "/source_modifiee", json={}, headers=agency["manager"]).status_code == 404  # action interne
    # conflit de version : rien n'est écrasé
    assert client.put(url, json={"version": 1, "title": "X"}, headers=agency["member"]).status_code == 409


def test_suppression(client, agency, project, devis):
    o = client.post("/api/analysis/observations", json=_payload(project_id=project["id"], sources=_src(devis)), headers=agency["member"]).json()
    url = f"/api/analysis/observations/{o['id']}"
    assert client.delete(url, headers=agency["viewer"]).status_code == 403
    assert client.delete(url, headers=agency["member"]).status_code == 200
    assert client.get(url, headers=agency["member"]).status_code == 404


def test_projet_confidentiel(client, agency, project, devis):
    from app.db import SessionLocal
    from app.models import Project

    o = client.post("/api/analysis/observations", json=_payload(project_id=project["id"], sources=_src(devis)), headers=agency["admin"]).json()
    db = SessionLocal()
    db.get(Project, project["id"]).confidential = True
    db.commit()
    db.close()
    assert client.get(f"/api/analysis/observations/{o['id']}", headers=agency["member"]).status_code in (403, 404)
    assert client.get(f"/api/analysis/observations?project_id={project['id']}", headers=agency["member"]).status_code == 403
    assert client.get(f"/api/analysis/observations?project_id={project['id']}", headers=agency["manager"]).status_code == 200
