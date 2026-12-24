"""Audit 1.11 — matrice rôle × route (toutes les routes de l'API, chaque rôle) et confidentialité, avec rapport.

SEC111-01  lecture : chaque route GET est appelée par chaque rôle (administrateur, gestionnaire, collaborateur, lecteur,
           collaborateur hors équipe, invité) avec les identifiants réels de l'agence. Une route d'un module dont le
           niveau effectif du rôle est « Aucun accès » ne doit jamais renvoyer de donnée marquée.
SEC111-02  projet confidentiel : un collaborateur hors de l'équipe essaie TOUTES les routes GET avec TOUS les identifiants
           du projet et de ses objets → aucune donnée marquée.
SEC111-03  invité (code d'accès) : aucune route hors /api/guest, /api/auth/me et /api/share ne lui répond 2xx.
SEC111-04  écriture : un collaborateur essaie toutes les routes d'écriture des modules qui lui sont fermés
           (honoraires, coûts, commercial) → rien n'est modifié.

Le résultat complet est écrit dans tests/reports/matrice_roles_routes.json (statut obtenu par rôle et par route).
"""
import json
import re
import uuid
from datetime import datetime, timezone

from conftest import PASSWORD, ROOT
from test_audit16_securite import MARK, SKIP_MUTATING, _dataset, _fill, _lenient, _routes, _snapshot

REPORT = ROOT / "tests" / "reports" / "matrice_roles_routes.json"
# Routes servies hors du contrôle standard (publiques par conception, ou réservées à l'invité / au portail externe)
OPEN = re.compile(r"^/api/(health|version|meta/public|setup|auth/login|guest/|share/|calendar/ics/|calendar/oauth/|client-errors)")
PROJECT_KEYS = ("project", "phase", "party", "lot", "document", "contract", "amendment", "invoice", "time", "cost",
                "action", "obs", "transmittal", "event", "comment")


def _user(agency_id, role, permissions=None):
    from app.db import SessionLocal
    from app.models import User
    from app.security import create_access_token, hash_password

    db = SessionLocal()
    u = User(agency_id=agency_id, email=f"{role}.{uuid.uuid4().hex[:8]}@test.fr", full_name=f"{role} hors équipe", role=role,
             password_hash=hash_password(PASSWORD), permissions=permissions or {})
    db.add(u)
    db.flush()
    h = {"Authorization": f"Bearer {create_access_token(u, db)}"}
    db.commit()
    uid = u.id
    db.close()
    return uid, h


def _confidential(project_id):
    from app.db import SessionLocal
    from app.models import Project

    db = SessionLocal()
    p = db.get(Project, project_id)
    p.confidential = True
    db.commit()
    db.close()


def _neutralise_annuaire(ids):
    """Le client et l'entreprise sont dans l'annuaire commun de l'agence (non confidentiel) : on retire leur marqueur
    pour que seule une donnée du projet confidentiel puisse être détectée."""
    from app.db import SessionLocal
    from app.models import Client, Company

    db = SessionLocal()
    db.get(Client, ids["client"]).name = "Client annuaire"
    db.get(Company, ids["company"]).name = "Entreprise annuaire"
    db.commit()
    db.close()


# Le client et l'entreprise appartiennent à l'annuaire commun de l'agence (non confidentiel) : les entrées de journal
# de leur création, antérieures à la neutralisation, gardent leur ancien nom. Ce n'est pas une donnée du projet.
ANNUAIRE = (f"Client {MARK}", f"Entreprise {MARK}")


def _leaks(r):
    if not 200 <= r.status_code < 300:
        return False
    text = r.text
    for s in ANNUAIRE:
        text = text.replace(s, "")
    return MARK in text


def _guest(client, admin_headers, project_id):
    r = client.post("/api/invitations", json={"kind": "projet", "label": "Matrice", "guest_name": "Invité matrice",
                                              "project_ids": [project_id], "modules": ["fiche", "documents"], "valid_days": 1},
                    headers=admin_headers)
    assert r.status_code == 201, r.text
    g = client.post("/api/guest/redeem", json={"code": r.json()["code"]}).json()
    return {"Authorization": f"Bearer {g['token']}"}


