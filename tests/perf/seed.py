"""Jeu de données de charge FICTIF, dans une base isolée (ARCHIPEL_DATA_DIR dédié). Aucune donnée réelle."""
import os, random, sys, time, uuid, hashlib
from datetime import date, datetime, timedelta, timezone
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2] / "web" / "backend"))
os.environ.setdefault("ARCHIPEL_ENV", "test")
from fastapi.testclient import TestClient
from app.main import create_app
from app.db import SessionLocal
from app import models as M
from app.security import hash_password

random.seed(41)
N_PROJ = int(os.environ.get("N_PROJ", 200))
c = TestClient(create_app())
PW = "Perf#Archipel41-fictif"
r = c.post("/api/setup", json={"agency_name": "Agence FICTIVE de charge", "admin_email": "admin@charge-fictive.fr", "admin_name": "Admin Charge", "admin_password": PW})
assert r.status_code == 201, r.text
h = {"Authorization": "Bearer " + r.json()["token"]}
t0 = time.time()
users = []
for i in range(25):
    u = c.post("/api/users", json={"email": f"collab{i}@charge-fictive.fr", "full_name": f"Collaborateur {i}", "role": "member" if i else "manager", "password": PW}, headers=h).json()
    users.append(u["id"])
projects = []
for i in range(N_PROJ):
    p = c.post("/api/projects", json={"code": f"P{i:04d}", "name": f"Opération fictive {i}", "team": [{"user_id": users[i % 25], "role": "chef"}]}, headers=h).json()
    projects.append(p["id"])
    k = c.post("/api/fee-contracts", json={"project_id": p["id"], "lines": [{"phase_code": ph, "amount_ht": 5000 + i} for ph in ("ESQ", "APS", "APD", "PRO", "DET")]}, headers=h).json()
    c.post(f"/api/fee-contracts/{k['id']}/sign", json={}, headers=h)
print("projets via API", round(time.time() - t0, 1), "s")
db = SessionLocal()
ag = db.query(M.Agency).first().id
admin = db.query(M.User).filter(M.User.email == "admin@charge-fictive.fr").first().id
for uid in users + [admin]:
    db.add(M.CostRate(agency_id=ag, user_id=uid, hourly_cost=random.choice([38, 45, 52, 60]), valid_from=date(2024, 1, 1)))
today = date.today()
rows = []
for j in range(60000):  # temps saisis
    rows.append(M.TimeEntry(agency_id=ag, user_id=random.choice(users), project_id=random.choice(projects), phase_code=random.choice(["ESQ", "APS", "APD", "PRO", "DET"]),
                            work_date=today - timedelta(days=random.randint(0, 540)), minutes=random.choice([60, 120, 210, 240, 420]), status="valide"))
db.bulk_save_objects(rows); rows = []
for j in range(20000):
    pid = random.choice(projects)
    rows.append(M.Task(agency_id=ag, project_id=pid, name=f"Tâche fictive {j}", start_date=today - timedelta(days=random.randint(0, 400)), duration_days=random.randint(1, 30)))
db.bulk_save_objects(rows); rows = []
docs = []
for j in range(15000):
    did = str(uuid.uuid4()); pid = random.choice(projects)
    docs.append(M.Document(id=did, agency_id=ag, project_id=pid, name=f"Pièce fictive {j}.pdf", extension="pdf", category="autre", size=1000))
    rows.append(M.DocumentVersion(agency_id=ag, document_id=did, number=1, filename=f"p{j}.pdf", storage_key=f"absent/{did}", sha256=hashlib.sha256(did.encode()).hexdigest(), size=1000))
db.bulk_save_objects(docs); db.bulk_save_objects(rows); rows = []
for j in range(10000):
    rows.append(M.Observation(agency_id=ag, project_id=random.choice(projects), number=j + 1, title=f"Observation fictive {j}", observed_at=today - timedelta(days=random.randint(0, 300))))
db.bulk_save_objects(rows); rows = []
for j in range(8000):
    rows.append(M.Action(agency_id=ag, project_id=random.choice(projects), title=f"Action fictive {j}", due_date=today + timedelta(days=random.randint(-60, 60))))
db.bulk_save_objects(rows); rows = []
now = datetime.now(timezone.utc)
for j in range(80000):  # journal (entrées non scellées : hash nul, ignorées par le contrôle de chaînage)
    rows.append(M.AuditLog(agency_id=ag, user_id=random.choice(users), action=random.choice(["create", "update", "download"]), entity=random.choice(["projects", "documents", "tasks"]),
                           entity_id=str(uuid.uuid4()), summary=f"Entrée fictive {j}", project_id=random.choice(projects), at=now - timedelta(minutes=j)))
db.bulk_save_objects(rows); rows = []
for j in range(20000):
    rows.append(M.Notification(agency_id=ag, user_id=random.choice(users + [admin]), kind="info", title=f"Notification fictive {j}"))
db.bulk_save_objects(rows)
db.commit()
print("total", round(time.time() - t0, 1), "s")
print({t: db.execute(__import__("sqlalchemy").text(f"select count(*) from {t}")).scalar() for t in ("projects", "time_entries", "tasks", "documents", "audit_logs", "observations", "actions", "notifications", "fee_contracts")})
