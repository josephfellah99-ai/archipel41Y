"""Agence de DÉMONSTRATION « grand format » : 20 opérations, 20 comptes, plusieurs centaines de pièces.

Toutes les données sont INVENTÉES : noms, adresses, maîtres d'ouvrage, montants, entreprises. Chaque pièce porte la mention
« DOCUMENT FICTIF – DÉMONSTRATION ARCHIPEL41 » et l'agence est marquée « démonstration » (is_demo) avec le préfixe [DÉMO].

Le jeu est construit UNIQUEMENT par l'API publique de l'application (mêmes contrôles qu'un utilisateur) : il sert à la fois
d'environnement de démonstration et de banc d'essai réaliste (classement, versions, droits, volume).
Ne pas appeler directement : passer par  scripts/demo_agence.py  (qui garantit une base séparée).
"""
from __future__ import annotations

import io
import random
from datetime import date, datetime, timedelta, timezone
from typing import Callable

FICTIF = "DOCUMENT FICTIF – DÉMONSTRATION ARCHIPEL41"
DOMAIN = "agence-demo.archipel41.demo"
AGENCY = "[DÉMO] Atelier Archipel Démonstration"

# ---------------------------------------------------------------------------------------------------- équipe (20 comptes)
# (clé, nom, rôle applicatif, poste, intitulé, options)
PEOPLE = [
    ("direction", "Camille Démo-Durand", "admin", "direction", "Architecte gérante – administratrice générale", {}),
    ("resp1", "Bastien Fictif-Moreau", "manager", "associe", "Responsable d'agence – études", {}),
    ("resp2", "Inès Exemple-Lambert", "manager", "associe", "Responsable d'agence – travaux", {}),
    ("cp1", "Thomas Essai-Girard", "manager", "chef_projet", "Chef de projet", {"assigned_only": True}),
    ("cp2", "Sarah Témoin-Roux", "manager", "chef_projet", "Cheffe de projet", {"assigned_only": True}),
    ("cp3", "Nicolas Modèle-Faure", "manager", "chef_projet", "Chef de projet", {"assigned_only": True}),
    ("cp4", "Julie Maquette-Blanc", "manager", "chef_projet", "Cheffe de projet", {"assigned_only": True}),
    ("arch1", "Léo Croquis-Henry", "member", "architecte", "Architecte", {}),
    ("arch2", "Emma Esquisse-Garnier", "member", "architecte", "Architecte", {}),
    ("arch3", "Hugo Calque-Chevalier", "member", "architecte", "Architecte", {}),
    ("arch4", "Chloé Trame-Muller", "member", "architecte", "Architecte", {}),
    ("arch5", "Lucas Gabarit-Lefèvre", "member", "architecte", "Architecte", {"assigned_only": True}),
    ("arch6", "Manon Épure-Mercier", "member", "architecte", "Architecte", {"assigned_only": True}),
    ("arch7", "Louis Cote-Bonnet", "member", "architecte", "Architecte HMONP", {"assigned_only": True}),
    ("arch8", "Zoé Niveau-Dupont", "member", "architecte", "Architecte stagiaire", {"assigned_only": True}),
    ("tech1", "Paul Trait-Fontaine", "member", "assistant", "Dessinateur-projeteur", {"modules": {"finances": "none", "honoraires": "none"}}),
    ("tech2", "Lina Hachure-Perrin", "member", "assistant", "Dessinatrice BIM", {"modules": {"finances": "none", "honoraires": "none"}}),
    ("tech3", "Adam Gabarit-Robin", "member", "assistant", "Technicien économiste", {"modules": {"honoraires": "none"}}),
    ("ext1", "Bureau Structure-Démo (BET)", "viewer", "externe", "BET structure (externe)", {"assigned_only": True}),
    ("ext2", "Cabinet Thermique-Démo (BET)", "viewer", "externe", "BET fluides (externe)", {"assigned_only": True}),
]

CLIENTS = [
    ("Commune de Démoville", "collectivite"), ("Office Démo Habitat", "promoteur"), ("Métropole Fictive", "collectivite"),
    ("SCI Bureaux Exemple", "entreprise"), ("Fondation Patrimoine Démo", "entreprise"), ("Groupement Hospitalier Fictif", "collectivite"),
    ("Promotion Imaginaire SAS", "promoteur"), ("Région Démonstration", "collectivite"), ("Hôtellerie Fictive SA", "entreprise"),
    ("Laboratoires Exemplaires", "entreprise"), ("M. et Mme Essai", "particulier"), ("Restaurant Le Témoin SARL", "entreprise"),
]
COMPANIES = [
    ("Gros Œuvre Démo BTP", ["gros oeuvre"]), ("Charpente Fictive", ["charpente", "couverture"]), ("Menuiseries Exemple", ["menuiseries"]),
    ("Électricité Imaginaire", ["electricite"]), ("Plomberie Démo CVC", ["plomberie", "cvc"]), ("Peintures Témoin", ["peinture"]),
    ("Paysages Fictifs", ["espaces verts"]), ("Étanchéité Démo", ["etancheite"]),
]

