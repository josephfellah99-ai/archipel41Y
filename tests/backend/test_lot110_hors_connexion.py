"""1.10, refonte étape 1 — sécurité des données hors connexion, côté serveur.

M3 : la protection contre les doublons des créations rejouées (X-Client-Id) ne doit plus disparaître au redémarrage du
serveur. Le redémarrage est simulé en vidant la mémoire du processus : seule la base peut alors reconnaître le rejeu.
"""
import uuid
from datetime import timedelta

from conftest import new_agency


def _actions(client, h, pid, title):
    return [x["title"] for x in client.get(f"/api/actions?project_id={pid}", headers=h).json()].count(title)


def test_rejeu_apres_redemarrage_du_serveur_sans_doublon(client):
    from app.main import IDEMPOTENCY

    a = new_agency(("admin",))
    p = client.post("/api/projects", json={"code": "RED", "name": "Redémarrage"}, headers=a["admin"]).json()
    cid = str(uuid.uuid4())
    h = {**a["admin"], "X-Client-Id": cid}
    r1 = client.post("/api/actions", json={"project_id": p["id"], "title": "Saisie avant la coupure"}, headers=h)
    assert r1.status_code == 201
    IDEMPOTENCY.memory.clear()  # le serveur redémarre : la mémoire du processus est perdue
    r2 = client.post("/api/actions", json={"project_id": p["id"], "title": "Saisie avant la coupure"}, headers=h)
    assert r2.status_code == 201 and r2.headers.get("x-idempotent-replay") == "1"
    assert r2.json()["id"] == r1.json()["id"]
    assert _actions(client, a["admin"], p["id"], "Saisie avant la coupure") == 1


def test_cle_liee_a_la_personne_meme_apres_redemarrage(client):
    from app.main import IDEMPOTENCY

    a = new_agency(("admin", "member"))
    cid = str(uuid.uuid4())
    r1 = client.post("/api/clients", json={"name": "Client de l'admin"}, headers={**a["admin"], "X-Client-Id": cid})
    assert r1.status_code == 201
    IDEMPOTENCY.memory.clear()
    r = client.post("/api/clients", json={"name": "Client du collaborateur"}, headers={**a["member"], "X-Client-Id": str(uuid.uuid4())})
    assert r.status_code == 201
    r = client.post("/api/companies", json={"name": "Entreprise du collaborateur"}, headers={**a["member"], "X-Client-Id": cid})
    assert r.headers.get("x-idempotent-replay") is None  # jamais la réponse d'une autre personne
    # même identifiant réutilisé par une autre personne de l'agence : l'objet existant n'est jamais écrasé
    r = client.post("/api/clients", json={"name": "Autre client"}, headers={**a["member"], "X-Client-Id": cid})
    assert r.headers.get("x-idempotent-replay") is None and r.json()["name"] == "Client de l'admin"
    names = [c["name"] for c in client.get("/api/clients", headers=a["admin"]).json()]
    assert "Autre client" not in names and names.count("Client de l'admin") == 1
    # et une AUTRE agence ne peut rien lire avec cet identifiant
    b = new_agency(("admin",))
    r = client.post("/api/clients", json={"name": "Intrus"}, headers={**b["admin"], "X-Client-Id": cid})
    assert r.status_code == 404 and "Client de l'admin" not in r.text


def test_refus_non_memorise_et_purge_apres_24h(client):
    from app.db import SessionLocal, utcnow
    from app.main import IDEMPOTENCY
    from app.models import IdempotencyKey

    a = new_agency(("admin",))
    p = client.post("/api/projects", json={"code": "PUR", "name": "Purge"}, headers=a["admin"]).json()
    cid = str(uuid.uuid4())
    bad = client.post("/api/actions", json={"project_id": p["id"]}, headers={**a["admin"], "X-Client-Id": cid})
    assert bad.status_code == 422
    IDEMPOTENCY.memory.clear()
    good = client.post("/api/actions", json={"project_id": p["id"], "title": "Corrigée"}, headers={**a["admin"], "X-Client-Id": cid})
    assert good.status_code == 201 and good.headers.get("x-idempotent-replay") is None
    # une réponse de plus de 24 h ne sert plus : elle est ignorée puis purgée
    with SessionLocal() as db:
        for row in db.query(IdempotencyKey).filter(IdempotencyKey.user_id == a["admin_id"]):
            row.created_at = utcnow() - timedelta(hours=25)
        db.commit()
    IDEMPOTENCY.memory.clear()
    again = client.post("/api/actions", json={"project_id": p["id"], "title": "Corrigée"}, headers={**a["admin"], "X-Client-Id": cid})
    assert again.headers.get("x-idempotent-replay") is None
    IDEMPOTENCY._writes = 0  # force la purge à la prochaine écriture
    client.post("/api/actions", json={"project_id": p["id"], "title": "Déclencheur"}, headers={**a["admin"], "X-Client-Id": str(uuid.uuid4())})
    with SessionLocal() as db:
        old = db.query(IdempotencyKey).filter(IdempotencyKey.created_at < utcnow() - timedelta(hours=24)).count()
    assert old == 0


