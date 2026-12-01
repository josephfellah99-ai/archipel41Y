"""1.7 — fiabilité de l'intranet sur un VRAI serveur (uvicorn), base SQLite isolée, données fictives.

  .venv/bin/python tests/integration/intranet_fiabilite.py
Résultat : tests/reports/intranet_fiabilite.json

REL-01  écoute réseau local : serveur lancé sur 0.0.0.0, joignable par l'adresse IP de la machine (pas seulement 127.0.0.1) ;
REL-02  25 collaborateurs simultanés : connexions, créations et lectures en parallèle ; aucune erreur serveur, aucune
        écriture confirmée perdue, aucun doublon ;
REL-03  écritures concurrentes sur un même élément : une seule réussit par version, les autres reçoivent 409 ;
REL-04  arrêt brutal (kill -9) pendant des écritures : au redémarrage, base intègre (PRAGMA integrity_check), toutes les
        écritures confirmées (201) présentes, chaînage du journal intact ;
REL-05  redémarrage normal : les sessions ouvertes restent valides (clé persistante), les données sont là.
"""
import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable
PW = "Intranet#Test-2026"


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1)); return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


class Server:
    def __init__(self, data, port, host="0.0.0.0"):
        self.data, self.port, self.host = data, port, host
        self.p = None

    def start(self):
        env = {**os.environ, "ARCHIPEL_MODE": "server", "ARCHIPEL_DATA_DIR": str(self.data), "ARCHIPEL_PORT": str(self.port),
               "ARCHIPEL_HOST": self.host, "ARCHIPEL_DATABASE_URL": "", "ARCHIPEL_ENV": "test"}
        self.p = subprocess.Popen([PY, "-m", "app"], cwd=ROOT / "web" / "backend", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(150):
            try:
                if httpx.get(f"http://127.0.0.1:{self.port}/api/health", timeout=1).status_code == 200:
                    return
            except httpx.HTTPError:
                time.sleep(0.2)
        raise RuntimeError("serveur non démarré")

    def kill9(self):
        self.p.send_signal(signal.SIGKILL); self.p.wait(10)

    def stop(self):
        if self.p and self.p.poll() is None:
            self.p.terminate(); self.p.wait(15)


def main():
    out = {}
    data = Path(tempfile.mkdtemp(prefix="a41intranet_"))
    port = free_port()
    S = Server(data, port)
    S.start()
    B = f"http://127.0.0.1:{port}"
    try:
        r = httpx.post(B + "/api/setup", json={"agency_name": "Agence intranet (test)", "admin_email": "admin@intranet-test.fr", "admin_name": "Admin Test", "admin_password": PW})
        H = {"Authorization": "Bearer " + r.json()["token"]}
        p = httpx.post(B + "/api/projects", json={"code": "LAN-1", "name": "Opération réseau local"}, headers=H).json()
        users = []
        for i in range(25):
            email = f"collab{i}@intranet-test.fr"
            httpx.post(B + "/api/users", json={"email": email, "full_name": f"Collaborateur {i}", "role": "manager", "password": PW}, headers=H)
            users.append(email)

        # REL-01 réseau local
        ip = lan_ip()
        ok_lan = False
        if ip and not ip.startswith("127."):
            try:
                ok_lan = httpx.get(f"http://{ip}:{port}/api/health", timeout=3).status_code == 200
            except httpx.HTTPError:
                ok_lan = False
        out["REL-01"] = {"ip": ip, "statut": "réussi" if ok_lan else ("non exécuté" if not ip else "échoué"),
                         "observation": "serveur sur 0.0.0.0 joint par l'adresse de la machine" if ok_lan else "aucune adresse réseau disponible" if not ip else "injoignable"}

        # REL-02 25 collaborateurs simultanés
        def work(email):
            c = httpx.Client(base_url=B, timeout=60)
            tok = c.post("/api/auth/login", json={"email": email, "password": PW}).json()["token"]
            h = {"Authorization": "Bearer " + tok}
            res = {"created": [], "errors": 0, "codes": []}
            for k in range(8):
                rid = str(uuid.uuid4())
                r = c.post("/api/actions", json={"project_id": p["id"], "title": f"{email} tâche {k}"}, headers={**h, "X-Client-Id": rid})
                res["codes"].append(r.status_code)
                if r.status_code == 201:
                    res["created"].append(r.json()["id"])
                elif r.status_code >= 500:
                    res["errors"] += 1
                g = c.get("/api/projects", headers=h)
                res["codes"].append(g.status_code)
                res["errors"] += int(g.status_code >= 500)
            return res
        t0 = time.time()
        with ThreadPoolExecutor(25) as ex:
            rs = list(ex.map(work, users))
        dur = time.time() - t0
        created = [x for r in rs for x in r["created"]]
        # vérification DANS LA BASE (pas par une liste d'API, qui peut être paginée)
        con = sqlite3.connect(data / "archipel41.db")
        ids = {r[0] for r in con.execute("SELECT id FROM actions WHERE project_id = ?", (p["id"],))}
        titles = [r[0] for r in con.execute("SELECT title FROM actions WHERE project_id = ?", (p["id"],))]
        con.close()
        missing = [x for x in created if x not in ids]
        dups = len(titles) - len(set(titles))
        errors = sum(r["errors"] for r in rs)
        out["REL-02"] = {"utilisateurs": 25, "creations_confirmees": len(created), "requetes": sum(len(r["codes"]) for r in rs),
                         "erreurs_serveur": errors, "ecritures_perdues": len(missing), "doublons": dups, "duree_s": round(dur, 1),
                         "statut": "réussi" if (errors == 0 and not missing and dups == 0 and len(created) == 200) else "échoué"}

        # REL-03 écritures concurrentes sur le même élément
        v = httpx.get(B + f"/api/projects/{p['id']}", headers=H).json()["version"]
        toks = [httpx.post(B + "/api/auth/login", json={"email": e, "password": PW}).json()["token"] for e in users[:10]]
        barrier = threading.Barrier(10)
        codes = []

        def upd(i):
            barrier.wait()
            r = httpx.put(B + f"/api/projects/{p['id']}", json={"name": f"Nom concurrent {i}", "version": v}, headers={"Authorization": "Bearer " + toks[i]}, timeout=30)
            codes.append(r.status_code)
        th = [threading.Thread(target=upd, args=(i,)) for i in range(10)]
        [t.start() for t in th]; [t.join() for t in th]
        out["REL-03"] = {"tentatives": 10, "reussies": codes.count(200), "conflits_409": codes.count(409), "autres": [c for c in codes if c not in (200, 409)],
                         "statut": "réussi" if codes.count(200) == 1 and codes.count(409) == 9 else "échoué"}

        # REL-04 arrêt brutal pendant des écritures
        acked, stop = [], threading.Event()

        def writer(n):
            c = httpx.Client(base_url=B, timeout=5)
            while not stop.is_set():
                rid = str(uuid.uuid4())
                try:
                    r = c.post("/api/clients", json={"name": f"Écriture {n}-{rid[:6]}"}, headers={**H, "X-Client-Id": rid})
                    if r.status_code == 201:
                        acked.append(rid)
                except httpx.HTTPError:
                    pass
        ws = [threading.Thread(target=writer, args=(n,)) for n in range(6)]
        [w.start() for w in ws]
        time.sleep(4)
        S.kill9()
        stop.set(); [w.join() for w in ws]
        db = data / "archipel41.db"
        integ = sqlite3.connect(db).execute("PRAGMA integrity_check").fetchone()[0]
        S.start()
        con = sqlite3.connect(db)  # vérification dans la base, pas par la liste d'API (limitée à 500 éléments)
        present = {r[0] for r in con.execute("SELECT id FROM clients")}
        con.close()
        lost = [x for x in acked if x not in present]
        chain = httpx.get(B + "/api/history/integrity", headers=H).json()
        out["REL-04"] = {"ecritures_confirmees_avant_arret": len(acked), "perdues": len(lost), "integrity_check": integ,
                         "journal_intact": chain.get("intact"), "statut": "réussi" if (integ == "ok" and not lost and chain.get("intact") and acked) else "échoué"}
        # REL-05 redémarrage normal : même jeton valide après redémarrage
        S.stop(); S.start()
        r = httpx.get(B + f"/api/projects/{p['id']}", headers=H)
        out["REL-05"] = {"jeton_valide_apres_redemarrage": r.status_code == 200, "donnees_presentes": r.status_code == 200 and r.json().get("code") == "LAN-1",
                         "statut": "réussi" if r.status_code == 200 and r.json().get("code") == "LAN-1" else "échoué"}
    finally:
        S.stop()
    rep = ROOT / "tests" / "reports" / "intranet_fiabilite.json"
    rep.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    sys.exit(0 if all(v["statut"] == "réussi" for v in out.values() if v["statut"] != "non exécuté") else 1)


if __name__ == "__main__":
    main()