# ---------------------------------------------------------------------------------------------------- 20 opérations
# statut applicatif, phase courante, état des phases (code → statut), situation décrite
# phases : « terminee » sans validation = livrable remis, EN ATTENTE DE VALIDATION de l'agence / du maître d'ouvrage
P = [
    dict(code="DEMO-01", name="Groupe scolaire des Tilleuls", typ="Construction d'un groupe scolaire", city="Démoville", cp="99001",
         client=0, cpk="cp1", team=["arch1", "arch5", "tech1", "ext1"], surface=4200, budget=9_800_000, start="2025-03-03", end="2028-08-31",
         status="consultation", phase="DCE", done=["DIAG", "ESQ", "APS", "APD", "PC", "PRO"], cur={"DCE": 70},
         contraintes="Site occupé (école existante), calendrier scolaire, label E3C1"),
    dict(code="DEMO-02", name="Résidence Les Platanes – réhabilitation", typ="Réhabilitation d'un immeuble de logements", city="Fictiville", cp="99002",
         client=1, cpk="cp2", team=["arch2", "tech2", "ext2"], surface=6100, budget=7_200_000, start="2024-01-15", end="2027-03-31",
         status="chantier", phase="DET", done=["DIAG", "ESQ", "APS", "APD", "PC", "PRO", "DCE", "ACT", "VISA"], cur={"DET": 45},
         contraintes="Logements occupés pendant les travaux, désamiantage"),
    dict(code="DEMO-03", name="Centre culturel du Belvédère", typ="Construction d'un équipement culturel", city="Démoville", cp="99001",
         client=2, cpk="cp3", team=["arch3", "arch6", "tech2"], surface=3500, budget=12_500_000, start="2026-04-01", end="2030-06-30",
         status="etude", phase="APS", done=["DIAG", "ESQ"], cur={"APS": 40}, contraintes="Concours lauréat, acoustique salle 600 places"),
    dict(code="DEMO-04", name="Plateau de bureaux Exemple – aménagement", typ="Aménagement intérieur de bureaux", city="Exempleville", cp="99003",
         client=3, cpk="cp4", team=["arch4", "tech1"], surface=1200, budget=850_000, start="2025-02-01", end="2026-05-30",
         status="archive", phase="AOR", done=["ESQ", "APS", "APD", "PRO", "DCE", "ACT", "VISA", "DET", "AOR"], cur={},
         contraintes="Livré – travaux en site occupé le week-end"),
    dict(code="DEMO-05", name="Hôtel particulier de la Fondation", typ="Réhabilitation d'un bâtiment patrimonial", city="Fictiville", cp="99002",
         client=4, cpk="cp1", team=["arch1", "arch7"], surface=1800, budget=4_300_000, start="2026-10-01", end="2029-12-31",
         status="etude", phase="DIAG", done=[], cur={"DIAG": 30}, contraintes="Monument historique inscrit – études préliminaires, avis ABF"),
    dict(code="DEMO-06", name="Pôle de santé des Collines", typ="Construction d'un établissement de santé", city="Collinville", cp="99004",
         client=5, cpk="cp2", team=["arch2", "arch8", "tech3", "ext2"], surface=8600, budget=21_000_000, start="2025-06-01", end="2029-09-30",
         status="etude", phase="PRO", done=["DIAG", "ESQ", "APS", "PC"], pending=["APD"], cur={"PRO": 20},
         contraintes="APD remis, en attente de validation du maître d'ouvrage ; PRO démarré en parallèle"),
    dict(code="DEMO-07", name="Place du Marché – requalification", typ="Aménagement d'un espace public", city="Démoville", cp="99001",
         client=0, cpk="cp3", team=["arch3"], surface=9500, budget=2_100_000, start="2026-09-15", end="2028-06-30",
         status="etude", phase="FAIS", done=[], cur={"FAIS": 60}, custom=("FAIS", "Étude de faisabilité"),
         contraintes="Faisabilité : concertation des riverains, marché hebdomadaire maintenu"),
    dict(code="DEMO-08", name="Les Jardins d'Essai – 48 logements", typ="Construction d'un ensemble résidentiel", city="Essaiville", cp="99005",
         client=6, cpk="cp4", team=["arch4", "arch5", "tech1"], surface=3900, budget=6_400_000, start="2024-05-01", end="2027-12-31",
         status="suspendu", phase="DET", done=["ESQ", "APS", "APD", "PC", "PRO", "DCE", "ACT", "VISA"], cur={"DET": 30},
         contraintes="Chantier SUSPENDU : défaillance de l'entreprise de gros œuvre, relance de consultation"),
    dict(code="DEMO-09", name="Halle Fictive – reconversion", typ="Transformation d'un bâtiment industriel", city="Exempleville", cp="99003",
         client=7, cpk="cp1", team=["arch1", "arch6", "tech2"], surface=5200, budget=8_900_000, start="2025-11-01", end="2029-03-31",
         status="etude", phase="APD", done=["DIAG", "ESQ", "APS"], cur={"APD": 55}, contraintes="Pollution des sols, structure métallique à conserver"),
    dict(code="DEMO-10", name="Complexe sportif Démo-Arena", typ="Construction d'un équipement sportif", city="Collinville", cp="99004",
         client=2, cpk="cp2", team=["arch2", "tech3", "ext1"], surface=4800, budget=11_200_000, start="2024-09-01", end="2028-09-30",
         status="consultation", phase="ACT", done=["DIAG", "ESQ", "APS", "APD", "PC", "PRO", "DCE"], cur={"ACT": 50},
         contraintes="Analyse des offres en cours, 14 lots séparés"),
    dict(code="DEMO-11", name="École Jules-Exemple – extension", typ="Extension d'une école", city="Essaiville", cp="99005",
         client=0, cpk="cp3", team=["arch3", "arch7", "tech1"], surface=900, budget=1_900_000, start="2025-01-06", end="2027-08-31",
         status="chantier", phase="VISA", done=["ESQ", "APS", "APD", "PC", "PRO", "DCE", "ACT"], cur={"VISA": 60, "DET": 15},
         contraintes="VISA des plans d'exécution et DET démarrée en parallèle, travaux pendant les vacances"),
    dict(code="DEMO-12", name="Tour Témoin – rénovation énergétique", typ="Rénovation énergétique d'un immeuble", city="Fictiville", cp="99002",
         client=1, cpk="cp4", team=["arch4", "arch8", "ext2"], surface=7300, budget=5_600_000, start="2024-03-01", end="2027-06-30",
         status="chantier", phase="DET", done=["DIAG", "APS", "APD", "PRO", "DCE", "ACT", "VISA"], cur={"DET": 65},
         contraintes="Isolation par l'extérieur en site occupé, objectif BBC rénovation"),
    dict(code="DEMO-13", name="Médiathèque de l'Exemple", typ="Construction d'une médiathèque", city="Démoville", cp="99001",
         client=2, cpk="cp1", team=["arch5", "arch6"], surface=2600, budget=6_800_000, start="2026-06-01", end="2030-01-31",
         status="etude", phase="ESQ", done=["DIAG"], cur={"ESQ": 70}, contraintes="Bâtiment bas carbone, bois structure"),
    dict(code="DEMO-14", name="Restaurant Le Témoin", typ="Aménagement d'un restaurant", city="Exempleville", cp="99003",
         client=11, cpk="cp2", team=["arch7", "tech2"], surface=320, budget=420_000, start="2025-09-01", end="2026-12-15",
         status="reception", phase="AOR", done=["ESQ", "APS", "APD", "PRO", "DCE", "ACT", "VISA", "DET"], cur={"AOR": 50},
         contraintes="Réception avec réserves, ERP 5e catégorie, extraction cuisine"),
    dict(code="DEMO-15", name="Hôtel de Région Fictive – réhabilitation", typ="Réhabilitation d'un bâtiment administratif", city="Collinville", cp="99004",
         client=7, cpk="cp3", team=["arch3", "tech3"], surface=11000, budget=18_000_000, start="2024-02-01", end="2028-12-31",
         status="abandonne", phase="APS", done=["DIAG", "ESQ"], cur={"APS": 35},
         contraintes="Opération ABANDONNÉE par le maître d'ouvrage (arbitrage budgétaire) – pièces conservées"),
    dict(code="DEMO-16", name="Hôtel des Voyageurs Fictifs", typ="Construction d'un hôtel", city="Essaiville", cp="99005",
         client=8, cpk="cp4", team=["arch8", "arch1", "tech1"], surface=5600, budget=13_400_000, start="2025-04-01", end="2029-04-30",
         status="etude", phase="PC", done=["ESQ", "APS", "APD"], pending=["PC"], cur={},
         contraintes="Permis de construire déposé, en attente de l'instruction et de la validation du MOA"),
    dict(code="DEMO-17", name="Parc des Essais – aménagement paysager", typ="Aménagement paysager", city="Démoville", cp="99001",
         client=0, cpk="cp1", team=["arch2"], surface=24000, budget=1_350_000, start="2023-10-01", end="2025-11-30",
         status="archive", phase="AOR", done=["ESQ", "APS", "APD", "PRO", "DCE", "ACT", "DET", "AOR"], cur={},
         contraintes="Livré – garantie de parfait achèvement en cours"),
    dict(code="DEMO-18", name="Boutique de l'Exemple – réhabilitation", typ="Réhabilitation d'un commerce", city="Fictiville", cp="99002",
         client=10, cpk="cp2", team=["arch6", "tech2"], surface=260, budget=310_000, start="2025-07-01", end="2027-02-28",
         status="chantier", phase="DET", done=["ESQ", "APS", "APD", "DCE", "ACT", "VISA"], cur={"DET": 35, "PRO": 50},
         contraintes="Travaux de la boutique en cours ; PRO de l'extension (tranche 2) en parallèle"),
    dict(code="DEMO-19", name="Laboratoire Exemplaire – unité R&D", typ="Construction d'un laboratoire", city="Collinville", cp="99004",
         client=9, cpk="cp3", team=["arch3", "arch7", "tech3"], surface=3100, budget=15_700_000, start="2025-12-01", end="2029-06-30",
         status="etude", phase="APD", done=["ESQ", "APS"], pending=["APD"], cur={}, confidential=True,
         contraintes="Opération CONFIDENTIELLE ; salles propres ISO 7, APD en attente de validation"),
    dict(code="DEMO-20", name="Îlot Démo – logements et commerces", typ="Opération mixte logements et commerces", city="Démoville", cp="99001",
         client=6, cpk="cp4", team=["arch4", "arch5", "arch8", "tech1", "tech2", "ext1", "ext2"], surface=14500, budget=26_000_000,
         start="2023-06-01", end="2028-12-31", status="chantier", phase="DET",
         done=["DIAG", "ESQ", "APS", "APD", "PC", "PRO", "ACT", "VISA"], cur={"DET": 55, "DCE": 80}, volume=True,
         contraintes="Tranche 1 en chantier, DCE de la tranche 2 en cours ; très gros volume documentaire"),
]

