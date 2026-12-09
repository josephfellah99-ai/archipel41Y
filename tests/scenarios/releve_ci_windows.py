"""Relevé d'une exécution du workflow « build et test Windows » (API publique de GitHub), pour le rapport.

    .venv/bin/python tests/scenarios/releve_ci_windows.py <id_execution> [<id_execution> …]

Pour chaque exécution : commit, conclusion, chaque tâche et chaque étape avec sa conclusion et sa durée, et les
artefacts produits. Rien n'est saisi à la main ; une étape non exécutée (sautée, annulée) est rapportée comme telle.
Résultat : tests/reports/windows_ci_1.11.json
"""
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "josephfellah99-ai/archipel41y"


def api(path):
    out = subprocess.run(["gh", "api", f"repos/{REPO}/{path}"], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def secs(a, b):
    if not a or not b:
        return None
    f = "%Y-%m-%dT%H:%M:%SZ"
    return int((datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds())


def releve(run_id: str) -> dict:
    r = api(f"actions/runs/{run_id}")
    jobs = api(f"actions/runs/{run_id}/jobs?per_page=100")["jobs"]
    arts = api(f"actions/runs/{run_id}/artifacts")["artifacts"]
    return {
        "id": r["id"], "url": r["html_url"], "commit": r["head_sha"], "titre": r["display_title"], "statut": r["status"],
        "conclusion": r["conclusion"], "debut": r["run_started_at"], "fin": r["updated_at"],
        "taches": [{"nom": j["name"], "conclusion": j["conclusion"], "duree_s": secs(j["started_at"], j["completed_at"]),
                    "machine": (j.get("labels") or [None])[0],
                    "etapes": [{"nom": s["name"], "conclusion": s["conclusion"], "duree_s": secs(s.get("started_at"), s.get("completed_at"))}
                               for s in j["steps"]]} for j in jobs],
        "artefacts": [{"nom": a["name"], "taille_octets": a["size_in_bytes"], "expire": a["expires_at"], "id": a["id"],
                       "empreinte": a.get("digest")} for a in arts],
    }


def main():
    out = {"date": datetime.now(timezone.utc).isoformat(timespec="seconds"), "executions": [releve(i) for i in sys.argv[1:]]}
    p = ROOT / "tests" / "reports" / "windows_ci_1.11.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    for e in out["executions"]:
        print(e["id"], e["conclusion"], e["commit"][:7])
        for j in e["taches"]:
            print("  ", j["nom"], j["conclusion"], j["duree_s"], "s")


if __name__ == "__main__":
    main()
