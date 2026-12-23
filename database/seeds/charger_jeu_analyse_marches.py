"""Charge le jeu FICTIF d'analyse des marchés dans Archipel 41, par les routes publiques de l'API.

Rien n'est écrit directement en base : le chargement suit le chemin d'un utilisateur (création du projet, des lots et
des entreprises, import des DPGF, du CCTP, des devis et des pièces financières). Il sert à la recette et à la
démonstration, et vérifie ainsi l'import de bout en bout.

Utilisation sur un serveur en marche (compte administrateur ou gestionnaire) :
    python database/seeds/charger_jeu_analyse_marches.py DOSSIER --url http://localhost:8000 --email moi@agence.fr
Le mot de passe est demandé à l'écran (ou lu dans la variable A41_PASSWORD). Le dossier est celui produit par
jeu_analyse_marches.py ; il est généré s'il n'existe pas.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def _post_file(client, headers, url, path: Path, field: str, **form):
    with open(path, "rb") as f:
        r = client.post(url, files={field: (path.name, f.read())}, data={k: v for k, v in form.items() if v is not None},
                        headers=headers)
    if r.status_code >= 300:
        raise RuntimeError(f"{path.name} : {url} → {r.status_code} {r.text[:300]}")
    return r.json()


def charger(client, headers: dict, dossier: Path, *, code: str | None = None) -> dict:
    """client : TestClient FastAPI ou httpx.Client(base_url=…). Retourne le compte rendu du chargement."""
    dossier = Path(dossier)
    m = json.loads((dossier / "manifeste.json").read_text(encoding="utf-8"))
    p = m["projet"]
    r = client.post("/api/projects", json={"code": code or p["code"], "name": p["name"], "address": p["address"], "city": p["city"]},
                    headers=headers)
    if r.status_code != 201:
        raise RuntimeError(f"Création du projet : {r.status_code} {r.text[:300]}")
    pid = r.json()["id"]
    lots = {}
    for lot in m["lots"]:
        r = client.post("/api/lots", json={"project_id": pid, "code": lot["code"], "name": lot["name"]}, headers=headers)
        if r.status_code != 201:
            raise RuntimeError(f"Lot {lot['code']} : {r.status_code} {r.text[:300]}")
        lots[lot["code"]] = r.json()["id"]
    companies = {}
    for ents in m["entreprises"].values():
        for c in ents:
            if c["name"] in companies:
                continue
            r = client.post("/api/companies", json={"name": c["name"], "siret": c["siret"], "address": c["address"],
                                                    "phone": c["phone"]}, headers=headers)
            if r.status_code != 201:
                raise RuntimeError(f"Entreprise {c['name']} : {r.status_code} {r.text[:300]}")
            companies[c["name"]] = r.json()["id"]
    report = {"project_id": pid, "lots": lots, "companies": companies, "dpgf": {}, "cctp": {}, "offres": [], "autres": []}
    for piece in m["pieces"]:
        path = dossier / piece["fichier"]
        lot_id = lots.get(piece["lot"]) if piece.get("lot") else None
        if piece["kind"] == "dpgf":
            report["dpgf"][piece["lot"]] = _post_file(client, headers, "/api/dpgf/import", path, "file", project_id=pid, lot_id=lot_id)
        elif piece["kind"] == "cctp":
            report["cctp"][piece["lot"]] = _post_file(client, headers, "/api/cctp/import", path, "file", project_id=pid, lot_id=lot_id)
        else:
            for res in _post_file(client, headers, "/api/quotes/import", path, "files", project_id=pid, lot_id=lot_id):
                entry = {"fichier": piece["fichier"], "kind_attendu": piece["kind"], "format": piece["format"], "lot": piece.get("lot")}
                if "quote" in res:
                    q = res["quote"]
                    entry.update(quote_id=q["id"], document_id=q["document_id"], doc_kind=q.get("doc_kind"),
                                 declared_ht=q.get("declared_ht"), lines=len(q.get("lines") or []), lot_id=q.get("lot_id"),
                                 pending=res.get("pending_classification"))
                    report["offres"].append(entry)
                else:
                    entry.update(document_id=res["document"]["id"], doc_kind=res["document"]["doc_kind"], redirected=res.get("redirected"))
                    report["autres"].append(entry)
    return report


def main(argv: list[str]) -> int:
    import argparse
    import getpass
    import os

    import httpx

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dossier", type=Path)
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--email", required=True)
    ap.add_argument("--code", default=None, help="code du projet créé (DEMO-AM par défaut)")
    a = ap.parse_args(argv)
    if not (a.dossier / "manifeste.json").exists():
        sys.path.insert(0, str(Path(__file__).parent))
        from jeu_analyse_marches import generate

        generate(a.dossier)
    pw = os.environ.get("A41_PASSWORD") or getpass.getpass("Mot de passe : ")
    with httpx.Client(base_url=a.url, timeout=300) as c:
        r = c.post("/api/auth/login", json={"email": a.email, "password": pw})
        if r.status_code != 200:
            print(f"Connexion refusée : {r.status_code} {r.text[:200]}")
            return 1
        rep = charger(c, {"Authorization": f"Bearer {r.json()['token']}"}, a.dossier, code=a.code)
    print(f"Projet créé : {rep['project_id']} – {len(rep['lots'])} lots, {len(rep['offres'])} offres, {len(rep['autres'])} autres pièces.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