# ---------------------------------------------------------------------------------------------------- pièces
# (gabarit de nom, format, texte) — {c} code opération, {d} date AAMMJJ, {n} numéro
STUDY = [
    ("{d}_A41_{c}_ADM_Contrat-MOE.pdf", "pdf", "Contrat de maîtrise d'œuvre – mission de base. Honoraires {fee} € HT."),
    ("Programme {c} version client.docx", "docx", "Programme de l'opération. Surfaces utiles et besoins fonctionnels."),
    ("{d}_A41_{c}_CRR_Reunion-MOA-{n}.docx", "docx", "Compte rendu de réunion d'études avec le maître d'ouvrage n°{n}."),
    ("Courrier mairie {c}.pdf", "pdf", "Courrier à la mairie concernant le projet. Correspondance administrative."),
    ("{c} plan masse APS indice A.pdf", "pdf", "Plan masse – APS – indice A."),
    ("{c}_facade_sud_APS_ind_B.pdf", "pdf", "Façade sud – APS indice B."),
    ("{c} coupe AA.dwg", "dwg", ""),
    ("Tableau des surfaces {c}.xlsx", "xlsx", "Tableau des surfaces"),
    ("Etude geotechnique G2 {c}.pdf", "pdf", "Rapport d'étude géotechnique G2 AVP. Sondages et recommandations de fondations."),
    ("Notice architecturale {c}.pdf", "pdf", "Notice architecturale du projet."),
    ("Photo site existant {c}.jpg", "jpg", ""),
    ("Planning general {c}.xlsx", "xlsx", "Planning général des études"),
]
CONSULT = [
    ("CCTP lot 02 gros oeuvre {c}.pdf", "pdf", "Cahier des clauses techniques particulières – Lot 02 Gros œuvre."),
    ("CCAP {c}.pdf", "pdf", "Cahier des clauses administratives particulières. Ordre de priorité des pièces du marché."),
    ("DPGF lot 02 {c}.xlsx", "xlsx", "DPGF – décomposition du prix global et forfaitaire"),
    ("Devis Gros Oeuvre Demo BTP {c}.pdf", "pdf", "Devis entreprise – lot gros œuvre. Total HT {amount} €."),
    ("Rapport analyse des offres {c}.pdf", "pdf", "Rapport d'analyse des offres – lot 02."),
]
WORKS = [
    ("Acte d engagement lot 02 {c}.pdf", "pdf", "Acte d'engagement – marché de travaux lot 02."),
    ("OS n{n} demarrage travaux {c} signe.pdf", "pdf", "Ordre de service n°{n} – démarrage des travaux. Signé."),
    ("Compte rendu de chantier n{n} {c}.pdf", "pdf", "Compte rendu de réunion de chantier n°{n}. Avancement et observations."),
    ("Situation de travaux n{n} lot 02 {c}.pdf", "pdf", "Situation de travaux n°{n} – proposition de paiement."),
    ("Avenant n1 lot 02 {c} signe.pdf", "pdf", "Avenant n°1 au marché du lot 02 – travaux modificatifs. Signé."),
    ("IMG_chantier_{c}_{n}.jpg", "jpg", ""),
    ("PPSPS lot 02 {c}.pdf", "pdf", "PPSPS – plan particulier de sécurité et de protection de la santé."),
    ("Fiche agrement materiaux menuiseries {c}.pdf", "pdf", "Fiche d'agrément – validation des matériaux de menuiseries extérieures."),
    ("Rapport de visite {c} semaine {n}.docx", "docx", "Rapport de visite de chantier."),
    ("Facture honoraires {c} n{n}.pdf", "pdf", "Facture d'honoraires de l'agence n°{n}."),
]
RECEPTION = [
    ("PV de reception {c}.pdf", "pdf", "Procès-verbal de réception des travaux avec réserves."),
    ("Liste des reserves {c}.xlsx", "xlsx", "Levée des réserves – liste"),
    ("DOE lot 02 {c}.pdf", "pdf", "Dossier des ouvrages exécutés – lot 02, notices techniques."),
    ("DGD lot 02 {c}.pdf", "pdf", "Décompte général et définitif – lot 02."),
]
# cas particuliers demandés : noms voisins, mail reçu, pièce incomplète, pièce à plusieurs classements possibles
SPECIAL = [
    ("Re TR Visite de chantier {c}.eml", "eml", "Mail reçu : visite de chantier, envoi des photos et du compte rendu."),
    ("{c} plan masse APS indice A (copie).pdf", "pdf", "Plan masse – APS – indice A."),  # nom voisin
    ("Scan sans titre {c}.pdf", "pdf", ""),  # pièce incomplète : aucun texte
    ("CR chantier et facture situation {c}.pdf", "pdf", "Compte rendu de chantier et situation de travaux n°3."),  # ambigu
    ("Courrier LRAR mise en demeure {c}.pdf", "pdf", "Lettre recommandée avec accusé de réception – mise en demeure."),
]


