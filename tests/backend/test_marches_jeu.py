"""Jeu de données fictif de l'analyse des marchés (phase 0) : génération, cohérence du manifeste, chargement par l'API.

Le manifeste est la vérité terrain des phases suivantes : chaque anomalie plantée y est localisée. Ce fichier vérifie
qu'il est cohérent, que le jeu est déterministe, et que l'import ACTUEL de la 1.12 lit le jeu sans erreur. La mesure de
lecture est consignée dans tests/reports/jeu_analyse_marches.json (état de référence avant la phase 1).
"""
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "database" / "seeds"))
from charger_jeu_analyse_marches import charger  # noqa: E402
from jeu_analyse_marches import ENTREPRISES, LOTS, generate  # noqa: E402

REPORT = ROOT / "tests" / "reports" / "jeu_analyse_marches.json"


@pytest.fixture(scope="module")
def jeu(tmp_path_factory):
    out = tmp_path_factory.mktemp("jeu_am")
    return out, generate(out)


def test_manifeste_coherent(jeu):
    out, m = jeu
    assert len(m["lots"]) == 11
    assert all(4 <= len(v) <= 5 for v in ENTREPRISES.values())
    for p in m["pieces"]:
        assert (out / p["fichier"]).exists(), p["fichier"]
    devis = [p for p in m["pieces"] if p["kind"] == "devis"]
    assert len(devis) == sum(len(v) for v in ENTREPRISES.values())
    assert {p["format"] for p in devis} == {"pdf", "xlsx", "texte", "scan"}
    # chaque total écrit est cohérent avec ses lignes, sauf là où une anomalie le dit
    planted = {(a["fichier"], a["type"]) for a in m["anomalies"]}
    for p in devis:
        s = sum(Decimal(str(ln["total"])) for ln in p["lines"] if ln.get("total") is not None)
        if (p["fichier"], "somme_lignes_differente") not in planted:
            assert Decimal(str(p["declared_ht"])) == s, p["fichier"]
        ok_tva = Decimal(str(p["declared_tva"])) == (Decimal(str(p["declared_ht"])) / 10).quantize(Decimal("0.01"))
        assert ok_tva or (p["fichier"], "tva_incoherente") in planted, p["fichier"]
    # chaque anomalie désigne une pièce existante (ou une DPGF) et un type connu
    files = {p["fichier"] for p in m["pieces"]}
    assert len(m["anomalies"]) >= 15
    for a in m["anomalies"]:
        assert a["fichier"] in files, a
        assert a["type"] and a["detail"]
    assert {a["type"] for a in m["anomalies"]} >= {
        "erreur_calcul_ligne", "somme_lignes_differente", "tva_incoherente", "omission", "poste_inclus_non_chiffre",
        "unite_differente", "ligne_en_double", "poste_hors_dpgf", "metre_reference_suspect", "quantite_isolee",
        "offre_anormalement_basse", "technique_non_equivalente", "exclusion_reportant_un_cout", "facture_multi_lots",
        "situation_cumul_anterieur_faux", "facture_hors_marche", "facture_en_double"}


def test_offre_anormalement_basse_reelle(jeu):
    """L'offre plantée « anormalement basse » l'est vraiment : plus de 20 % sous la moyenne des autres offres du lot."""
    _, m = jeu
    lot07 = [p for p in m["pieces"] if p["kind"] == "devis" and p["lot"] == "07"]
    low = next(p for p in lot07 if any(a["type"] == "offre_anormalement_basse" and a["fichier"] == p["fichier"] for a in m["anomalies"]))
    others = [Decimal(str(p["declared_ht"])) for p in lot07 if p is not low]
    assert Decimal(str(low["declared_ht"])) < Decimal("0.8") * sum(others) / len(others)


def test_jeu_deterministe(jeu, tmp_path):
    _, m1 = jeu
    m2 = generate(tmp_path)
    strip = lambda m: json.dumps(m, sort_keys=True, default=str)  # noqa: E731
    assert strip(m1) == strip(m2)


def test_chargement_par_api(client, jeu):
    from conftest import new_agency

    out, m = jeu
    a = new_agency(("admin",))
    rep = charger(client, a["admin"], out)
    assert len(rep["lots"]) == 11 and len(rep["dpgf"]) == 11 and rep["cctp"]["05"]["count"] >= 4
    by_file = {p["fichier"]: p for p in m["pieces"]}
    offres = {o["fichier"]: o for o in rep["offres"]}
    autres = {o["fichier"]: o for o in rep["autres"]}
    devis = [p for p in m["pieces"] if p["kind"] == "devis"]
    # chaque devis devient une offre du bon lot (aucune pièce perdue, aucune orientée à tort vers le suivi financier)
    missing = [p["fichier"] for p in devis if p["fichier"] not in offres]
    assert not missing, missing
    for p in devis:
        assert offres[p["fichier"]]["lot_id"] == rep["lots"][p["lot"]], p["fichier"]
    # mesure de lecture : total HT lu = total HT écrit
    mesure = {}
    for fmt in ("pdf", "texte", "xlsx", "scan"):
        files = [p["fichier"] for p in devis if p["format"] == fmt]
        exact = [f for f in files if offres[f]["declared_ht"] is not None
                 and abs(Decimal(str(offres[f]["declared_ht"])) - Decimal(str(by_file[f]["declared_ht"]))) <= Decimal("0.01")]
        lines_ok = [f for f in files if offres[f]["lines"] == len(by_file[f]["lines"])]
        mesure[fmt] = {"devis": len(files), "total_ht_exact": len(exact), "nombre_de_lignes_exact": len(lines_ok),
                       "ecarts": sorted(set(files) - set(exact))}
    kinds = {f: (by_file[f]["kind"], o["doc_kind"], o.get("redirected")) for f, o in autres.items()}
    kinds.update({f: (by_file[f]["kind"], o["doc_kind"], None) for f, o in offres.items() if by_file[f]["kind"] != "devis"})
    REPORT.write_text(json.dumps({"objet": "Lecture du jeu fictif d'analyse des marchés par l'import actuel (avant la phase 1).",
                                  "mesure_devis": mesure, "autres_pieces": kinds,
                                  "remarques": ["Le nombre de lignes peut dépasser celui du manifeste quand une exclusion écrite "
                                                "est enregistrée comme ligne « exclue » : comportement voulu.",
                                                "Les situations restent « à classer » : nature soumise à une personne (phase 4)."]},
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    # état de référence : aucun total HT mal lu, quel que soit le format (y compris les scans, par l'OCR local)
    for fmt, x in mesure.items():
        assert x["total_ht_exact"] == x["devis"], (fmt, x["ecarts"])
    # aucune pièce financière ou contractuelle n'entre dans la comparaison des offres
    from ai.document_analysis.doc_kind import OFFER_KINDS

    for f, (attendu, lu, _) in kinds.items():
        assert lu not in OFFER_KINDS, (f, attendu, lu)
    assert all(kinds[f][1] == "facture" for f in kinds if by_file[f]["kind"] == "facture")
