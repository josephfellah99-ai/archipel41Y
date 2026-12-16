"""Génère les PDF de documentation dans docs/ :  .venv/bin/python docs/sources/build_docs.py [NOM.pdf ...]"""
import subprocess
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import architecture  # noqa: E402
import doc_technique  # noqa: E402
import guide_hebergement  # noqa: E402
import rapport111  # noqa: E402
import etat_application  # noqa: E402
import propositions111  # noqa: E402
import guide_installation  # noqa: E402
import guide_utilisation  # noqa: E402

VERSION = "1.12.0"
DATE = date.today().strftime("%d/%m/%Y")
OUT = HERE.parent
TARGETS = [(guide_installation, "GUIDE_INSTALLATION_ARCHIPEL41.pdf", "Guide d'installation", "Installer · Démarrer · Sauvegarder · Mettre à jour"),
           (guide_utilisation, "GUIDE_UTILISATION_ARCHIPEL41.pdf", "Guide utilisateur", "Organiser · Classer · Coordonner · Piloter"),
           (doc_technique, "DOCUMENTATION_TECHNIQUE.pdf", "Documentation technique", "Architecture · Données · Sécurité · Tests"),
           (guide_hebergement, "GUIDE_HEBERGEMENT_ET_TEST_ARCHIPEL41.pdf", "Hébergement et test", "Héberger · Sécuriser · Tester"),
           (rapport111, "RAPPORT_SECURITE_ARCHIPEL41_1.11.pdf", "Rapport sécurité 1.11", "Vérifier · Corriger · Prouver"),
           (etat_application, "ETAT_ARCHIPEL41_1.11.pdf", "État de l'application 1.11", "Comprendre · Situer · Décider"),
           (propositions111, "PROPOSITIONS_ARCHIPEL41_1.11.pdf", "Problèmes et propositions 1.11", "Simplifier · Accélérer · Faciliter"),
           (architecture, "ARCHITECTURE_ET_FONCTIONNEMENT_ARCHIPEL41.pdf", "Architecture et fonctionnement", "Structurer · Relier · Accéder")]
# Les rapports des versions précédentes (1.3, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10) sont FIGÉS tels que livrés : ils ne sont plus régénérés, car ils liraient
# les résultats de tests de la version courante (tests/reports). Leurs sources restent dans ce dossier pour mémoire.

ONLY = set(sys.argv[1:])  # facultatif : noms de PDF à régénérer
for module, pdf, short, tagline in TARGETS:
    if ONLY and pdf not in ONLY:
        continue
    doc = module.build()
    doc.short, doc.tagline = short, tagline
    html_path = HERE / (Path(pdf).stem + ".html")
    html_path.write_text(doc.html(VERSION, DATE), encoding="utf-8")
    subprocess.run(["node", str(HERE / "render_pdf.cjs"), str(html_path), str(OUT / pdf), short], check=True)
