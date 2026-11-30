"""Audit 1.6 — traçabilité des actions sensibles et protection des journaux.

TRA-01  chaque action sensible laisse une entrée (auteur, date, nature, entité) : échec de connexion, changement de mot de
        passe, changement de rôle, téléchargement, invitation, contrat et avenant signés, facture et avoir émis, encaissement,
        coût horaire, export du journal ;
TRA-02  aucun secret dans les journaux : ni mot de passe en clair, ni jeton d'accès, dans l'activité, les connexions,
        les erreurs ou l'historique des modifications ;
TRA-03  journaux protégés : aucune route ne modifie ou ne supprime une entrée ; un collaborateur ne lit ni les connexions,
        ni les erreurs, ni l'intégrité ; une altération directe en base est détectée par le contrôle de chaînage ;
TRA-04  cloisonnement du journal : un collaborateur sans accès « Coûts et rentabilité » ou « Honoraires » ne voit ni les
        coûts horaires individuels ni la facturation de l'agence, y compris dans l'export du journal (constat de l'audit 1.6).
"""
import csv
import io

from conftest import PASSWORD, new_agency


def _acts(client, h, **params):
    q = "&".join(f"{k}={v}" for k, v in {"limit": 200, **params}.items())
    return client.get(f"/api/history/activity?{q}", headers=h).json()["items"]


def _scenario(client):
    a = new_agency(("admin", "manager", "member"))
    h = a["admin"]
    client.put("/api/agency", json={"siret": "12345678900011", "address": "1 rue X"}, headers=h)
    cl = client.post("/api/clients", json={"name": "MOA"}, headers=h).json()
    p = client.post("/api/projects", json={"code": "TRA", "name": "Traçabilité", "client_id": cl["id"],
                                           "team": [{"user_id": a["member_id"], "role": "x"}]}, headers=h).json()
    k = client.post("/api/fee-contracts", json={"project_id": p["id"], "lines": [{"phase_code": "ESQ", "amount_ht": 1000}]}, headers=h).json()
    client.post(f"/api/fee-contracts/{k['id']}/sign", json={}, headers=h)
    av = client.post(f"/api/fee-contracts/{k['id']}/amendments", json={"title": "+", "lines": [{"phase_code": "ESQ", "amount_ht": 100}]}, headers=h).json()
    client.post(f"/api/fee-amendments/{av['id']}/sign", json={}, headers=h)
    inv = client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": k["id"], "lines": [{"phase_code": "ESQ", "amount_ht": 500}]}, headers=h).json()
    client.post(f"/api/fee-invoices/{inv['id']}/issue", json={}, headers=h)
    cr = client.post(f"/api/fee-invoices/{inv['id']}/credit", json={"reason": "remise", "amount_ht": 50}, headers=h).json()
    client.post(f"/api/fee-invoices/{cr['id']}/issue", json={}, headers=h)
    client.post(f"/api/fee-invoices/{inv['id']}/payments", json={"amount_ttc": 100}, headers=h)
    client.post("/api/cost-rates", json={"user_id": a["member_id"], "hourly_cost": 47.5, "valid_from": "2026-01-01"}, headers=h)
    return a, p, inv


def test_tra01_actions_sensibles_tracees(client):
    a, p, inv = _scenario(client)
    h = a["admin"]
    assert client.post("/api/auth/login", json={"email": a["member_email"], "password": "mauvais-mot-de-passe"}).status_code == 401
    assert client.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "Nouveau-mot-de-passe-2026!"},
                       headers=a["manager"]).status_code == 200
    r = client.put(f"/api/users/{a['member_id']}", json={"role": "viewer"}, headers=h)
    assert r.status_code == 200, r.text
    doc = client.post("/api/documents/upload", files={"files": ("note.txt", b"contenu")}, data={"project_id": p["id"]}, headers=h).json()["documents"][0]
    client.get(f"/api/documents/{doc['id']}/download", headers=h)
    client.post("/api/invitations", json={"kind": "projet", "project_ids": [p["id"]], "label": "MOA", "modules": ["fiche"]}, headers=h)
    client.get("/api/history/activity/export?fmt=csv", headers=h)
    items = _acts(client, h)
    actions = {x["action"] for x in items}
    for expected in ("login_failed", "password_change", "role_change", "download", "invitation_creee", "contrat_signe", "avenant_signe",
                     "facture_emise", "export"):
        assert expected in actions, (expected, sorted(actions))
    ent = {(x["action"], x["entity"]) for x in items}
    assert ("create", "fee_payments") in ent and ("create", "cost_rates") in ent
    emitted = [x for x in items if x["action"] == "facture_emise"]
    assert len(emitted) == 2 and any("avoir" in x["summary"] for x in emitted)  # facture ET avoir
    for x in items:
        assert x["at"] and x["action"] and (x["user"] or x["action"] == "login_failed")


