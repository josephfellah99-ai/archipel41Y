#!/usr/bin/env python3
"""Banc d'essai « agence réelle » (audit 1.8) : rejoue la vie d'une agence sur l'environnement de DÉMONSTRATION.

    python tests/scenarios/agence_scenarios.py [--dossier DIR] [--volume 300] [--garder]

1. construit une démonstration NEUVE (scripts/demo/demo_agence.py creer) dans un dossier temporaire : 20 opérations,
   20 comptes, plusieurs centaines de pièces — jamais dans une base de développement ou de production ;
2. rejoue des scénarios : classement, versions, déplacement, corbeille, recherche, droits par profil, invités,
   connexions, modifications simultanées, fichiers anormaux, volume ; chaque scénario compare l'attendu à l'obtenu ;
3. mesure les temps de réponse (médiane de 5 appels) ;
4. écrit tests/reports/scenarios_agence.json ; code de sortie 1 si un scénario échoue.
Aucun résultat n'est inventé : chaque ligne du rapport provient d'un appel réellement exécuté.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOMAIN = "agence-demo.archipel41.demo"
RESULTS: list[dict] = []


def check(domaine: str, scenario: str, attendu: str, obtenu, ok: bool) -> bool:
    RESULTS.append({"domaine": domaine, "scenario": scenario, "attendu": attendu, "obtenu": str(obtenu)[:300], "ok": bool(ok)})
    print(f"  {'✔' if ok else '✘'} [{domaine}] {scenario} — {str(obtenu)[:120]}")
    return ok


def pdf(text: str) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(40, 800, "DOCUMENT FICTIF – DÉMONSTRATION ARCHIPEL41")
    c.drawString(40, 780, text)
    c.showPage()
    c.save()
    return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dossier")
    ap.add_argument("--volume", type=int, default=300)
    ap.add_argument("--garder", action="store_true", help="conserver la démonstration construite")
    a = ap.parse_args()
    target = Path(a.dossier) if a.dossier else Path(tempfile.mkdtemp(prefix="a41-scenarios-")) / "demo"
    t0 = time.perf_counter()
    r = subprocess.run([sys.executable, str(ROOT / "scripts/demo/demo_agence.py"), "creer", "--dossier", str(target),
                        "--volume", str(a.volume)], capture_output=True, text=True)
    build_s = time.perf_counter() - t0
    if r.returncode:
        print(r.stdout[-2000:], r.stderr[-4000:])
        return 2
    summary = json.loads((target / "resume-demo.json").read_text(encoding="utf-8"))
    print(f"Démonstration construite en {build_s:.0f} s : {summary['stats']}")

    os.environ.update(ARCHIPEL_DATA_DIR=str(target.resolve()), ARCHIPEL_DATABASE_URL=f"sqlite:///{(target / 'archipel41.db').resolve()}",
                      ARCHIPEL_ENV="development", ARCHIPEL_MAX_UPLOAD_MB="5")
    sys.path[:0] = [str(ROOT), str(ROOT / "web" / "backend")]
    import logging

    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app()
    for n in ("httpx", "httpx2", "archipel41"):
        logging.getLogger(n).setLevel(logging.WARNING)
    c = TestClient(app, base_url="http://demo.local")
    c.__enter__()
    pw = [ln for ln in (target / "IDENTIFIANTS-DEMO.txt").read_text(encoding="utf-8").splitlines() if ln.startswith("Mot de passe")][0].split(": ", 1)[1]
    codes = [ln.split()[0] for ln in (target / "IDENTIFIANTS-DEMO.txt").read_text(encoding="utf-8").splitlines() if ln.startswith("  ") and "—" in ln]
    ops = summary["operations"]

    def login(key):
        r = c.post("/api/auth/login", json={"email": f"{key}@{DOMAIN}", "password": pw, "mode": "admin" if key == "direction" else "collaborateur"})
        assert r.status_code == 200, (key, r.status_code, r.text)
        return {"Authorization": f"Bearer {r.json()['token']}"}

    H = {k: login(k) for k in ("direction", "resp1", "resp2", "cp1", "cp3", "arch1", "arch3", "arch5", "tech1", "ext1")}

    def visible(key):
        return {p["code"] for p in c.get("/api/projects", headers=H[key]).json()}

    def docs(pid, key="direction", **params):
        return c.get("/api/documents", params={"project_id": pid, "limit": 2000, **params}, headers=H[key]).json()

    def up(key, pid, name, data):
        return c.post("/api/documents/upload", data={"project_id": pid}, files=[("files", (name, data))], headers=H[key])

    # ------------------------------------------------------------------ 1. simulation : état des 20 opérations
    print("1. Simulation des 20 opérations")
    st = summary["stats"]
    check("simulation", "20 opérations, 20 comptes", "20 / 20", f"{st['operations']} / {st['utilisateurs']}", st["operations"] == 20 and st["utilisateurs"] == 20)
    check("simulation", "aucune erreur de construction", "0", len(st["erreurs"]), not st["erreurs"])
    plist = c.get("/api/projects", headers=H["direction"]).json()
    statuses = {p["code"]: p["status"] for p in plist}
    expected = {"suspendu", "abandonne", "archive", "chantier", "reception", "consultation", "etude"}
    check("simulation", "statuts variés enregistrés", ", ".join(sorted(expected)), sorted(set(statuses.values())), set(statuses.values()) == expected)
    k = c.get("/api/dashboard", headers=H["direction"]).json()["kpis"]
    exp_active = sum(1 for s in statuses.values() if s not in ("archive", "abandonne"))
    exp_works = sum(1 for s in statuses.values() if s == "chantier")
    check("simulation", "KPI « projets actifs » = ni livrés ni abandonnés", exp_active, k["projets_actifs"], k["projets_actifs"] == exp_active)
    check("simulation", "KPI « chantiers »", exp_works, k["chantiers"], k["chantiers"] == exp_works)
    check("simulation", "KPI « suspendus »", 1, k.get("suspendus"), k.get("suspendus") == 1)
    ph = c.get(f"/api/projects/{ops['DEMO-11']}/phases", headers=H["direction"]).json()["phases"]
    running = sorted(x["code"] for x in ph if x["status"] == "en_cours")
    check("simulation", "phases simultanées (DEMO-11 : VISA + DET)", "['DET', 'VISA']", running, running == ["DET", "VISA"])
    ph6 = {x["code"]: x for x in c.get(f"/api/projects/{ops['DEMO-06']}/phases", headers=H["direction"]).json()["phases"]}
    check("simulation", "APD remis en attente de validation (DEMO-06)", "terminee, non validée",
          f"{ph6['APD']['status']}, validée={bool(ph6['APD'].get('validated_at'))}", ph6["APD"]["status"] == "terminee" and not ph6["APD"].get("validated_at"))
    ch = c.get("/api/chantiers", headers=H["direction"]).json()
    chs = {x.get("code") or x.get("project", {}).get("code") for x in (ch if isinstance(ch, list) else ch.get("projects", []))}
    check("simulation", "suivi de chantier : chantiers + réception + chantier suspendu", "DEMO-08 inclus, DEMO-15 exclu",
          sorted(x for x in chs if x), "DEMO-08" in chs and "DEMO-15" not in chs)

    # ------------------------------------------------------------------ 2. classement documentaire
    print("2. Classement documentaire")
    pid = ops["DEMO-02"]  # opération en chantier
    cases = [("Compte rendu de chantier n12 DEMO-02.pdf", "Compte rendu de réunion de chantier n°12.", "5-Réalisation/09_CR"),
             ("DEMO-02 plan RDC PRO indice C.pdf", "Plan RDC", "2-Conception/03_Livrables/05_PCG"),
             ("OS n7 travaux supplementaires DEMO-02 signe.pdf", "Ordre de service n°7", "5-Réalisation/05_Organisation chantier/64_OS"),
             ("Avenant n2 lot 05 DEMO-02 signe.pdf", "Avenant n°2", "5-Réalisation/01_Marchés - OS/23_Avenants Marchés"),
             ("Facture honoraires DEMO-02 n9.pdf", "Facture d'honoraires n°9", "1-Administration/10_General/1_Contrat - Factures/Factures"),
             ("Etiquettes classeurs DEMO-02.pdf", "Étiquettes", "1-Administration/13_Classement"),
             ("Rapport de visite existant DEMO-02.pdf", "Rapport de visite du bâtiment existant.", "2-Conception/01_Données d'entrée/Existant-Relevé"),
             ("Notice descriptive DEMO-02.pdf", "Notice descriptive.", "2-Conception/02_Etudes/01_Pièces écrites")]
    for name, text, folder in cases:
        r = up("resp2", pid, name, pdf(text))
        j = r.json()
        sug = (j["extraction"][0].get("suggestion") or {})
        auto = j["documents"][0].get("folder")
        check("classement", f"import « {name} »", f"{folder} proposé, non déplacé d'office",
              f"{sug.get('folder')} ({sug.get('certitude')}), dossier={auto}", r.status_code == 201 and sug.get("folder") == folder and not auto)
    r = up("resp2", pid, "CR chantier et facture situation n4 DEMO-02.pdf", pdf("Compte rendu de chantier et situation de travaux n°4"))
    sug = r.json()["extraction"][0].get("suggestion") or {}
    check("classement", "pièce à deux classements possibles signalée", "certitude ≠ Probable ou alternatives",
          f"{sug.get('folder')} ({sug.get('certitude')})", sug.get("certitude") != "Probable" or bool(sug.get("alternatives")))
    r = up("resp2", pid, "Scan sans titre 0042.pdf", pdf(""))
    j = r.json()
    check("classement", "pièce incomplète (aucun indice) : rien n'est inventé", "aucune suggestion",
          j["extraction"][0].get("suggestion"), not j["extraction"][0].get("suggestion"))

    # ------------------------------------------------------------------ 3. versions, déplacement, renommage, corbeille
    print("3. Versions, déplacement, renommage, corbeille, recherche")
    d = up("resp2", pid, "DEMO-02 plan masse EXE indice A.pdf", pdf("Plan masse EXE indice A")).json()["documents"][0]
    r = c.put(f"/api/documents/{d['id']}", json={"status": "valide", "version": d["version"]}, headers=H["resp2"])
    check("versions", "validation par un responsable", "200", r.status_code, r.status_code == 200)
    r = c.post(f"/api/documents/{d['id']}/versions", files={"file": ("DEMO-02 plan masse EXE indice B.pdf", pdf("indice B"))},
               data={"comment": "indice B"}, headers=H["arch1"] if "DEMO-02" in visible("arch1") else H["resp2"])
    full = c.get(f"/api/documents/{d['id']}", headers=H["direction"]).json()
    check("versions", "nouvelle version : l'ancienne reste consultable", "v2 + v1 conservées",
          [v["number"] for v in full["versions"]], [v["number"] for v in full["versions"]] == [2, 1])
    lv = full.get("last_validated") or {}
    check("versions", "dernière version validée identifiable", "v1 validée, v2 à vérifier", f"v{lv.get('number')} / statut {full['status']}",
          lv.get("number") == 1 and full["status"] == "a_verifier")
    r = c.post(f"/api/documents/{d['id']}/versions", files={"file": ("plan.dwg", b"AC1032" + b"\0" * 64)}, headers=H["resp2"])
    check("versions", "nouvelle version d'un autre format refusée", "422", r.status_code, r.status_code == 422)
    cur = c.get(f"/api/documents/{d['id']}", headers=H["direction"]).json()
    r1 = c.put(f"/api/documents/{d['id']}", json={"folder": "5-Réalisation/04_Plans EXE", "version": cur["version"]}, headers=H["resp2"])
    r2 = c.put(f"/api/documents/{d['id']}", json={"name": "DEMO-02 plan masse (renommé).pdf", "version": cur["version"]}, headers=H["resp1"])
    check("concurrence", "deux modifications du même document sur la même version", "1re 200, 2e 409",
          f"{r1.status_code} / {r2.status_code}", r1.status_code == 200 and r2.status_code == 409)
    cur = c.get(f"/api/documents/{d['id']}", headers=H["direction"]).json()
    r = c.put(f"/api/documents/{d['id']}", json={"name": "DEMO-02 plan masse (renommé).pdf", "version": cur["version"]}, headers=H["resp1"])
    hist = c.get(f"/api/documents/{d['id']}/history", headers=H["direction"]).json()
    check("traçabilité", "déplacement et renommage tracés avec leur auteur", "≥ 2 entrées « update » nominatives",
          [(h["user"], list((h.get("changes") or {}).keys())) for h in hist[:3]], r.status_code == 200 and sum(1 for h in hist if h["op"] == "update") >= 2)
    n_before = len(docs(pid))
    r = c.delete(f"/api/documents/{d['id']}", headers=H["resp2"])
    trash = [x["id"] for x in c.get("/api/documents/trash", params={"project_id": pid}, headers=H["direction"]).json()]
    check("corbeille", "suppression = corbeille, rien n'est effacé", "dans la corbeille", r.status_code, r.status_code == 200 and d["id"] in trash)
    r = c.post(f"/api/documents/{d['id']}/restore", headers=H["resp2"])
    restored = c.get(f"/api/documents/{d['id']}", headers=H["direction"]).json()
    check("corbeille", "restauration avec toutes les versions", "2 versions, même nombre de pièces",
          f"{len(restored['versions'])} versions, {len(docs(pid))}/{n_before}", r.status_code == 200 and len(restored["versions"]) == 2 and len(docs(pid)) == n_before)
    r = c.post(f"/api/documents/{d['id']}/purge", json={"confirm": "SUPPRIMER DÉFINITIVEMENT", "reason": "essai"}, headers=H["resp1"])
    check("droits", "suppression définitive réservée à l'administrateur", "403", r.status_code, r.status_code == 403)
    hits = c.get("/api/documents", params={"q": "plan masse", "project_id": pid}, headers=H["direction"]).json()
    check("recherche", "par nom dans une opération", "≥ 1", len(hits), len(hits) >= 1)
    allp = c.get("/api/documents", params={"q": "Compte rendu de chantier", "limit": 2000}, headers=H["direction"]).json()
    check("recherche", "par nom dans toute l'agence (plusieurs opérations)", "≥ 3 opérations", len({x["project_id"] for x in allp}),
          len({x["project_id"] for x in allp}) >= 3)
    today = time.strftime("%Y-%m-%d")
    byd = c.get("/api/documents", params={"date_from": today, "date_to": today, "project_id": pid}, headers=H["direction"]).json()
    check("recherche", "par date de dépôt", "pièces du jour", len(byd), len(byd) >= 8)

    # ------------------------------------------------------------------ 4. droits par profil, confidentialité, invités
    print("4. Droits par profil")
    v = {k: visible(k) for k in ("direction", "resp1", "cp1", "cp3", "arch1", "arch5", "ext1")}
    check("droits", "administrateur : 20 opérations", 20, len(v["direction"]), len(v["direction"]) == 20)
    check("droits", "responsable d'agence : toutes, y compris la confidentielle", "20 dont DEMO-19", len(v["resp1"]), len(v["resp1"]) == 20)
    check("droits", "chef de projet limité à ses opérations", "DEMO-01,05,09,13,17", sorted(v["cp1"]),
          v["cp1"] == {"DEMO-01", "DEMO-05", "DEMO-09", "DEMO-13", "DEMO-17"})
    check("droits", "architecte hors équipe : pas l'opération confidentielle", "19, sans DEMO-19", len(v["arch1"]),
          "DEMO-19" not in v["arch1"] and len(v["arch1"]) == 19)
    check("droits", "architecte de l'équipe confidentielle : la voit", "DEMO-19 visible", "DEMO-19" in visible("arch3"), "DEMO-19" in visible("arch3"))
    check("droits", "architecte « mes opérations seulement »", "DEMO-01,08,13,20", sorted(v["arch5"]), v["arch5"] == {"DEMO-01", "DEMO-08", "DEMO-13", "DEMO-20"})
    check("droits", "intervenant externe : ses opérations", "DEMO-01,10,20", sorted(v["ext1"]), v["ext1"] == {"DEMO-01", "DEMO-10", "DEMO-20"})
    conf_doc = docs(ops["DEMO-19"])[0]["id"]
    r = c.get(f"/api/documents/{conf_doc}", headers=H["arch1"])
    check("droits", "accès direct (par identifiant) à une pièce confidentielle", "403/404", r.status_code, r.status_code in (403, 404))
    r = c.get(f"/api/documents/{conf_doc}/download", headers=H["arch1"])
    check("droits", "téléchargement direct d'une pièce confidentielle", "403/404", r.status_code, r.status_code in (403, 404))
    found = c.get("/api/documents", params={"q": "Laboratoire", "limit": 2000}, headers=H["arch1"]).json()
    check("droits", "recherche : rien de l'opération confidentielle", "0", sum(1 for x in found if x["project_id"] == ops["DEMO-19"]),
          not any(x["project_id"] == ops["DEMO-19"] for x in found))
    r = up("ext1", ops["DEMO-01"], "note externe.pdf", pdf("note"))
    check("droits", "externe (lecteur) : dépôt refusé", "403", r.status_code, r.status_code == 403)
    any01 = docs(ops["DEMO-01"])[0]
    r = c.delete(f"/api/documents/{any01['id']}", headers=H["ext1"])
    check("droits", "externe : suppression refusée", "403", r.status_code, r.status_code == 403)
    r = c.get("/api/finance-entries", headers=H["tech1"])
    check("droits", "dessinateur sans accès finances", "403", r.status_code, r.status_code == 403)
    r = c.post("/api/users", json={"email": f"x@{DOMAIN}", "full_name": "X", "role": "admin", "password": "Abcdef#12345"}, headers=H["cp1"])
    check("droits", "chef de projet : création d'un administrateur refusée", "403", r.status_code, r.status_code == 403)
    r = c.put(f"/api/projects/{ops['DEMO-02']}", json={"code": "DEMO-02", "name": "x", "version": 1}, headers=H["arch5"])
    check("droits", "modification d'une opération hors périmètre", "403/404", r.status_code, r.status_code in (403, 404))
    # invités
    g = c.post("/api/guest/redeem", json={"code": codes[0]})
    check("invités", "code temporaire valide", "200", g.status_code, g.status_code == 200)
    if g.status_code == 200:
        gh = {"Authorization": f"Bearer {g.json()['token']}"}
        me = c.get("/api/guest/me", headers=gh).json()
        ids = [p.get("id") for p in me.get("projects", [])]
        check("invités", "invité limité à son opération", "DEMO-02 seule", len(ids), ids == [ops["DEMO-02"]])
        for path, meth in (("/api/users", "get"), ("/api/projects", "get"), ("/api/agency", "put"), ("/api/history/connections", "get"),
                           ("/api/finance-entries", "get"), (f"/api/guest/projects/{ops['DEMO-03']}", "get")):
            r = getattr(c, meth)(path, headers=gh, **({"json": {"name": "pirate"}} if meth == "put" else {}))
            check("invités", f"invité : {meth.upper()} {path.replace(ops['DEMO-03'], 'DEMO-03')}", "401/403/404", r.status_code, r.status_code in (401, 403, 404))
    r = c.post("/api/guest/redeem", json={"code": "ABCD-EFGH-JKLM"})
    check("invités", "code inconnu refusé", "401", r.status_code, r.status_code == 401)
    # connexions et sessions
    con = c.get("/api/history/connections", params={"limit": 200}, headers=H["direction"]).json()
    rows = con.get("items", con) if isinstance(con, dict) else con
    check("connexions", "historique des connexions (comptes + invité)", "≥ 10 lignes, dont invité", len(rows),
          len(rows) >= 10 and any((x.get("kind") == "invite") for x in rows))
    leak = json.dumps(con, ensure_ascii=False)
    check("sécurité", "aucun mot de passe ni code complet dans l'historique", "absent", pw in leak or any(cd in leak for cd in codes),
          pw not in leak and not any(cd in leak for cd in codes))
    tok = login("arch3")
    c.post("/api/auth/logout", headers=tok)
    r = c.get("/api/projects", headers=tok)
    check("sessions", "session fermée : jeton refusé", "401", r.status_code, r.status_code == 401)
    r = c.get("/api/projects", headers={"Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.e30.invalide"})
    check("sessions", "jeton falsifié refusé", "401", r.status_code, r.status_code == 401)
    me = c.get("/api/auth/me", headers=H["resp2"]).json()
    act = c.get("/api/history/activity", params={"user_id": me.get("user", me)["id"], "limit": 100}, headers=H["direction"]).json()
    items = act.get("items", act) if isinstance(act, dict) else act
    check("traçabilité", "modifications d'un utilisateur retrouvées dans l'historique", "≥ 5", len(items), len(items) >= 5)

    # ------------------------------------------------------------------ 5. modifications simultanées
    print("5. Modifications simultanées")
    p = c.get(f"/api/projects/{ops['DEMO-12']}", headers=H["direction"]).json()
    base = {k: p[k] for k in ("code", "name", "status")} | {"version": p["version"]}
    r1 = c.put(f"/api/projects/{p['id']}", json=base | {"name": p["name"] + " (A)"}, headers=H["resp1"])
    r2 = c.put(f"/api/projects/{p['id']}", json=base | {"name": p["name"] + " (B)"}, headers=H["resp2"])
    now = c.get(f"/api/projects/{p['id']}", headers=H["direction"]).json()["name"]
    check("concurrence", "même fiche d'opération modifiée par deux personnes", "1re 200, 2e 409, rien d'écrasé",
          f"{r1.status_code}/{r2.status_code} → {now[-4:]}", r1.status_code == 200 and r2.status_code == 409 and now.endswith("(A)"))
    target_doc = up("resp2", ops["DEMO-12"], "DEMO-12 facade nord EXE.pdf", pdf("facade nord v1")).json()["documents"][0]
    out: list[int] = []

    def push(i, key):
        rr = c.post(f"/api/documents/{target_doc['id']}/versions", files={"file": (f"DEMO-12 facade nord EXE v{i}.pdf", pdf(f"facade nord v{i}"))},
                    headers=H[key])
        out.append(rr.status_code)

    th = [threading.Thread(target=push, args=(i, k)) for i, k in ((2, "resp1"), (3, "resp2"), (4, "direction"))]
    [t.start() for t in th]
    [t.join() for t in th]
    vers = c.get(f"/api/documents/{target_doc['id']}", headers=H["direction"]).json()["versions"]
    ok_n = sum(1 for s in out if s == 201)
    check("concurrence", "3 nouvelles versions déposées en même temps", "aucune perte : versions = 1 + réussites, numéros distincts",
          f"codes {sorted(out)}, versions {sorted(v['number'] for v in vers)}",
          len(vers) == 1 + ok_n and len({v["number"] for v in vers}) == len(vers) and all(s in (201, 409, 503) for s in out))
    uploads: list[int] = []

    def drop(i):
        uploads.append(up("resp1", ops["DEMO-12"], f"Photo simultanee {i}.jpg", bytes([0xFF, 0xD8, 0xFF, 0xE0]) + os.urandom(2000)).status_code)

    n0 = len(docs(ops["DEMO-12"]))
    th = [threading.Thread(target=drop, args=(i,)) for i in range(6)]
    [t.start() for t in th]
    [t.join() for t in th]
    n1 = len(docs(ops["DEMO-12"]))
    check("concurrence", "6 dépôts simultanés", "toutes les pièces acceptées présentes",
          f"codes {sorted(uploads)}, +{n1 - n0}", n1 - n0 == sum(1 for s in uploads if s == 201) and all(s in (201, 409, 503) for s in uploads))

    # ------------------------------------------------------------------ 6. fichiers anormaux, données manquantes
    print("6. Robustesse")
    pid = ops["DEMO-09"]
    n0 = len(docs(pid))
    for name, data, codes_ok, label in (("vide.pdf", b"", (422,), "fichier vide"), ("gros.pdf", b"%PDF-1.4\n" + b"0" * (6 * 1024 * 1024), (413,), "trop volumineux (> 5 Mo)"),
                                        ("setup.exe", b"MZ\x90", (415,), "exécutable"), ("rapport.pdf", b"PK\x03\x04 pas un pdf", (422,), "extension incorrecte"),
                                        ("image.png.exe", b"MZ", (415,), "double extension"), ("plan.xyz", b"data", (415,), "extension inconnue")):
        r = up("resp1", pid, name, data)
        check("robustesse", label, "/".join(map(str, codes_ok)), f"{r.status_code} {r.json().get('detail', '')[:80]}", r.status_code in codes_ok)
    r = up("resp1", pid, "notice endommagée.docx", b"PK\x03\x04" + os.urandom(3000))
    j = r.json() if r.status_code < 500 else {}
    check("robustesse", "DOCX endommagé : accepté sans plantage, signalé", "201 + texte non lu",
          f"{r.status_code} {(j.get('documents') or [{}])[0].get('text_status')}", r.status_code == 201 and (j["documents"][0].get("text_status") in ("erreur", "vide", "non_supporte")))
    r = up("resp1", pid, "../../../etc/passwd.pdf", pdf("chemin"))
    check("robustesse", "nom avec chemin (traversée) neutralisé", "nom sans répertoire", r.json()["documents"][0]["name"], "/" not in r.json()["documents"][0]["name"])
    r = up("resp1", pid, "Plan R+1 – façade « sud » #2 (été) n°3.pdf", pdf("spéciaux"))
    check("robustesse", "caractères spéciaux conservés", "nom identique", r.json()["documents"][0]["name"], r.json()["documents"][0]["name"] == "Plan R+1 – façade « sud » #2 (été) n°3.pdf")
    same = pdf("doublon exact")
    up("resp1", pid, "original.pdf", same)
    r = up("resp1", pid, "copie.pdf", same)
    check("robustesse", "doublon signalé, jamais fusionné", "doublon_de renseigné", bool(r.json()["extraction"][0].get("doublon_de")), bool(r.json()["extraction"][0].get("doublon_de")))
    raw = (b"--XX\r\nContent-Disposition: form-data; name=\"project_id\"\r\n\r\n" + pid.encode() +
           b"\r\n--XX\r\nContent-Disposition: form-data; name=\"files\"; filename=\"coupe.pdf\"\r\nContent-Type: application/pdf\r\n\r\n%PDF-1.4 tronqu")
    r = c.post("/api/documents/upload", content=raw, headers={**H["resp1"], "Content-Type": "multipart/form-data; boundary=XX"})
    check("robustesse", "envoi interrompu (multipart tronqué)", "4xx, rien d'enregistré", r.status_code, 400 <= r.status_code < 500)
    n_after = len(docs(pid))
    check("robustesse", "aucune pièce fantôme après les refus", "+5 pièces acceptées seulement", n_after - n0, n_after - n0 == 5)
    r = c.post("/api/projects", json={"code": "", "name": ""}, headers=H["direction"])
    check("robustesse", "opération sans nom ni code", "422", r.status_code, r.status_code == 422)
    d0 = docs(pid)[0]
    r = c.put(f"/api/documents/{d0['id']}", json={"folder": "Dossier propre/Essais", "version": d0["version"]}, headers=H["resp1"])
    tr = c.get("/api/documents/tree", params={"project_id": pid}, headers=H["direction"]).json()
    shown = [f for f in tr["folders"] if f["path"] == "Dossier propre/Essais"]
    check("robustesse", "pièce rangée dans un dossier propre au projet : jamais perdue de vue", "visible dans l'arborescence (dossier propre)",
          f"{r.status_code}, {shown[0]['count'] if shown else 0} pièce, custom={shown[0].get('custom') if shown else None}",
          r.status_code == 200 and shown and shown[0]["count"] == 1 and shown[0].get("custom"))
    total = tr["total"]
    check("robustesse", "arborescence : total = classées + non classées", "égalité", f"{total} = {sum(f['count'] for f in tr['folders'])} + {tr['unfiled']}",
          total == sum(f["count"] for f in tr["folders"]) + tr["unfiled"])

    # ------------------------------------------------------------------ 6 bis. 1.10 lot 1 : classement en lot
    print("6 bis. Classement en lot (1.10)")
    pid10 = ops["DEMO-02"]
    lot = [(f"Avenant n{i} lot 0{i} DEMO-02 signe.pdf", f"Avenant n°{i}") for i in range(3, 8)] + \
          [(f"OS n{i} DEMO-02 signe.pdf", f"Ordre de service n°{i}") for i in range(8, 13)]
    r = c.post("/api/documents/upload", data={"project_id": pid10}, files=[("files", (n, pdf(t))) for n, t in lot], headers=H["resp2"])
    ids = {d["name"]: d["id"] for d in r.json()["documents"]}
    t = time.perf_counter()
    ac = c.get("/api/documents/a-classer", params={"project_id": pid10}, headers=H["resp2"]).json()
    ms = round((time.perf_counter() - t) * 1000)
    mine = [x for x in ac["items"] if x["id"] in ids.values()]
    check("classement en lot", "vue « À classer » : les 10 pièces déposées, cochées d'office (Probable)", "10 / 10",
          f"{len(mine)} / {sum(x['preselection'] for x in mine)} · {ms} ms", len(mine) == 10 and all(x["preselection"] for x in mine))
    sel = [{"id": x["id"], "folder": x["suggestion"]["folder"], "version": x["version"]} for x in mine]
    out = c.post("/api/documents/classer", json={"items": sel}, headers=H["resp2"]).json()
    after = {d["id"]: d.get("folder") for d in docs(pid10)}
    check("classement en lot", "10 pièces classées en un envoi, chacune dans son dossier", "10 classées, 0 échec",
          f"{out['classes']} classées, {out['echecs']} échec(s)", out["classes"] == 10 and all(after[i] for i in ids.values()))
    out = c.post("/api/documents/classer", json={"items": sel[:2]}, headers=H["resp1"]).json()
    check("classement en lot", "rejouer le même classement (versions périmées)", "2 conflits, rien d'écrasé",
          [x["statut"] for x in out["resultats"]], [x["statut"] for x in out["resultats"]] == ["conflit", "conflit"])
    one = [x for x in docs(ops["DEMO-01"]) if not x.get("folder")][:1] or docs(ops["DEMO-01"])[:1]
    r = c.post("/api/documents/classer", json={"items": [{"id": one[0]["id"], "folder": "1-Administration/13_Classement", "version": one[0]["version"]}]},
               headers=H["ext1"])
    check("droits", "externe (lecteur) : classement en lot refusé par le serveur", "403", r.status_code, r.status_code == 403)
    t = time.perf_counter()
    r = c.get("/api/documents/a-classer", params={"project_id": ops["DEMO-20"]}, headers=H["direction"])
    ms = round((time.perf_counter() - t) * 1000)
    check("performance", f"vue « À classer » de DEMO-20 ({r.json().get('total')} pièces sans dossier)", "200 et < 1 500 ms",
          f"{r.status_code} · {ms} ms", r.status_code == 200 and ms < 1500)

    # ------------------------------------------------------------------ 6 ter. 1.10 lot 2 : courriels et pièces jointes
    print("6 ter. Courriels et pièces jointes (1.10)")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import courriels_fictifs  # courriels FICTIFS générés à la volée (exemple.test), jamais de courriel réel

    mails = courriels_fictifs.courriels()
    pid11 = ops["DEMO-02"]
    r = c.post("/api/documents/upload", data={"project_id": pid11},
               files=[("files", ("Pieces marche lot 02.eml", mails["Pieces marche lot 02.eml"]))], headers=H["resp2"])
    got = r.json().get("documents", []) if r.status_code == 201 else []
    mail = next((d for d in got if d["extension"] == "eml"), None)
    info = c.get(f"/api/documents/{mail['id']}", headers=H["resp2"]).json()["linked"]["courriel"] if mail else {}
    check("courriels", "courriel à 3 pièces jointes (PDF, DOCX, JPG) déposé", "4 documents liés, signature non importée",
          f"{len(got)} documents, {len(info.get('pieces_jointes', []))} pièces liées, {len(info.get('images_signature', []))} signature(s) en attente",
          len(got) == 4 and len(info.get("pieces_jointes", [])) == 3 and len(info.get("images_signature", [])) == 1)
    ac = {x["id"]: x for x in c.get("/api/documents/a-classer", params={"project_id": pid11}, headers=H["resp2"]).json()["items"]}
    check("courriels", "chaque pièce jointe proposée dans « À classer »", "3 / 3 avec proposition",
          f"{sum(1 for i in info.get('pieces_jointes', []) if ac.get(i, {}).get('suggestion'))} / 3",
          all(ac.get(i, {}).get("suggestion") for i in info.get("pieces_jointes", [])))
    r = c.post("/api/documents/upload", data={"project_id": pid11},
               files=[("files", ("Pieces marche lot 02 (renvoi).eml", mails["Pieces marche lot 02.eml"].replace(b"Pieces marche lot 02", b"Renvoi pieces lot 02")))],
               headers=H["resp2"])
    again = r.json().get("documents", [])
    dup_info = c.get(f"/api/documents/{again[0]['id']}", headers=H["resp2"]).json()["linked"]["courriel"] if again else {}
    check("courriels", "même courriel renvoyé : pièces déjà présentes", "aucune copie, 3 doublons signalés",
          f"{len(again) - 1} copie(s), {len(dup_info.get('doublons', []))} doublon(s)", len(again) == 1 and len(dup_info.get("doublons", [])) == 3)
    r = c.post("/api/documents/upload", data={"project_id": pid11},
               files=[("files", (n, mails[n])) for n in ("Envoi avec outil.eml", "Message abime.eml")], headers=H["resp2"])
    rep = {x["name"]: x for x in r.json().get("extraction", [])}
    check("courriels", "pièce interdite (.exe) et courriel endommagé", "refus nommé, courriel endommagé conservé avec sa cause",
          f"{r.status_code} · {len(r.json().get('documents', []))} documents",
          r.status_code == 201 and any("installeur.exe" in w for w in rep["Envoi avec outil.eml"]["warnings"])
          and any("structure d'un courriel" in w for w in rep["Message abime.eml"]["warnings"]))
    if mail:
        r = c.post(f"/api/documents/{mail['id']}/courriel/signatures", json={"indices": [0]}, headers=H["ext1"])
        check("droits", "externe (lecteur) : import d'une image de signature refusé par le serveur", "403", r.status_code, r.status_code == 403)

    # ------------------------------------------------------------------ 7. performances (médiane de 5 appels)
    print("7. Performances")
    big = ops["DEMO-20"]
    nbig = len(docs(big))
    perf = {}
    for label, method, url, params, who in (
            ("Tableau de bord", "get", "/api/dashboard", None, "direction"),
            ("Liste des opérations", "get", "/api/projects", None, "direction"),
            (f"Pièces de DEMO-20 ({nbig})", "get", "/api/documents", {"project_id": big, "limit": 2000}, "direction"),
            ("Arborescence DEMO-20", "get", "/api/documents/tree", {"project_id": big}, "direction"),
            ("Recherche plein texte « chantier »", "get", "/api/documents", {"q": "chantier", "limit": 500}, "direction"),
            ("Recherche documentaire (index)", "get", "/api/documents/search", {"q": "compte rendu de chantier avancement"}, "direction"),
            ("Recherche globale", "get", "/api/search", {"q": "DEMO-20"}, "direction"),
            ("Bibliothèque (toutes pièces)", "get", "/api/documents", {"limit": 2000}, "direction"),
            ("Liste (externe restreint)", "get", "/api/documents", {"limit": 2000}, "ext1"),
            ("Historique d'activité", "get", "/api/history/activity", {"limit": 50}, "direction"),
            ("Suivi de chantier", "get", "/api/chantiers", None, "direction")):
        times, code = [], None
        for _ in range(5):
            t = time.perf_counter()
            r = getattr(c, method)(url, params=params, headers=H[who])
            times.append((time.perf_counter() - t) * 1000)
            code = r.status_code
        perf[label] = {"mediane_ms": round(statistics.median(times)), "max_ms": round(max(times)), "http": code}
        check("performance", label, "200 et médiane < 1 500 ms", f"{code} · {perf[label]['mediane_ms']} ms", code == 200 and perf[label]["mediane_ms"] < 1500)
    t = time.perf_counter()
    r = c.post("/api/documents/upload", data={"project_id": big}, files=[("files", (f"Lot perf {i}.pdf", pdf(f"perf {i}"))) for i in range(20)], headers=H["resp1"])
    perf["Dépôt de 20 PDF en un lot"] = {"total_ms": round((time.perf_counter() - t) * 1000), "http": r.status_code}
    check("performance", "dépôt de 20 PDF en un lot", "201", f"{r.status_code} · {perf['Dépôt de 20 PDF en un lot']['total_ms']} ms", r.status_code == 201)

    c.__exit__(None, None, None)
    ok = sum(1 for x in RESULTS if x["ok"])
    report = {"date": time.strftime("%Y-%m-%d %H:%M"), "construction_s": round(build_s), "demo": summary["stats"], "documents_DEMO-20": nbig,
              "scenarios": len(RESULTS), "reussis": ok, "echecs": [x for x in RESULTS if not x["ok"]], "performances": perf, "details": RESULTS}
    out_p = ROOT / "tests" / "reports" / "scenarios_agence.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{ok}/{len(RESULTS)} scénarios réussis — rapport : {out_p}")
    if not a.garder and not a.dossier:
        import shutil

        shutil.rmtree(target.parent, ignore_errors=True)
    return 0 if ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