# ---------------------------------------------------------------------------------------- étape 2 : travail hors connexion
def _purge_idempotence(user_id):
    """Simule un rejeu tardif (plus de 24 h, ou mémoire anti-doublon perdue) : seul l'identifiant de l'objet protège alors."""
    from app.db import SessionLocal
    from app.main import IDEMPOTENCY
    from app.models import IdempotencyKey

    IDEMPOTENCY.memory.clear()
    with SessionLocal() as db:
        db.query(IdempotencyKey).filter(IdempotencyKey.user_id == user_id).delete()
        db.commit()


def test_tache_creee_hors_connexion_garde_son_identifiant_et_reste_unique(client):
    a = new_agency(("admin", "member"))
    p = client.post("/api/projects", json={"code": "HL2", "name": "Hors ligne étape 2"}, headers=a["admin"]).json()
    cid = str(uuid.uuid4())
    h = {**a["admin"], "X-Client-Id": cid}
    r1 = client.post("/api/actions", json={"project_id": p["id"], "title": "Relever les cotes"}, headers=h)
    assert r1.status_code == 201 and r1.json()["id"] == cid
    # un changement de statut saisi hors connexion APRÈS la création vise cet identifiant : il s'applique au rejeu
    t = client.post(f"/api/actions/{cid}/transition", json={"to": "en_cours"}, headers={**a["admin"], "X-Client-Id": str(uuid.uuid4())})
    assert t.status_code == 200 and t.json()["status"] == "en_cours"
    _purge_idempotence(a["admin_id"])
    r2 = client.post("/api/actions", json={"project_id": p["id"], "title": "Relever les cotes"}, headers=h)
    assert r2.json()["id"] == cid and r2.json()["status"] == "en_cours"  # la tâche existante, jamais une copie ni un retour en arrière
    titles = [x["title"] for x in client.get(f"/api/actions?project_id={p['id']}", headers=a["admin"]).json()]
    assert titles.count("Relever les cotes") == 1
    # le même identifiant depuis une autre agence ne donne rien
    b = new_agency(("admin",))
    r = client.post("/api/actions", json={"title": "Intrusion"}, headers={**b["admin"], "X-Client-Id": cid})
    assert r.status_code == 404 and "Relever les cotes" not in r.text


def test_commentaire_hors_connexion_unique_et_reserve_a_son_auteur(client):
    a = new_agency(("admin", "member"))
    p = client.post("/api/projects", json={"code": "HLC", "name": "Commentaires"}, headers=a["admin"]).json()
    t = client.post("/api/actions", json={"project_id": p["id"], "title": "Tâche commentée"}, headers=a["admin"]).json()
    cid = str(uuid.uuid4())
    body = {"entity": "actions", "entity_id": t["id"], "body": "Écrit dans le train"}
    r1 = client.post("/api/comments", json=body, headers={**a["admin"], "X-Client-Id": cid})
    assert r1.status_code == 201 and r1.json()["id"] == cid
    _purge_idempotence(a["admin_id"])
    r2 = client.post("/api/comments", json=body, headers={**a["admin"], "X-Client-Id": cid})
    assert r2.json()["id"] == cid
    rows = client.get(f"/api/comments?entity=actions&entity_id={t['id']}", headers=a["admin"]).json()
    assert [c["body"] for c in rows].count("Écrit dans le train") == 1
    # un collègue qui réutiliserait cet identifiant ne reçoit jamais le message d'un autre
    r = client.post("/api/comments", json={**body, "body": "Autre"}, headers={**a["member"], "X-Client-Id": cid})
    assert r.status_code == 404 and "train" not in r.text


def test_modification_concurrente_refusee_avec_la_version_du_serveur(client):
    """La fusion proposée dans le navigateur repose sur ce refus : 409, rien d'enregistré, version actuelle fournie."""
    a = new_agency(("admin", "member"))
    p = client.post("/api/projects", json={"code": "CNF", "name": "Conflit"}, headers=a["admin"]).json()
    t = client.post("/api/actions", json={"project_id": p["id"], "title": "Plan de façade", "description": "v1"}, headers=a["admin"]).json()
    ok = client.put(f"/api/actions/{t['id']}", json={"title": "Plan de façade (Bruno)", "version": t["version"]}, headers=a["member"])
    assert ok.status_code == 200
    late = client.put(f"/api/actions/{t['id']}", json={"title": "Plan de façade", "description": "Description d'Alice", "version": t["version"]},
                      headers=a["admin"])
    assert late.status_code == 409
    cur = late.json()["detail"]["current"]
    assert cur["title"] == "Plan de façade (Bruno)" and cur["description"] == "v1" and cur["version"] == t["version"] + 1
    # fusion : le titre de Bruno, la description d'Alice, sur la version actuelle
    merged = client.put(f"/api/actions/{t['id']}", json={"title": cur["title"], "description": "Description d'Alice", "version": cur["version"]},
                        headers=a["admin"])
    assert merged.status_code == 200
    d = client.get(f"/api/actions/{t['id']}", headers=a["admin"]).json()
    assert d["title"] == "Plan de façade (Bruno)" and d["description"] == "Description d'Alice"