def test_sec111_matrice_roles_routes(client):
    from app.models import User
    from app.security import MODULES, module_for_path, module_level

    a, ids = _dataset(client)
    lc = _lenient(client)
    outsider_id, outsider = _user(a["agency_id"], "member")
    roles = {"admin": a["admin"], "manager": a["manager"], "member": a["member"], "viewer": a["viewer"],
             "member_hors_equipe": outsider, "guest": _guest(client, a["admin"], ids["project"])}
    # niveau effectif attendu par rôle (mêmes règles que le serveur, sans autorisation particulière)
    probe = {r: User(role=r, permissions={}) for r in ("admin", "manager", "member", "viewer")}
    probe["member_hors_equipe"] = probe["member"]

    matrix, refus_attendus_non_respectes, erreurs_serveur = {}, [], []
    for m, path in _routes(client):
        if m != "GET" or OPEN.search(path):
            continue
        candidates = [ids[k] for k in ids] if "{" in path else [None]
        module = module_for_path(path.replace("{", "x").replace("}", "x"))
        row = {"module": MODULES.get(module, "—") if module else "—"}
        for role, h in roles.items():
            codes, leaked = set(), False
            for v in candidates:
                r = lc.get(_fill(path, v) if v else path, headers=h)
                codes.add(r.status_code)
                leaked = leaked or _leaks(r)
                if r.status_code >= 500:
                    erreurs_serveur.append(f"{role} GET {path} → {r.status_code}")
            row[role] = {"statuts": sorted(codes), "donnee_marquee": leaked}
            if role == "guest" and leaked and path != "/api/auth/me":   # /api/auth/me : l'invité y lit son propre accès
                refus_attendus_non_respectes.append(f"invité : GET {path}")
            elif role in probe and module and module_level(probe[role], module) == "none" and leaked:
                refus_attendus_non_respectes.append(f"{role} (module « {MODULES[module]} » fermé) : GET {path}")
        matrix[f"GET {path}"] = row

    REPORT.write_text(json.dumps({
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "objet": "Matrice rôle × route : statuts HTTP obtenus en lecture, avec les identifiants réels de l'agence ; "
                 "« donnee_marquee » = la réponse contenait une donnée de l'agence (marqueur).",
        "roles": list(roles), "routes": len(matrix),
        "refus_attendus_non_respectes": refus_attendus_non_respectes, "erreurs_serveur": erreurs_serveur,
        "matrice": matrix}, ensure_ascii=False, indent=1), encoding="utf-8")
    assert not erreurs_serveur, erreurs_serveur
    assert not refus_attendus_non_respectes, refus_attendus_non_respectes


def test_sec111_projet_confidentiel_toutes_routes(client):
    a, ids = _dataset(client)
    _confidential(ids["project"])
    _neutralise_annuaire(ids)
    _, outsider = _user(a["agency_id"], "member")
    lc = _lenient(client)
    # contrôle : un membre de l'équipe voit bien le projet (sinon le test ne prouverait rien)
    assert MARK in lc.get(f"/api/projects/{ids['project']}", headers=a["member"]).text
    leaks = []
    for m, path in _routes(client):
        if m != "GET" or OPEN.search(path) or "{" not in path:
            continue
        for k in PROJECT_KEYS:
            r = lc.get(_fill(path, ids[k]), headers=outsider)
            if _leaks(r):
                leaks.append(f"GET {path} ({k})")
    # listes sans identifiant : aucune ne doit contenir le projet confidentiel
    for m, path in _routes(client):
        if m == "GET" and "{" not in path and not OPEN.search(path):
            for q in ("", f"?project_id={ids['project']}"):
                r = lc.get(path + q, headers=outsider)
                if _leaks(r):
                    leaks.append(f"GET {path}{q}")
    (ROOT / "tests/reports/confidentiel_fuites.json").write_text(json.dumps(leaks, ensure_ascii=False, indent=1), encoding="utf-8")
    assert not leaks, leaks


def test_sec111_invite_hors_portail(client):
    a, ids = _dataset(client)
    gh = _guest(client, a["admin"], ids["project"])
    lc = _lenient(client)
    ok = []
    for m, path in _routes(client):
        if OPEN.search(path) or path in ("/api/auth/me", "/api/auth/logout"):
            continue
        r = lc.request(m, _fill(path, ids["project"]), headers=gh, json={})
        if 200 <= r.status_code < 300:
            ok.append(f"{m} {path} → {r.status_code}")
    assert not ok, ok


