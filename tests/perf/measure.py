"""Mesure p50/p95 des routes principales sur la base de charge isolée, serveur réel (uvicorn), puis charge concurrente."""
import json, os, statistics, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
import httpx

DATA = sys.argv[1]; OUT = sys.argv[2]; PORT = int(sys.argv[3]) if len(sys.argv) > 3 else 8941
env = {**os.environ, "ARCHIPEL_DATA_DIR": DATA, "ARCHIPEL_PORT": str(PORT), "ARCHIPEL_HOST": "127.0.0.1", "ARCHIPEL_ENV": "test",
       "ARCHIPEL_LOGIN_MAX_ATTEMPTS": "1000"}
srv = subprocess.Popen([sys.executable, "-m", "app"], cwd=str(__import__("pathlib").Path(__file__).resolve().parents[2] / "web" / "backend"), env=env, stdout=subprocess.DEVNULL, stderr=open(DATA + "/srv.err", "w"))
B = f"http://127.0.0.1:{PORT}"
try:
    for _ in range(120):
        try:
            if httpx.get(B + "/api/health", timeout=2).status_code == 200: break
        except Exception: time.sleep(0.5)
    PW = "Perf#Archipel41-fictif"
    tok = lambda e: {"Authorization": "Bearer " + httpx.post(B + "/api/auth/login", json={"email": e, "password": PW}, timeout=30).json()["token"]}
    adm, mgr, mem = tok("admin@charge-fictive.fr"), tok("collab0@charge-fictive.fr"), tok("collab3@charge-fictive.fr")
    pid = httpx.get(B + "/api/projects", headers=adm, timeout=60).json()[0]["id"]
    routes = [("projets (liste)", "/api/projects", adm), ("projets (collaborateur)", "/api/projects", mem),
              ("tableau de bord", "/api/dashboard", adm), ("pilotage économique agence", "/api/economie/overview", adm),
              ("économie d'une opération", f"/api/projects/{pid}/economie", adm), ("honoraires d'une opération", f"/api/projects/{pid}/fees", adm),
              ("honoraires agence", "/api/fees/overview", adm), ("journal d'activité", "/api/history/activity", adm),
              ("journal (collaborateur)", "/api/history/activity", mem), ("documents d'une opération", f"/api/documents?project_id={pid}", adm),
              ("documents (tous)", "/api/documents", adm), ("tâches d'une opération", f"/api/tasks?project_id={pid}", adm),
              ("charge de l'équipe", "/api/workload", adm), ("feuille de temps semaine", "/api/time-entries/week", mem),
              ("coordination (synthèse)", "/api/coordination/overview", adm), ("notifications", "/api/notifications", mem),
              ("recherche transversale", "/api/search?q=fictive", adm)]
    res = {}
    for label, path, h in routes:
        ts, code, size = [], None, 0
        for i in range(12):
            t = time.perf_counter(); r = httpx.get(B + path, headers=h, timeout=300); ts.append((time.perf_counter() - t) * 1000)
            code, size = r.status_code, len(r.content)
        ts = ts[2:]  # 2 premiers appels = chauffe
        res[label] = {"path": path.split("?")[0], "status": code, "p50_ms": round(statistics.median(ts), 1), "p95_ms": round(sorted(ts)[int(0.95 * (len(ts) - 1))], 1),
                      "max_ms": round(max(ts), 1), "bytes": size}
        print(f"{label:34s} {code} p50={res[label]['p50_ms']:8.1f} p95={res[label]['p95_ms']:8.1f} ms  {size/1024:8.1f} Ko", flush=True)
    # charge concurrente : 16 utilisateurs simultanés, 10 requêtes chacun, routes courantes
    mix = ["/api/projects", f"/api/projects/{pid}/fees", "/api/notifications", f"/api/documents?project_id={pid}", "/api/time-entries/week"]
    def user(k):
        out = []
        for j in range(10):
            t = time.perf_counter(); r = httpx.get(B + mix[(k + j) % len(mix)], headers=mem if k % 2 else adm, timeout=300)
            out.append(((time.perf_counter() - t) * 1000, r.status_code, mix[(k + j) % len(mix)], "membre" if k % 2 else "admin", r.text[:120] if r.status_code != 200 else ""))
        return out
    t = time.perf_counter()
    with ThreadPoolExecutor(16) as ex:
        allr = [x for lst in ex.map(user, range(16)) for x in lst]
    dur = time.perf_counter() - t
    lat = sorted(x[0] for x in allr)
    res["_concurrence"] = {"utilisateurs": 16, "requetes": len(allr), "erreurs": sum(1 for x in allr if x[1] >= 500), "non_200": sum(1 for x in allr if x[1] != 200),
                           "debit_req_s": round(len(allr) / dur, 1), "detail_non_200": sorted({(x[2], x[3], x[1], x[4]) for x in allr if x[1] != 200}), "p50_ms": round(lat[len(lat) // 2], 1), "p95_ms": round(lat[int(0.95 * (len(lat) - 1))], 1)}
    print("concurrence", res["_concurrence"])
    json.dump(res, open(OUT, "w"), ensure_ascii=False, indent=1)
finally:
    srv.terminate(); srv.wait(10)
