"""Cas « isolation à 65 / 78 / 85 €/m² » du cahier des charges, en pièces FICTIVES importables (recette de la phase 7).

Situation : trois entreprises répondent au lot de plâtrerie et d'isolation d'un même projet.
- Entreprise A : 65 €/m², doublage isolant 100 mm, laine minérale, « fourniture et pose » sans autre précision ;
- Entreprise B : 78 €/m², 120 mm laine de verre λ 0,032, R 3,75, ossature, BA13, pare-vapeur, joints, retours en tableaux ;
- Entreprise C : 85 €/m², 140 mm fibre de bois λ 0,038, ossature, BA13, frein-vapeur, joints, calfeutrement des menuiseries.
Le lot de menuiseries extérieures du même projet a deux offres : l'une compte le calfeutrement par compribande, l'autre
l'exclut. C'est ce qui fait vivre la matrice des interfaces entre les deux lots.

Raisonnement attendu en trois niveaux, à partir des seules pièces :
- niveau 1 : montants, épaisseurs, matériaux, descriptions écrites ; A est le moins-disant ;
- niveau 2 : A ne donne ni R ni λ, ni ossature, ni pare-vapeur, ni joints, ni jonctions avec les menuiseries ; B donne
  R 3,75 ≥ 3,7 ; C donne λ 0,038 et 140 mm, d'où R = 0,140 / 0,038 ≈ 3,68 calculé, à confirmer ;
- niveau 3 : l'économie de A est réelle sur le prix annoncé, mais elle doit être confirmée ; les compléments se
  chiffrent seulement à partir d'une autre offre ; risques et questions à poser.
Synthèse attendue (cahier des charges) : « L'entreprise A présente le prix initial le plus faible. Toutefois, son offre ne
précise pas suffisamment les caractéristiques de l'isolant et le traitement de certaines interfaces. Les offres ne peuvent
donc pas être considérées comme techniquement équivalentes en l'état. [...] Il est recommandé de demander à l'entreprise
une fiche technique détaillée et une confirmation écrite du périmètre de fourniture et de pose avant toute décision. »

Toutes les pièces portent la mention « document fictif » ; aucune donnée réelle d'entreprise n'est utilisée.

    python database/seeds/cas_isolation_65_78_85.py DOSSIER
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

SURFACE = 250
LOTS = [
    {"code": "05", "name": "Plâtrerie, isolation et doublages", "budget": "18000",
     "offres": [
         ("Isolation Alpha SARL", "Doublage isolant 100 mm laine minérale, fourniture et pose", "m2", SURFACE, Decimal("65"), {}),
         ("Bêta Plâtrerie Ouest", "Doublage 120 mm laine de verre lambda 0,032 W/m.K, R 3,75 m².K/W, sur ossature métallique, "
                                  "plaque BA13, pare-vapeur, bandes et joints, retours en tableaux", "m2", SURFACE, Decimal("78"), {}),
         ("Gamma Écomatériaux", "Doublage 140 mm fibre de bois lambda 0,038 W/m.K, ossature métallique, BA13, frein-vapeur, "
                                "traitement des joints, calfeutrement des menuiseries", "m2", SURFACE, Decimal("85"), {}),
     ],
     "cctp": [("5.1", "Doublages isolants des murs de façade",
               "Doublage isolant posé sur ossature métallique, parement en plaque de plâtre BA13, avec pare-vapeur. Résistance "
               "thermique de l'isolant R d'au moins 3,7 m².K/W. Les performances acoustiques et la réaction au feu du système "
               "proposé sont à justifier par l'entreprise.")]},
    {"code": "06", "name": "Menuiseries extérieures", "budget": "12000",
     "offres": [
         ("Delta Menuiseries", "Fenêtre PVC 2 vantaux 120 x 135, pose en applique, calfeutrement par compribande", "u", 18,
          Decimal("640"), {}),
         ("Epsilon Fermetures", "Fenêtre PVC 2 vantaux 120 x 135, pose en applique", "u", 18, Decimal("600"),
          {"exclusions": ["Calfeutrement périphérique des menuiseries non compris."]}),
     ],
     "cctp": [("6.1", "Fenêtres PVC",
               "Fenêtres PVC à deux vantaux, pose en applique intérieure. Le calfeutrement périphérique des menuiseries est à "
               "la charge du présent lot.")]},
]
ATTENDU = {
    "moins_disant": "Isolation Alpha SARL",
    "conclusion": "non_comparables_en_l_etat",
    "synthese": [
        "présente le prix initial le plus faible",
        "ne précise pas suffisamment les caractéristiques de l'isolant",
        "le traitement de certaines interfaces",
        "Les offres ne peuvent donc pas être considérées comme techniquement équivalentes en l'état.",
        "L'économie initiale constatée est intéressante, mais elle doit être confirmée",
        "une fiche technique détaillée et une confirmation écrite du périmètre de fourniture et de pose avant toute décision",
    ],
    "montants": {"Isolation Alpha SARL": 16250, "Bêta Plâtrerie Ouest": 19500, "Gamma Écomatériaux": 21250},
    "r_calcule_gamma": "3,68",
}


class _Builder(Builder):
    """Le générateur du jeu d'essai, avec les exclusions propres à ce cas (le générateur d'origine n'est pas modifié)."""

    extra: dict = {}

    def _plant(self, lot, i, doc, lines):
        doc.update(self.extra.get((lot, i), {}))


def generate(out: Path) -> dict:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    b = _Builder(out)
    pieces, lots = [], []
    for lot in LOTS:
        code, title = lot["code"], lot["name"]
        for i, (name, des, unit, qty, pu, extra) in enumerate(lot["offres"]):
            b.extra = {(code, i): extra}
            b.offer(code, title, i, name, [{"code": "1", "designation": des, "unit": unit, "quantity": qty, "unit_price": pu}])
        f = f"CCTP_Lot{code}.pdf"
        pdf = SimpleDocTemplate(str(out / f), pagesize=A4, invariant=1, title=f"CCTP lot {code}")
        el = [Paragraph(f"CCTP – LOT {code} {title.upper()}", h1), Paragraph(FICTIF, red), Spacer(1, 5 * mm)]
        for a, t, txt in lot["cctp"]:
            el += [Paragraph(f"<b>{a} {t}</b>", norm), Paragraph(txt, norm), Spacer(1, 3 * mm)]
        pdf.build(el)
        lots.append({"code": code, "name": title, "budget": lot["budget"], "cctp": f,
                     "articles": [{"article": a, "titre": t, "texte": x} for a, t, x in lot["cctp"]]})
    for d in b.docs:
        pieces.append({"kind": "devis", "lot": d["lot"], "entreprise": d["entreprise"], "siret": d["siret"], "fichier": d["fichier"],
                       "format": d["format"], "montant_ht": str(d["declared_ht"]), "exclusions": d["exclusions"]})
    m = {"cas": "isolation à 65 / 78 / 85 €/m² (cahier des charges, raisonnement en trois niveaux)", "lots": lots,
         "pieces": pieces, "attendu": ATTENDU, "avertissement": FICTIF}
    (out / "manifeste.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    return m


if __name__ == "__main__":
    man = generate(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "cas_isolation_65_78_85")
    print(f"{len(man['pieces'])} offres et {len(man['lots'])} CCTP écrits.")
