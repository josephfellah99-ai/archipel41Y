"""1.10, refonte étape 4 — contrastes de la palette (WCAG 2.1, niveau AA), thèmes clair et sombre.

Lit les jetons de couleur dans web/frontend/src/index.css (aucune valeur recopiée ici) et calcule le contraste de chaque
couleur de texte sur chaque fond où l'interface la pose :
  - textes (ink, muted, sage, forest, danger, warn, info, ok) sur bg, surface, sunken : seuil 4,5:1 ;
  - pastilles « chip » : texte X sur fond X à 10/15/20 % posé sur surface : seuil 4,5:1 ;
  - bouton principal : texte blanc (clair) / bg (sombre) sur forest : seuil 4,5:1 ;
  - éléments non textuels (bordures de champ « line » exclues : décoratives) : sage, forest sur surface : seuil 3:1.
Résultat : tests/reports/contrastes_aa.json ; code de sortie 1 si une combinaison est sous son seuil.
    python tests/scenarios/contrastes_aa.py
    python tests/scenarios/contrastes_aa.py --css <autre index.css> --sortie contrastes_aa_avant.json   (mesure « avant »)
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARG = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d  # noqa: E731
CSS = Path(ARG("--css", ROOT / "web/frontend/src/index.css")).read_text(encoding="utf-8")


def tokens(block_selector: str) -> dict[str, tuple[int, int, int]]:
    m = re.search(re.escape(block_selector) + r"\s*\{(.*?)\}", CSS, re.S)
    if not m:
        raise SystemExit(f"Bloc {block_selector} introuvable dans index.css")
    return {k: tuple(int(x) for x in v.split()) for k, v in re.findall(r"--([a-z]+):\s*(\d+ \d+ \d+);", m.group(1))}


def lum(c):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(x) for x in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def over(fg, bg, alpha):
    return tuple(round(alpha * f + (1 - alpha) * b) for f, b in zip(fg, bg))


def check(theme: str, t: dict) -> list[dict]:
    rows = []
    texts = ["ink", "muted", "sage", "forest", "danger", "warn", "info", "ok"]
    for fg in texts:
        for bg in ("bg", "surface", "sunken"):
            rows.append({"theme": theme, "kind": "texte", "fg": fg, "bg": bg, "ratio": ratio(t[fg], t[bg]), "seuil": 4.5})
    for c in ("danger", "warn", "info", "ok", "sage", "forest", "muted"):
        for a in (0.10, 0.15, 0.20):
            rows.append({"theme": theme, "kind": "pastille", "fg": c, "bg": f"{c}/{int(a * 100)} sur surface",
                         "ratio": ratio(t[c], over(t[c], t["surface"], a)), "seuil": 4.5})
    btn_text = (255, 255, 255) if theme == "clair" else t["bg"]
    rows.append({"theme": theme, "kind": "bouton", "fg": "blanc" if theme == "clair" else "bg", "bg": "forest", "ratio": ratio(btn_text, t["forest"]), "seuil": 4.5})
    for c in ("sage", "forest"):
        rows.append({"theme": theme, "kind": "non textuel", "fg": c, "bg": "surface", "ratio": ratio(t[c], t["surface"]), "seuil": 3.0})
    for r in rows:
        r["ratio"] = round(r["ratio"], 2)
        r["ok"] = r["ratio"] >= r["seuil"]
    return rows


def main():
    rows = check("clair", tokens(":root")) + check("sombre", tokens(".dark"))
    bad = [r for r in rows if not r["ok"]]
    out = ROOT / "tests/reports" / ARG("--sortie", "contrastes_aa.json")
    out.write_text(json.dumps({"total": len(rows), "conformes": len(rows) - len(bad), "sous_le_seuil": bad, "combinaisons": rows},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    for r in bad:
        print(f"✘ {r['theme']:6} {r['kind']:11} {r['fg']:7} sur {r['bg']:22} {r['ratio']:5} < {r['seuil']}")
    print(f"{len(rows) - len(bad)}/{len(rows)} combinaisons conformes — {out}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