def test_tra02_aucun_secret_dans_les_journaux(client):
    a, p, inv = _scenario(client)
    tok = a["member"]["Authorization"].split()[1]
    client.post("/api/auth/login", json={"email": a["member_email"], "password": "Secret-Faux-123!"})
    client.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "Secret-Neuf-456!"}, headers=a["member"])
    client.get("/api/route-inexistante?token=" + tok, headers=a["member"])
    from sqlalchemy import text

    from app.db import SessionLocal

    with SessionLocal() as s:
        for table in ("audit_logs", "connection_logs", "error_logs", "change_log"):
            dump = " ".join(str(r) for r in s.execute(text(f"SELECT * FROM {table} WHERE agency_id = :a"), {"a": a["agency_id"]}))
            for secret in ("Secret-Faux-123!", "Secret-Neuf-456!", PASSWORD, tok):
                assert secret not in dump, (table, secret[:12])


def test_tra03_journaux_proteges(client):
    a, p, inv = _scenario(client)
    h = a["admin"]
    e = _acts(client, h)[0]
    for m in ("put", "patch", "delete"):
        r = getattr(client, m)(f"/api/history/activity/{e['id']}", headers=h)
        assert r.status_code in (404, 405), (m, r.status_code)
    for path in ("/api/history/connections", "/api/history/errors", "/api/history/integrity", "/api/history/connections/export",
                 "/api/history/errors/export"):
        assert client.get(path, headers=a["member"]).status_code == 403, path
    assert client.post("/api/history/purge", headers=a["member"]).status_code == 403
    assert client.get("/api/history/integrity", headers=h).json()["intact"] is True
    # 1) modification directe en base : refusée par la base elle-même (déclencheur)
    import pytest
    from sqlalchemy.exc import IntegrityError, InternalError, ProgrammingError

    from app.db import SessionLocal
    from app.models import AuditLog

    with SessionLocal() as s:
        row = s.get(AuditLog, e["id"])
        row.summary = (row.summary or "") + " (falsifié)"
        with pytest.raises((IntegrityError, InternalError, ProgrammingError)):
            s.commit()
        s.rollback()
    # suppression directe : refusée par PostgreSQL (serveur) ; sur SQLite (poste mono-utilisateur) elle est DÉTECTÉE par le
    # chaînage (choix documenté, migration 0003) — on supprime une entrée intermédiaire et le contrôle doit la signaler
    victim = _acts(client, h)[3]["id"]
    with SessionLocal() as s:
        if s.bind.dialect.name == "postgresql":
            with pytest.raises((IntegrityError, InternalError, ProgrammingError)):
                s.query(AuditLog).filter(AuditLog.id == victim).delete()
                s.commit()
            s.rollback()
        else:
            s.query(AuditLog).filter(AuditLog.id == victim).delete()
            s.commit()
            chk = client.get("/api/history/integrity", headers=h).json()
            assert chk["intact"] is False and any(x["probleme"] == "entrée précédente supprimée" for x in chk["anomalies"])
    # 2) entrée forgée hors application (insertion directe, empreinte inventée) → détectée par le chaînage
    from datetime import datetime, timezone

    with SessionLocal() as s:
        s.add(AuditLog(agency_id=a["agency_id"], action="validate", entity="fee_invoices", summary="validation forgée",
                       at=datetime.now(timezone.utc), hash="0" * 64, prev_hash=None))
        s.commit()
    chk = client.get("/api/history/integrity", headers=h).json()
    assert chk["intact"] is False and any(x["probleme"] == "contenu modifié après enregistrement" for x in chk["anomalies"])


def test_tra04_cloisonnement_du_journal(client):
    a, p, inv = _scenario(client)
    for who in ("member",):
        items = _acts(client, a[who])
        ents = {x["entity"] for x in items}
        assert "cost_rates" not in ents, ents
        assert not ents & {"fee_invoices", "fee_payments", "fee_contracts", "fee_amendments"}, ents
        assert "47.5" not in str(items) and "47,5" not in str(items)
        exp = client.get("/api/history/activity/export?fmt=csv", headers=a[who])
        assert exp.status_code == 200
        body = exp.content.decode("utf-8-sig")
        assert "cost_rates" not in body and "47.5" not in body and "fee_invoices" not in body
        assert len(list(csv.reader(io.StringIO(body), delimiter=";"))) >= 1
    # l'administrateur voit tout
    ents = {x["entity"] for x in _acts(client, a["admin"])}
    assert {"cost_rates", "fee_invoices", "fee_payments"} <= ents
