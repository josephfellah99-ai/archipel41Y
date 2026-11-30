"""Résumé avant/après de l'audit ergonomique (tests/reports/ergonomie_avant.json et ergonomie.json) → ergonomie_resume.json."""
import json, pathlib, sys
R = pathlib.Path(__file__).resolve().parents[1] / "reports"
av, ap = json.loads((R / "ergonomie_avant.json").read_text()), json.loads((R / "ergonomie.json").read_text())
def summary(r):
    out = {}
    for vp in ("smartphone", "tablette", "bureau"):
        x = r[vp]
        serious = {k: v for k, v in x["axe"].items() if v["impact"] in ("critical", "serious")}
        out[vp] = (len(x["erreurs_js"]), len(x["debordement"]), sum(int(s.split(" : ")[1].split(" ")[0]) for s in x["sans_nom"]),
                   sum(v["noeuds"] for v in serious.values()), ", ".join(sorted(serious)) or "aucune")
    return out
a, b = summary(av), summary(ap)
rows = []
for vp in ("smartphone", "tablette", "bureau"):
    rows.append([f"{vp} — erreurs JavaScript / débordements", f"{a[vp][0]} / {a[vp][1]}", f"{b[vp][0]} / {b[vp][1]}"])
    rows.append([f"{vp} — éléments sans nom accessible", str(a[vp][2]), str(b[vp][2])])
    rows.append([f"{vp} — éléments en violation axe critique/sérieuse", f"{a[vp][3]} ({a[vp][4]})", f"{b[vp][3]} ({b[vp][4]})"])
k = ap.get("clavier", {})
rows.append(["Clavier (bureau) — éléments atteints / sans focus visible", "—", f"{k.get('elements_atteints')} / {len(k.get('sans_focus_visible', []))}"])
(R / "ergonomie_resume.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
print(json.dumps(rows, ensure_ascii=False, indent=1))
