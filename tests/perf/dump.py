"""Réponses JSON de routes de synthèse avec un code donné (argv[1]) sur une copie de données (argv[2]) → argv[3]."""
import json, os, sys
CODE, DATA, OUT = sys.argv[1:4]
os.environ["ARCHIPEL_DATA_DIR"] = DATA; os.environ["ARCHIPEL_ENV"] = "test"
sys.path.insert(0, CODE + "/web/backend")
from fastapi.testclient import TestClient
from app.main import create_app
c = TestClient(create_app())
res = {}
for who in ("admin@charge-fictive.fr", "collab3@charge-fictive.fr"):
    h = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": who, "password": "Perf#Archipel41-fictif"}).json()["token"]}
    pid = c.get("/api/projects", headers=h).json()[0]["id"]
    for path in ("/api/dashboard", "/api/coordination/overview", "/api/economie/overview", f"/api/projects/{pid}/economie", f"/api/projects/{pid}/fees"):
        r = c.get(path, headers=h); res[f"{who.split('@')[0]} {path.split('/')[2]}{'/'+path.split('/')[-1] if 'projects' in path else ''}"] = r.json()
json.dump(res, open(OUT, "w"), ensure_ascii=False, sort_keys=True, default=str)
print("ok", len(res))
