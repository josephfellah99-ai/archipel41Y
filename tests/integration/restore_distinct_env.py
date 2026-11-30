"""Restauration réelle dans un environnement DISTINCT : serveur A (SQLite) → sauvegarde → serveur B (PostgreSQL,
autre dossier de données, autre clé secrète) → restauration → comparaison point par point.

    ARCHIPEL_TEST_DATABASE_URL=postgresql+psycopg://… .venv/bin/python tests/integration/restore_distinct_env.py
Résultat écrit dans tests/reports/restauration_environnement_distinct.json
"""
import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "database" / "seeds" / "demo_files"
PY = sys.executable
PW = "Restau#Test2026!"


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def start(data_dir: Path, db_url: str | None):
    port = free_port()
    env = {**os.environ, "ARCHIPEL_MODE": "server", "ARCHIPEL_ENV": "test", "ARCHIPEL_DATA_DIR": str(data_dir), "ARCHIPEL_PORT": str(port),
           "ARCHIPEL_HOST": "127.0.0.1", "ARCHIPEL_SECRET_KEY": secrets.token_urlsafe(48), "PYTHONPATH": f"{ROOT}:{ROOT / 'web/backend'}"}
    env.pop("ARCHIPEL_DATABASE_URL", None)
    if db_url:
        env["ARCHIPEL_DATABASE_URL"] = db_url
    p = subprocess.Popen([PY, "-m", "app"], cwd=ROOT / "web/backend", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if httpx.get(base + "/api/health", timeout=1).status_code == 200:
                return p, httpx.Client(base_url=base, timeout=120)
        except httpx.HTTPError:
            time.sleep(0.5)
    p.kill(); raise RuntimeError("serveur non démarré")


def ok(r, code=200):
    assert r.status_code == code, (r.request.url, r.status_code, r.text[:300]); return r.json() if r.content and "json" in r.headers.get("content-type", "") else r


def reset_pg(url):
    from sqlalchemy import create_engine, text
    eng = create_engine(url)
    with eng.begin() as c:
        for t in [r[0] for r in c.execute(text("select tablename from pg_tables where schemaname='public' and tablename <> 'spatial_ref_sys'"))]:
            c.execute(text(f'DROP TABLE IF EXISTS "{t}" CASCADE'))
    eng.dispose()


def snapshot(c, h, pid):
    docs = ok(c.get("/api/documents", params={"project_id": pid}, headers=h))
    files = {}
    for d in docs:
        full = ok(c.get(f"/api/documents/{d['id']}", headers=h))
        for v in full["versions"]:
            b = c.get(f"/api/documents/{d['id']}/download", params={"version": v["number"], "inline": "true"}, headers=h).content
            files[f"{d['name']} v{v['number']}"] = hashlib.sha256(b).hexdigest()
    cmps = ok(c.get("/api/comparisons", params={"project_id": pid}, headers=h))
    cmp = ok(c.get(f"/api/comparisons/{cmps[0]['id']}", headers=h))
    ctl = ok(c.get("/api/finances/control", params={"project_id": pid}, headers=h))
    quotes = ok(c.get("/api/quotes", params={"project_id": pid}, headers=h))
    return {
        "documents": sorted((d["name"], d["current_version"], d.get("doc_kind")) for d in docs),
        "fichiers_sha256": files,
        "corbeille": sorted(d["name"] for d in ok(c.get("/api/documents/trash", params={"project_id": pid}, headers=h))),
        "devis": sorted((q["company_name"] or "", q["doc_kind"], q["status"], q["version"]) for q in quotes),
        "comparaison": {"statut": cmp["status"], "sources": [(s["company"], s["quote_version"], s["document_version"]) for s in cmp["result"]["sources"]],
                        "recommandations": len(cmp["result"]["recommendations"])},
        "marches": [(x["label"], x["initial_ht"], x["avenants_ht"], x["net_demande_ht"], x["reste_a_payer_ttc"]) for x in ctl["contracts"]],
        "alertes": sorted(a["code"] for a in ctl["alerts"]),
        # 1.4 : coordination (tâches, bordereaux et destinataires, réserves et leur historique, points de réunion)
        "taches": sorted((a["title"], a["status"], a["source_kind"] or "") for a in ok(c.get("/api/actions", params={"project_id": pid, "view": "toutes"}, headers=h))),
        "bordereaux": sorted((t["number"], t["subject"], t["status"],
                              tuple(sorted((r["name"], r["state"]) for r in ok(c.get(f"/api/transmittals/{t['id']}", headers=h))["recipients"])))
                             for t in ok(c.get("/api/transmittals", params={"project_id": pid}, headers=h))),
        "reserves": sorted((o["ref"], o["kind"], o["status"], len(ok(c.get(f"/api/observations/{o['id']}", headers=h))["events"]))
                           for o in ok(c.get("/api/observations", params={"project_id": pid}, headers=h))),
        # 1.5 : ERP (phases, intervenants, honoraires, factures, temps, commercial)
        "phases": [(x["code"], x["enabled"], x["budget_ht"], x["spent_hours"]) for x in ok(c.get(f"/api/projects/{pid}/phases", headers=h))["phases"]],
        "intervenants": sorted((x["role"], x["name"]) for x in ok(c.get(f"/api/projects/{pid}/parties", headers=h))["parties"]),
        "honoraires": {k: v for k, v in ok(c.get(f"/api/projects/{pid}/fees", headers=h))["summary"].items() if isinstance(v, (int, float))},
        "factures": sorted((i["number"], i["status"], i["amount_ttc"]) for i in ok(c.get(f"/api/projects/{pid}/fees", headers=h))["invoices"]),
        "temps": sorted((e["work_date"], e["minutes"], e["status"]) for e in ok(c.get("/api/time-entries", params={"project_id": pid}, headers=h))),
        "opportunites": sorted((o["title"], o["stage"]) for o in ok(c.get("/api/opportunities", headers=h))["rows"]),
    }


def main():
    pg = os.environ.get("ARCHIPEL_TEST_DATABASE_URL")
    if not pg:
        sys.exit("ARCHIPEL_TEST_DATABASE_URL (PostgreSQL) requis pour l'environnement B.")
    reset_pg(pg)
    da, db_ = Path(tempfile.mkdtemp(prefix="a41_envA_")), Path(tempfile.mkdtemp(prefix="a41_envB_"))
    pa, A = start(da, None)
    try:
        r = ok(A.post("/api/setup", json={"agency_name": "Agence A", "admin_email": "admin@agence-a.fr", "admin_name": "Admin A", "admin_password": PW}), 201)
        h = {"Authorization": f"Bearer {r['token']}"}
        # double authentification activée sur A (son secret est chiffré avec la clé de A)
        from importlib import import_module
        sys.path[:0] = [str(ROOT / "web/backend")]
        totp = import_module("app.services.totp")
        sec = ok(A.post("/api/auth/totp/setup", headers=h))["secret"]
        ok(A.post("/api/auth/totp/enable", json={"code": totp.now_code(sec)}, headers=h))
        p = ok(A.post("/api/projects", json={"code": "RST", "name": "Projet restauré"}, headers=h), 201)
        lot = ok(A.post("/api/lots", json={"project_id": p["id"], "code": "02", "name": "Gros oeuvre"}, headers=h), 201)
        files = [("files", (n, (DEMO / n).read_bytes())) for n in ("Devis_BatiOuest_Lot02_GrosOeuvre.pdf", "Devis_Durand_Lot02_GrosOeuvre.pdf")]
        ok(A.post("/api/quotes/import", files=files, data={"project_id": p["id"], "lot_id": lot["id"]}, headers=h), 201)
        cmp = ok(A.post("/api/comparisons", json={"project_id": p["id"], "lot_id": lot["id"]}, headers=h), 201)
        ok(A.post(f"/api/comparisons/{cmp['id']}/validate", json={"comment": "relu"}, headers=h))
        m = ok(A.post("/api/finance-entries", json={"project_id": p["id"], "lot_id": lot["id"], "kind": "marche", "label": "Marché GO", "entry_date": "2026-02-01", "amount_ht": 30000}, headers=h), 201)
        for k, lab, amt in (("avenant", "Avenant 1", 1500), ("facture", "Facture 1", 12000), ("avoir", "Avoir 1", -500)):
            ok(A.post("/api/finance-entries", json={"project_id": p["id"], "lot_id": lot["id"], "kind": k, "label": lab, "entry_date": "2026-03-01", "amount_ht": amt, "parent_id": m["id"]}, headers=h), 201)
        d = ok(A.post("/api/documents/upload", files={"files": ("CR-12.txt", b"compte rendu version 1")}, data={"project_id": p["id"]}, headers=h), 201)["documents"][0]
        ok(A.post(f"/api/documents/{d['id']}/versions", files={"file": ("CR-12.txt", b"compte rendu version 2")}, headers=h), 201)
        t = ok(A.post("/api/documents/upload", files={"files": ("brouillon.txt", b"a jeter")}, data={"project_id": p["id"]}, headers=h), 201)["documents"][0]
        ok(A.delete(f"/api/documents/{t['id']}", headers=h))
        # coordination 1.4 : tâche, bordereau (destinataire externe), réserve qualifiée
        ok(A.post("/api/actions", json={"project_id": p["id"], "title": "Relire le CR 12", "due_date": "2026-12-15"}, headers=h), 201)
        ok(A.post("/api/transmittals", json={"project_id": p["id"], "subject": "CR 12 pour information", "issue": True,
                                             "items": [{"document_id": d["id"], "purpose": "information"}], "recipients": [{"name": "BET Structure"}]}, headers=h), 201)
        o = ok(A.post("/api/observations", json={"project_id": p["id"], "title": "Fissure enduit", "observed_at": "2026-11-20"}, headers=h), 201)
        ok(A.put(f"/api/observations/{o['id']}", json={"kind": "reserve", "reason": "Défaut d'exécution", "version": o["version"]}, headers=h))
        # ERP 1.5 : contrat signé, avenant, facture émise et payée, temps saisis, opportunité
        ok(A.put("/api/agency", json={"siret": "12345678900011", "address": "1 rue de l'Exemple"}, headers=h))
        bet = ok(A.post("/api/companies", json={"name": "BET Test", "category": "bet"}, headers=h), 201)
        ok(A.post(f"/api/projects/{p['id']}/parties", json={"org_kind": "company", "org_id": bet["id"], "role": "bet_structure", "share_percent": 15}, headers=h), 201)
        k = ok(A.post("/api/fee-contracts", json={"project_id": p["id"], "title": "Contrat MOE", "lines": [{"phase_code": "ESQ", "amount_ht": 5000}, {"phase_code": "PRO", "amount_ht": 15000}]}, headers=h), 201)
        ok(A.post(f"/api/fee-contracts/{k['id']}/sign", json={}, headers=h))
        av = ok(A.post(f"/api/fee-contracts/{k['id']}/amendments", json={"title": "Avenant 1", "lines": [{"phase_code": "PRO", "amount_ht": 2000}]}, headers=h), 201)
        ok(A.post(f"/api/fee-amendments/{av['id']}/sign", json={}, headers=h))
        inv = ok(A.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": k["id"], "lines": [{"phase_code": "ESQ", "amount_ht": 5000}]}, headers=h), 201)
        inv = ok(A.post(f"/api/fee-invoices/{inv['id']}/issue", json={"force": True}, headers=h))
        # audit 1.6 : avoir partiel émis puis encaissement du net (reste dû = TTC − avoir − encaissé)
        cr = ok(A.post(f"/api/fee-invoices/{inv['id']}/credit", json={"reason": "Remise", "amount_ht": 1000}, headers=h), 201)
        ok(A.post(f"/api/fee-invoices/{cr['id']}/issue", json={"force": True}, headers=h))
        ok(A.post(f"/api/fee-invoices/{inv['id']}/payments", json={"amount_ttc": 4800}, headers=h), 201)
        me = ok(A.get("/api/auth/me", headers=h)); me = me.get("user") or me
        ok(A.post("/api/cost-rates", json={"user_id": me["id"], "hourly_cost": 48.5, "valid_from": "2026-01-01"}, headers=h), 201)
        ok(A.post("/api/time-entries", json={"project_id": p["id"], "phase_code": "PRO", "hours": "3,5"}, headers=h), 201)
        ok(A.post("/api/opportunities", json={"title": "Affaire test", "estimated_fees_ht": 10000}, headers=h), 201)
        before = snapshot(A, h, p["id"])
        hist_before = ok(A.get("/api/history/activity", params={"limit": 200}, headers=h))["total"]
        b = ok(A.post("/api/backups", headers=h))
        zipdata = A.get(f"/api/backups/{b['name']}", headers=h).content
    finally:
        pa.terminate()
    pb, B = start(db_, pg)
    try:
        r = ok(B.post("/api/setup", json={"agency_name": "Agence B", "admin_email": "admin@agence-b.fr", "admin_name": "Admin B", "admin_password": PW}), 201)
        hb = {"Authorization": f"Bearer {r['token']}"}
        res = ok(B.post("/api/restore", params={"confirm": "RESTAURER"}, files={"file": ("sauvegarde.zip", zipdata)}, headers=hb))
        r = B.post("/api/auth/login", json={"email": "admin@agence-a.fr", "password": PW})
        h2 = {"Authorization": f"Bearer {ok(r)['token']}"}
        pid = next(x["id"] for x in ok(B.get("/api/projects", headers=h2)) if x["code"] == "RST")
        after = snapshot(B, h2, pid)
        hist_after = ok(B.get("/api/history/activity", params={"limit": 200}, headers=h2))["total"]
        integ = ok(B.get("/api/history/integrity", headers=h2))
    finally:
        pb.terminate()
    diffs = {k: (before[k], after[k]) for k in before if before[k] != after[k]}
    report = {"environnement_A": "SQLite, dossier et clé secrète propres", "environnement_B": "PostgreSQL, autre dossier, autre clé secrète",
              "restauration": res, "identique": not diffs, "ecarts": diffs, "elements_compares": {k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in before.items()},
              "historique": {"avant": hist_before, "apres_restauration": hist_after}, "integrite_journal": integ}
    out = ROOT / "tests" / "reports" / "restauration_environnement_distinct.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("identique", "ecarts", "elements_compares", "historique")}, ensure_ascii=False, indent=1, default=str))
    print("notice:", res.get("notice")); print("intégrité:", integ)
    sys.exit(0 if not diffs else 1)


if __name__ == "__main__":
    main()
