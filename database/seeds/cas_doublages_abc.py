"""Cas « doublages A / B / C » du cahier des charges, en pièces FICTIVES importables (recette de la phase 3).

Situation (§ 14 du cahier des charges) : trois entreprises répondent à un lot de doublage et d'isolation.
- Entreprise A : doublage 100 mm, laine minérale, 65 €/m² ;
- Entreprise B : doublage 120 mm, laine minérale, 72 €/m² ;
- Entreprise C : doublage 140 mm, isolant biosourcé, 89 €/m².

Conclusion attendue : l'entreprise A n'est pas la meilleure parce qu'elle est la moins chère. Les offres ne sont pas
comparables en l'état (épaisseurs et matériaux différents, ni résistance thermique ni conductivité écrites) : des
précisions sont demandées plutôt qu'une conclusion inventée.

Les pièces sont produites avec le générateur du jeu d'essai (mêmes mises en page : PDF à tableau, classeur Excel) et
portent toutes la mention « document fictif ». Aucune donnée réelle d'entreprise n'est utilisée.

    python database/seeds/cas_doublages_abc.py DOSSIER
"""
from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from jeu_analyse_marches import FICTIF, Builder, h1, norm, red  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer  # noqa: E402

LOT = ("12", "Doublages et isolation des façades")
SURFACE = 250
OFFRES = [
    ("Doublages Alpha SARL", "Doublage 100 mm laine minérale", Decimal("65")),
    ("Isolation Bêta Ouest", "Doublage 120 mm laine minérale", Decimal("72")),
    ("Gamma Écomatériaux", "Doublage 140 mm isolant biosourcé", Decimal("89")),
]
CCTP = [("12.1", "Doublages isolants des murs de façade",
         "Doublage isolant posé sur ossature métallique, parement en plaque de plâtre BA13, avec pare-vapeur. "
         "Résistance thermique de l'isolant R d'au moins 3,7 m².K/W. Les performances acoustiques et la réaction au feu du "
         "système proposé sont à justifier par l'entreprise.")]
ATTENDU = {
    "conclusion": "non_comparables_en_l_etat",
    "libelle": "Offres non comparables en l'état : précisions demandées",
    "decision": "a_departager",
    "moins_disant": "Doublages Alpha SARL",
    "questions_par_entreprise_min": 2,
}


def generate(out: Path) -> dict:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    b = Builder(out)
    code, title = LOT
    for i, (name, des, pu) in enumerate(OFFRES):
        b.offer(code, title, i, name, [{"code": "1", "designation": des, "unit": "m2", "quantity": SURFACE, "unit_price": pu}])
    pdf = SimpleDocTemplate(str(out / f"CCTP_Lot{code}.pdf"), pagesize=A4, invariant=1, title=f"CCTP lot {code}")
    el = [Paragraph(f"CCTP – LOT {code} {title.upper()}", h1), Paragraph(FICTIF, red), Spacer(1, 5 * mm)]
    for a, t, txt in CCTP:
        el += [Paragraph(f"<b>{a} {t}</b>", norm), Paragraph(txt, norm), Spacer(1, 3 * mm)]
    pdf.build(el)
    pieces = [{"kind": "devis", "entreprise": d["entreprise"], "siret": d["siret"], "fichier": d["fichier"], "format": d["format"],
               "montant_ht": str(d["declared_ht"])} for d in b.docs]
    m = {"cas": "doublages A / B / C (cahier des charges, § 14)", "lot": {"code": code, "name": title},
         "cctp": {"fichier": f"CCTP_Lot{code}.pdf", "articles": [{"article": a, "titre": t, "texte": x} for a, t, x in CCTP]},
         "pieces": pieces, "attendu": ATTENDU, "avertissement": FICTIF}
    (out / "manifeste.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    return m


if __name__ == "__main__":
    man = generate(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "cas_doublages_abc")
    print(f"{len(man['pieces'])} offres et 1 CCTP écrits.")