def _pdf(lines: list[str]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for ln in lines:
        c.drawString(50, y, ln[:110])
        y -= 18
    c.showPage()
    c.save()
    return buf.getvalue()


def _docx(lines: list[str]) -> bytes:
    import docx

    d = docx.Document()
    for ln in lines:
        d.add_paragraph(ln)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _xlsx(title: str, code: str) -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Démo"
    ws.append([FICTIF])
    ws.append([title, code])
    ws.append(["Poste", "Quantité", "Prix unitaire HT", "Total HT"])
    for i in range(1, 9):
        ws.append([f"Poste fictif {i}", i * 3, 100 + i * 7, i * 3 * (100 + i * 7)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _img(fmt: str, seed: int) -> bytes:
    from PIL import Image, ImageDraw

    r = random.Random(seed)
    im = Image.new("RGB", (320, 220), (r.randint(120, 200), r.randint(120, 200), r.randint(110, 180)))
    dr = ImageDraw.Draw(im)
    for _ in range(12):
        x, y = r.randint(0, 300), r.randint(0, 200)
        dr.rectangle([x, y, x + r.randint(10, 60), y + r.randint(10, 40)], outline=(40, 40, 40))
    dr.text((8, 200), "DEMO ARCHIPEL41 - FICTIF", fill=(0, 0, 0))
    buf = io.BytesIO()
    im.save(buf, "JPEG" if fmt == "jpg" else "PNG")
    return buf.getvalue()


def _eml(text: str, code: str) -> bytes:
    return (f"From: conducteur.travaux@{DOMAIN}\r\nTo: agence@{DOMAIN}\r\nSubject: TR: visite de chantier {code}\r\n"
            f"Date: Mon, 30 Nov 2026 09:12:00 +0100\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n{FICTIF}\r\n{text}\r\n").encode()


def make_file(fmt: str, text: str, project: dict, seed: int) -> bytes:
    lines = [FICTIF, f"{project['code']} – {project['name']}", f"Maître d'ouvrage (fictif) : {project['client_name']}", text] if text else [FICTIF]
    if fmt == "pdf":
        return _pdf(lines)
    if fmt == "docx":
        return _docx(lines)
    if fmt == "xlsx":
        return _xlsx(text or "Tableau", project["code"])
    if fmt in ("jpg", "png"):
        return _img(fmt, seed)
    if fmt == "eml":
        return _eml(text, project["code"])
    if fmt == "dwg":  # fichier de TEST : en-tête AutoCAD 2018 suivi de données neutres (non exploitable en DAO)
        return b"AC1032" + b"\x00" * 122 + FICTIF.encode() + bytes(range(256)) * 4
    raise ValueError(fmt)


def pieces_for(p: dict) -> list[tuple[str, str, str]]:
    """Pièces adaptées à l'avancement : une opération en esquisse n'a pas de PV de réception."""
    order = ["DIAG", "FAIS", "ESQ", "APS", "APD", "PC", "PRO", "DCE", "ACT", "VISA", "DET", "AOR"]
    reached = {*p["done"], *p.get("pending", []), *p["cur"].keys(), p["phase"]}
    top = max(order.index(x) for x in reached if x in order)
    out = list(STUDY[: 6 + min(top, 6)])
    if top >= order.index("DCE") or "DCE" in reached:
        out += CONSULT
    if top >= order.index("VISA"):
        out += WORKS
    if top >= order.index("AOR"):
        out += RECEPTION
    if top >= order.index("APS"):
        out += SPECIAL[:3]
    if top >= order.index("DET"):
        out += SPECIAL[3:]
    return out


# ---------------------------------------------------------------------------------------------------- construction
def build(client, password: str, log: Callable[[str], None] = print, volume_docs: int = 300) -> dict:
    """Construit l'agence de démonstration via l'API. `client` : client HTTP (TestClient) déjà relié à une base VIDE."""
    rnd = random.Random(41)
    stats: dict = {"utilisateurs": 0, "operations": 0, "documents": 0, "versions": 0, "classes": 0, "non_classes": 0,
                   "corbeille": 0, "restaures": 0, "taches": 0, "evenements": 0, "invitations": 0, "erreurs": []}

    def ok(r, what):
        if r.status_code >= 400:
            stats["erreurs"].append(f"{what} : HTTP {r.status_code} {r.text[:200]}")
            raise RuntimeError(f"{what} : HTTP {r.status_code} {r.text[:300]}")
        return r.json()

    st = client.get("/api/setup/status").json()
    if not st.get("needs_setup"):
        raise RuntimeError("La base cible n'est pas vide : la démonstration ne s'installe que dans une base neuve.")
    admin_email = f"direction@{DOMAIN}"
    r = ok(client.post("/api/setup", json={"agency_name": AGENCY, "agency_address": "1 rue de la Démonstration, 99001 Démoville",
                                           "admin_email": admin_email, "admin_name": PEOPLE[0][1], "admin_password": password}), "création de l'agence")
    H = {"direction": {"Authorization": f"Bearer {r['token']}"}}
    uid = {"direction": r["user"]["id"]}
    ok(client.put("/api/agency", json={"name": AGENCY, "email": f"contact@{DOMAIN}"}, headers=H["direction"]), "fiche agence")
    stats["utilisateurs"] = 1
    log("agence créée")

    for key, name, role, position, title, opt in PEOPLE[1:]:
        perms = {}
        if opt.get("assigned_only"):
            perms["assigned_only"] = True
        if opt.get("modules"):
            perms["modules"] = opt["modules"]
        u = ok(client.post("/api/users", json={"email": f"{key}@{DOMAIN}", "full_name": name, "role": role, "password": password,
                                               "job_title": title, "position": position, "permissions": perms or None,
                                               "weekly_hours": 35}, headers=H["direction"]), f"compte {key}")
        uid[key] = u["id"]
        stats["utilisateurs"] += 1
    for key, *_ in PEOPLE[1:]:
        t = ok(client.post("/api/auth/login", json={"email": f"{key}@{DOMAIN}", "password": password, "mode": "collaborateur"}), f"connexion {key}")
        H[key] = {"Authorization": f"Bearer {t['token']}"}
    log(f"{stats['utilisateurs']} comptes")

    clients = [ok(client.post("/api/clients", json={"name": f"{n} (fictif)", "kind": k, "city": "Démoville", "postal_code": "99001",
                                                     "email": f"moa{i}@{DOMAIN}"}, headers=H["resp1"]), "client")["id"]
               for i, (n, k) in enumerate(CLIENTS)]
    companies = [ok(client.post("/api/companies", json={"name": f"{n} (fictive)", "specialties": s, "city": "Fictiville", "postal_code": "99002",
                                                        "email": f"entreprise{i}@{DOMAIN}"}, headers=H["resp2"]), "entreprise")["id"]
                 for i, (n, s) in enumerate(COMPANIES)]

    projects = {}
    for i, p in enumerate(P):
        p["client_name"] = f"{CLIENTS[p['client']][0]} (fictif)"
        team = [{"user_id": uid[p["cpk"]], "role": "chef de projet"}] + [{"user_id": uid[k], "role": "équipe"} for k in p["team"]]
        body = {"code": p["code"], "name": f"[DÉMO] {p['name']}", "client_id": clients[p["client"]], "program": p["typ"],
                "description": f"{FICTIF}. Contraintes : {p['contraintes']}.", "address": f"{10 + i} avenue Fictive", "city": p["city"],
                "postal_code": p["cp"], "status": p["status"] if p["status"] not in ("archive", "abandonne", "suspendu") else "etude",
                "team": team, "surface_m2": p["surface"], "budget_initial": p["budget"], "fee_rate": 11.5,
                "start_date": p["start"], "end_date": p["end"], "confidential": bool(p.get("confidential")),
                "latitude": 48.80 + i * 0.01, "longitude": 2.20 + i * 0.012}
        pr = ok(client.post("/api/projects", json=body, headers=H["direction"]), f"opération {p['code']}")
        projects[p["code"]] = pr
        hp = H[p["cpk"]]
        if p.get("custom"):
            ok(client.post(f"/api/projects/{pr['id']}/phases", json={"code": p["custom"][0], "label": p["custom"][1]}, headers=hp), "phase propre")
        phases = ok(client.get(f"/api/projects/{pr['id']}/phases", headers=hp), "phases")["phases"]
        for ph in phases:
            code = ph["code"]
            data = None
            if code in p["done"]:
                data = {"status": "terminee", "progress": 100}
            elif code in p.get("pending", []):
                data = {"status": "terminee", "progress": 100,
                        "notes": "Livrable remis – EN ATTENTE DE VALIDATION du maître d'ouvrage (démonstration)."}
            elif code in p["cur"]:
                data = {"status": "en_cours", "progress": p["cur"][code], "responsible_id": uid[p["cpk"]]}
            if data:
                ok(client.put(f"/api/mission-phases/{ph['id']}", json={**data, "version": ph["version"]}, headers=hp), f"phase {code}")
            if code in p["done"]:  # validation des phases achevées par une personne habilitée
                client.post(f"/api/mission-phases/{ph['id']}/validate", json={}, headers=H["resp1"])
        # statut final (après les phases) : changement tracé par l'historique de l'opération
        cur = ok(client.get(f"/api/projects/{pr['id']}", headers=H["direction"]), "lecture opération")
        upd = {k: cur[k] for k in ("code", "name", "client_id", "program", "description", "address", "city", "postal_code", "team",
                                   "surface_m2", "budget_initial", "fee_rate", "start_date", "end_date", "confidential", "latitude", "longitude")}
        progress = {"etude": 20, "consultation": 45, "chantier": 65, "reception": 92, "archive": 100, "suspendu": 55, "abandonne": 25}[p["status"]]
        upd.update({"status": p["status"], "current_phase": p["phase"], "progress": progress, "version": cur["version"]})
        projects[p["code"]] = ok(client.put(f"/api/projects/{pr['id']}", json=upd, headers=H["direction"]), f"statut {p['code']}")
        stats["operations"] += 1
    log(f"{stats['operations']} opérations")

    # ---- pièces : dépôt par un membre de l'équipe, suggestion acceptée pour une partie seulement
    today = date(2026, 12, 2)
    doc_ids: dict[str, list[dict]] = {}
    for i, p in enumerate(P):
        pid = projects[p["code"]]["id"]
        uploaders = [p["cpk"]] + [k for k in p["team"] if not k.startswith("ext")]
        doc_ids[p["code"]] = []
        for j, (tpl, fmt, text) in enumerate(pieces_for(p)):
            n = (j % 4) + 1
            d = (today - timedelta(days=rnd.randint(1, 600))).strftime("%y%m%d")
            name = tpl.format(c=p["code"], d=d, n=n)
            body = text.format(n=n, fee=f"{int(p['budget'] * 0.115):,}".replace(",", " "), amount=f"{rnd.randint(80, 900) * 1000:,}".replace(",", " "))
            content = make_file(fmt, body, p, seed=i * 100 + j)
            who = uploaders[j % len(uploaders)]
            r = ok(client.post("/api/documents/upload", data={"project_id": pid}, files=[("files", (name, content))], headers=H[who]), f"dépôt {name}")
            doc = r["documents"][0]
            sug = (r["extraction"][0].get("suggestion") or {})
            doc_ids[p["code"]].append({"id": doc["id"], "name": name, "suggestion": sug.get("folder"), "certitude": sug.get("certitude")})
            stats["documents"] += 1
            # 70 % des suggestions « probables » sont acceptées ; le reste reste à classer (situation réaliste)
            if sug.get("folder") and sug.get("certitude") == "Probable" and rnd.random() < 0.7:
                ok(client.put(f"/api/documents/{doc['id']}", json={"folder": sug["folder"], "version": doc["version"]}, headers=H[who]), "classement")
                stats["classes"] += 1
            else:
                stats["non_classes"] += 1
    log(f"{stats['documents']} pièces déposées")

    # ---- versions successives d'un même plan (rien n'est écrasé) et pièce mise à la corbeille puis restaurée
    for code in ("DEMO-02", "DEMO-06", "DEMO-11", "DEMO-20"):
        p = next(x for x in P if x["code"] == code)
        target = next(d for d in doc_ids[code] if "plan masse" in d["name"])
        for k, ind in enumerate(("B", "C")):
            content = make_file("pdf", f"Plan masse – APS – indice {ind}. Modifications suite à la réunion MOA.", p, seed=900 + k)
            ok(client.post(f"/api/documents/{target['id']}/versions", files={"file": (f"{code} plan masse APS indice {ind}.pdf", content)},
                           data={"comment": f"Indice {ind}"}, headers=H[p["cpk"]]), "nouvelle version")
            stats["versions"] += 1
        trash = next(d for d in doc_ids[code] if d["name"].startswith("Photo site") or d["name"].startswith("Tableau des surfaces"))
        ok(client.delete(f"/api/documents/{trash['id']}", headers=H["resp1"]), "corbeille")
        stats["corbeille"] += 1
        if code != "DEMO-20":
            ok(client.post(f"/api/documents/{trash['id']}/restore", headers=H["resp1"]), "restauration")
            stats["restaures"] += 1

    # ---- gros volume : plusieurs centaines de pièces sur l'opération mixte
    if volume_docs:
        p = next(x for x in P if x.get("volume"))
        pid = projects[p["code"]]["id"]
        batch = []
        for k in range(volume_docs):
            kind = k % 5
            nm = [f"{p['code']} plan EXE niveau N{k % 6} lot {k % 14 + 1:02d} indice {chr(65 + k % 4)} ({k}).pdf",
                  f"Compte rendu de chantier n{k} {p['code']}.pdf", f"Fiche agrement produit {k} {p['code']}.pdf",
                  f"Situation de travaux n{k} lot {k % 14 + 1:02d} {p['code']}.pdf", f"IMG_{p['code']}_{k:04d}.jpg"][kind]
            fmt = "jpg" if kind == 4 else "pdf"
            batch.append(("files", (nm, make_file(fmt, f"Pièce de volume n°{k}. {nm}", p, seed=5000 + k))))
            if len(batch) == 25:
                ok(client.post("/api/documents/upload", data={"project_id": pid}, files=batch, headers=H["tech1"]), "dépôt en lot")
                stats["documents"] += len(batch)
                stats["non_classes"] += len(batch)
                batch = []
        if batch:
            ok(client.post("/api/documents/upload", data={"project_id": pid}, files=batch, headers=H["tech1"]), "dépôt en lot")
            stats["documents"] += len(batch)
            stats["non_classes"] += len(batch)
        log(f"volume : {volume_docs} pièces supplémentaires sur {p['code']}")

    # ---- planning, agenda, commentaires, finances de travaux
    for i, p in enumerate(P):
        pid = projects[p["code"]]["id"]
        hp = H[p["cpk"]]
        if p["status"] in ("archive", "abandonne"):
            continue
        start = date.fromisoformat("2026-11-02") + timedelta(days=i)
        prev = None
        for k, (nm, dur) in enumerate([("Mise au point des plans", 10), ("Réunion de validation MOA", 1), ("Remise du livrable", 1)]):
            t = ok(client.post("/api/tasks", json={"project_id": pid, "name": nm, "kind": "etude", "start_date": (start + timedelta(days=k * 12)).isoformat(),
                                                    "duration_days": dur, "milestone": dur == 1 and k == 2, "depends_on": [prev] if prev else [],
                                                    "responsible_id": uid[p["team"][0]] if not p["team"][0].startswith("ext") else uid[p["cpk"]],
                                                    "progress": 100 if k == 0 and i % 3 == 0 else 0}, headers=hp), "tâche")
            prev = t["id"]
            stats["taches"] += 1
        ev_start = datetime(2026, 12, 3 + (i % 20), 9 + i % 6, 0, tzinfo=timezone.utc)
        kind = "reunion_chantier" if p["status"] in ("chantier", "reception", "suspendu") else "rdv_client"
        ok(client.post("/api/events", json={"title": f"{p['code']} – {'réunion de chantier' if kind == 'reunion_chantier' else 'point MOA'}",
                                             "kind": kind, "start": ev_start.isoformat(), "end": (ev_start + timedelta(hours=2)).isoformat(),
                                             "project_id": pid, "location": f"{p['city']} (fictif)",
                                             "participants": [{"user_id": uid[p["cpk"]], "name": ""}]}, headers=hp), "événement")
        stats["evenements"] += 1
        ok(client.post("/api/comments", json={"entity": "projects", "entity_id": pid, "project_id": pid,
                                               "body": f"Point d'attention (démo) : {p['contraintes']}."}, headers=hp), "commentaire")
        if p["status"] in ("chantier", "reception", "suspendu"):
            m = ok(client.post("/api/finance-entries", json={"project_id": pid, "company_id": companies[0], "kind": "marche",
                                                              "label": "Marché lot 02 gros œuvre (fictif)", "entry_date": p["start"],
                                                              "amount_ht": round(p["budget"] * 0.32, 2), "status": "valide"}, headers=H["resp2"]), "marché")
            ok(client.post("/api/finance-entries", json={"project_id": pid, "company_id": companies[0], "kind": "situation", "parent_id": m["id"],
                                                          "label": "Situation n°1 lot 02 (fictive)", "entry_date": "2026-10-31",
                                                          "amount_ht": round(p["budget"] * 0.32 * 0.25, 2), "status": "emis",
                                                          "situation_number": 1, "progress_percent": 25}, headers=H["resp2"]), "situation")
        if p["status"] == "chantier" and i % 2 == 0:
            ok(client.post("/api/incidents", json={"project_id": pid, "date": "2026-11-25", "title": "Infiltration en toiture-terrasse (fictive)",
                                                    "severity": "haute", "status": "ouvert"}, headers=hp), "incident")

    # ---- invités : codes temporaires (maître d'ouvrage, contrôleur technique)
    codes = []
    for code, label in (("DEMO-02", "Maître d'ouvrage Office Démo Habitat"), ("DEMO-12", "Contrôleur technique (fictif)")):
        inv = ok(client.post("/api/invitations", json={"kind": "projet", "label": f"[DÉMO] {label}", "guest_name": label, "valid_days": 14,
                                                        "max_uses": 20, "project_ids": [projects[code]["id"]], "modules": ["fiche", "documents", "planning"],
                                                        "can_download": True, "can_comment": True}, headers=H["direction"]), "invitation")
        codes.append({"operation": code, "invite": label, "code": inv["code"], "expire": inv.get("expires_at")})
        stats["invitations"] += 1
    log("planning, agenda, finances, invitations")
    return {"stats": stats, "projects": {k: v["id"] for k, v in projects.items()}, "users": uid, "headers": H,
            "invitations": codes, "documents": doc_ids, "admin_email": admin_email, "domain": DOMAIN}