def test_sec111_collaborateur_ne_modifie_pas_les_modules_fermes(client):
    from app.security import module_for_path

    a, ids = _dataset(client)
    before = _snapshot(a["agency_id"])
    lc = _lenient(client)
    tried = 0
    for m, path in _routes(client):
        if m == "GET" or SKIP_MUTATING.search(path):
            continue
        if module_for_path(path.replace("{", "x").replace("}", "x")) not in ("honoraires", "couts", "commercial"):
            continue
        for v in (ids.values() if "{" in path else [None]):
            lc.request(m, _fill(path, v) if v else path, headers=a["member"],
                       json={"title": "x", "label": "x", "amount_ht": 1, "hourly_cost": 1, "lines": []})
            tried += 1
    after = _snapshot(a["agency_id"])
    changed = [k for k in after if before.get(k) != after[k]]
    # la saisie de temps du collaborateur lui-même reste permise (module « Temps passés » ouvert en écriture) : hors champ
    assert tried > 50 and not changed, changed


# Mission d'audit T01 : la matrice ci-dessus ne confronte aux modules fermés que les routes dont l'URL nomme un module,
# et seulement avec les niveaux par défaut des rôles. Ce balayage-ci ferme UN module par autorisation fine (« Aucun accès »
# posé par l'administrateur), marque les données de ce module, puis appelle TOUTES les routes GET (identifiants réels,
# paramètre de recherche marqué) : aucune réponse ne doit contenir le marqueur du module fermé.
MODULE_MARKS = {"finances": "ZQFINQZ", "documents": "ZQDOCQZ", "devis": "ZQDEVQZ"}


def _module_dataset(client):
    from app.db import SessionLocal
    from app.models import DocumentVersion

    from conftest import new_agency

    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = client.post("/api/projects", json={"code": "MODF", "name": "Projet modules fermés", "budget_initial": 50000,
                                           "team": [{"user_id": a["member_id"]}]}, headers=h).json()
    ids = {"project": p["id"]}
    fin = MODULE_MARKS["finances"]
    ids["finance"] = client.post("/api/finance-entries", json={"project_id": p["id"], "kind": "marche", "label": f"Marché {fin}",
                                                               "reference": fin, "entry_date": "2026-03-02", "amount_ht": 12345.67},
                                 headers=h).json()["id"]
    doc = MODULE_MARKS["documents"]
    up = client.post("/api/documents/upload", files={"files": (f"Note {doc}.txt", f"Clause {doc} sur les pénalités".encode())},
                     data={"project_id": p["id"]}, headers=h)
    ids["document"] = up.json()["documents"][0]["id"]
    db = SessionLocal()
    ids["version"] = db.query(DocumentVersion).filter(DocumentVersion.document_id == ids["document"]).first().id
    db.close()
    dev = MODULE_MARKS["devis"]
    ids["quote"] = client.post("/api/quotes", json={"project_id": p["id"], "company_name_raw": f"Entreprise {dev}", "reference": dev},
                               headers=h).json()["id"]
    return a, ids


def test_sec111_modules_fermes_par_autorisation_fine(client):
    a, ids = _module_dataset(client)
    lc = _lenient(client)
    fuites = []
    for module, mark in MODULE_MARKS.items():
        uid, h = _user(a["agency_id"], "member", {"modules": {module: "none"}})
        # le compte fait partie de l'équipe : seul le module fermé peut expliquer un refus
        from app.db import SessionLocal
        from app.models import Project

        db = SessionLocal()
        pr = db.get(Project, ids["project"])
        pr.team = [*(pr.team or []), {"user_id": uid}]
        db.commit()
        db.close()
        for m, path in _routes(client):
            if m != "GET" or OPEN.search(path):
                continue
            candidates = list(ids.values()) if "{" in path else [None]
            for v in candidates:
                url = _fill(path, v) if v else path
                r = lc.get(url, params={"q": mark}, headers=h)
                if 200 <= r.status_code < 300 and mark in r.text:
                    fuites.append(f"module « {module} » fermé : GET {path} ({v or 'sans identifiant'})")
                    break
    print("\n".join(fuites))
    assert not fuites, "\n".join(fuites)
