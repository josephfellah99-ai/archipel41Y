"""Jeu de données FICTIF pour l'analyse des marchés (phase 0 du plan d'intervention).

Usage : python database/seeds/jeu_analyse_marches.py DOSSIER

Produit, pour un projet fictif de réhabilitation de 8 logements :
- 11 lots, chacun avec sa DPGF (Excel) ; le CCTP du lot 05 (PDF) ;
- 4 à 5 devis par lot, en PDF natif à tableau, PDF « texte », PDF scanné et Excel ;
- un marché, un avenant et deux situations (lot 02) ; deux factures multi-lots (plomberie + chauffage), dont une
  remise une seconde fois sous forme de scan ;
- manifeste.json : la VÉRITÉ TERRAIN. Chaque pièce y figure avec ses lignes et ses montants tels qu'écrits, et chaque
  anomalie plantée y est décrite (type, lot, entreprise, pièce, page, poste, valeur attendue). Les phases suivantes
  mesurent leur détection sur ce manifeste.

Tout est déterministe : même dossier, mêmes chiffres, même manifeste. Toutes les pièces portent la mention
« DOCUMENT FICTIF ». Les entreprises, SIRET, adresses et personnes sont inventés.
"""
from __future__ import annotations

import json
import random
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FICTIF = "DOCUMENT FICTIF – JEU D'ESSAI ARCHIPEL 41 – ANALYSE DES MARCHÉS"
PROJET = {"code": "DEMO-AM", "name": "Réhabilitation de 8 logements – 12 rue des Tanneurs (fictif)",
          "address": "12 rue des Tanneurs", "city": "Démoville", "moa": "SCI des Tanneurs (fictive)",
          "moe": "Atelier Démo Architectes (fictif)"}
TVA = Decimal("10")  # travaux de rénovation de logements achevés depuis plus de deux ans

# code, intitulé, postes (code, désignation, unité, quantité DPGF, PU estimé HT)
LOTS = [
    ("01", "Démolition – curage", [
        ("1.1", "Installation de chantier et protections", "ft", 1, 2800),
        ("1.2", "Curage complet des logements (cloisons, revêtements, équipements)", "m2", 420, 24),
        ("1.3", "Dépose des menuiseries extérieures existantes", "u", 32, 85),
        ("1.4", "Démolition de cloisons en briques", "m2", 160, 32),
        ("1.5", "Évacuation des gravats en décharge agréée, bordereaux de suivi", "ft", 1, 4200)]),
    ("02", "Gros œuvre – maçonnerie", [
        ("2.1", "Ouvertures en mur porteur y compris linteaux et étaiement", "u", 6, 1850),
        ("2.2", "Reprise en sous-œuvre ponctuelle", "ml", 12, 640),
        ("2.3", "Dallage béton armé ép. 13 cm sur hérisson", "m2", 42, 78),
        ("2.4", "Chape de ravoirage ép. 5 cm", "m2", 380, 26),
        ("2.5", "Rebouchage de trémies et réservations", "u", 24, 95),
        ("2.6", "Enduit de façade sur cour", "m2", 210, 48)]),
    ("03", "Charpente – couverture", [
        ("3.1", "Échafaudage de couverture", "ft", 1, 6800),
        ("3.2", "Dépose et repose d'ardoises naturelles", "m2", 310, 92),
        ("3.3", "Remplacement de chevrons", "ml", 140, 38),
        ("3.4", "Zinguerie : gouttières et descentes", "ml", 86, 64),
        ("3.5", "Fenêtres de toit 78 x 118", "u", 6, 1180)]),
    ("04", "Menuiseries extérieures", [
        ("4.1", "Fenêtre PVC 2 vantaux 115 x 135, Uw 1,3", "u", 24, 920),
        ("4.2", "Porte-fenêtre PVC 2 vantaux 140 x 215", "u", 8, 1460),
        ("4.3", "Porte d'entrée d'immeuble en aluminium", "u", 1, 4850),
        ("4.4", "Volets roulants électriques", "u", 32, 560),
        ("4.5", "Calfeutrement et habillages intérieurs", "u", 32, 140)]),
    ("05", "Plâtrerie – isolation", [
        ("5.1", "Doublage laine minérale 120 mm R 3,7 sur ossature", "m2", 160, 46),
        ("5.2", "Cloisons 72/48 BA13", "m2", 380, 52),
        ("5.3", "Faux plafonds BA13 sur fourrures", "m2", 420, 41),
        ("5.4", "Isolation des combles, laine soufflée 300 mm R 7", "m2", 120, 28),
        ("5.5", "Bandes et joints, finition Q3", "ft", 1, 5200)]),
    ("06", "Menuiseries intérieures", [
        ("6.1", "Blocs-portes isoplanes 83 x 204", "u", 48, 310),
        ("6.2", "Portes palières EI 30, serrure 3 points", "u", 8, 1150),
        ("6.3", "Placards coulissants", "u", 16, 620),
        ("6.4", "Plinthes bois", "ml", 640, 9)]),
    ("07", "Plomberie – sanitaires", [
        ("7.1", "Colonnes EF/EC et nourrices", "ft", 1, 9800),
        ("7.2", "Évacuations PVC EU/EV", "ml", 260, 34),
        ("7.3", "Salles d'eau complètes (receveur, paroi, lavabo, WC)", "u", 8, 2650),
        ("7.4", "Éviers de cuisine et raccordements", "u", 8, 420),
        ("7.5", "Ballons thermodynamiques 200 L", "u", 8, 2350)]),
    ("08", "Chauffage – ventilation", [
        ("8.1", "Radiateurs à eau chaude en acier", "u", 40, 410),
        ("8.2", "Chaudière gaz à condensation collective", "u", 1, 14500),
        ("8.3", "Réseau de distribution en cuivre", "ml", 420, 38),
        ("8.4", "VMC hygroréglable type B", "u", 8, 1350),
        ("8.5", "Mise en service et équilibrage", "ft", 1, 1800)]),
    ("09", "Électricité", [
        ("9.1", "Tableaux de logement et liaisons", "u", 8, 1450),
        ("9.2", "Points lumineux et prises", "u", 420, 58),
        ("9.3", "Éclairage des parties communes LED avec détecteurs", "ft", 1, 4600),
        ("9.4", "Interphonie et contrôle d'accès", "ft", 1, 3900),
        ("9.5", "Attestation de conformité", "ft", 1, 650)]),
    ("10", "Revêtements de sols – faïence", [
        ("10.1", "Ragréage autolissant", "m2", 380, 14),
        ("10.2", "Sol stratifié avec sous-couche acoustique", "m2", 300, 38),
        ("10.3", "Carrelage grès cérame des pièces humides", "m2", 80, 62),
        ("10.4", "Faïence murale des salles d'eau", "m2", 140, 58),
        ("10.5", "Plinthes carrelées", "ml", 120, 14)]),
    ("11", "Peinture", [
        ("11.1", "Préparation des supports et impression", "m2", 1900, 6.5),
        ("11.2", "Peinture des murs, 2 couches velours", "m2", 1500, 11),
        ("11.3", "Peinture des plafonds, 2 couches mat", "m2", 420, 12),
        ("11.4", "Peinture des boiseries", "m2", 180, 18),
        ("11.5", "Nettoyage de fin de chantier", "ft", 1, 1600)]),
]

ENTREPRISES = {
    "01": ["Curage Tanneurs SARL", "Démolition Authion", "Ets Morvan Déconstruction", "Loire Curage Services"],
    "02": ["Bâtisseurs du Val", "Maçonnerie Duval Frères", "SAS Pierre et Liant", "Gros Œuvre Ligérien", "Ets Bertin Maçonnerie"],
    "03": ["Ardoises de l'Authion", "Charpentes Rivière", "Couverture Mauges Toits", "Zinc et Ardoise SARL"],
    "04": ["Menuiseries du Layon", "Fenêtres Saumuroises", "Alu Vitrage Ouest", "Ets Guérin Fermetures"],
    "05": ["Plâtrerie Moreau", "Isolation Confort Anjou", "SARL Cloisons Modernes", "Plaques et Joints 49", "Atelier Staff Ligérien"],
    "06": ["Menuiserie Lebrun", "Agencement Val de Maine", "Portes et Placards SARL", "Ets Royer Bois"],
    "07": ["Plomberie Hamon", "Sanitaires Confort Ouest", "Ets Pichon Plomberie", "Hydro Services Anjou", "Thermo Plomb SAS"],
    "08": ["Thermo Plomb SAS", "Chauffage Delaunay", "Climat Ligérien", "Ets Roussel Énergies"],
    "09": ["Électricité Gaudin", "Courant Fort Anjou", "Ets Lemaire Électricité", "Lumière et Réseaux SARL"],
    "10": ["Sols et Faïences Martineau", "Carrelages du Val", "Revêtements Mauges", "Ets Collin Sols", "Parquets Ligériens"],
    "11": ["Peintures Fontaine", "Décor Anjou Finitions", "Ets Marchand Peinture", "Couleurs du Val SARL"],
}
FORMATS = ["pdf", "xlsx", "pdf", "texte", "pdf"]
SCANS = {("02", 2), ("07", 2), ("10", 1)}  # (lot, rang de l'entreprise) remis sous forme de scan

styles = getSampleStyleSheet()
small = ParagraphStyle("small", parent=styles["Normal"], fontSize=8, leading=10)
norm = ParagraphStyle("norm", parent=styles["Normal"], fontSize=9.5, leading=12)
h1 = ParagraphStyle("h1", parent=styles["Heading1"], fontSize=15, spaceAfter=4)
red = ParagraphStyle("red", parent=small, textColor=colors.red)


def money(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def fr(v) -> str:
    return f"{money(v):,.2f}".replace(",", " ").replace(".", ",")


def qfr(v) -> str:
    return f"{v:g}".replace(".", ",")


def siret(name: str) -> str:
    return "999" + str(abs(hash_txt(name)) % 10 ** 11).zfill(11)


def hash_txt(s: str) -> int:  # stable d'une exécution à l'autre (contrairement à hash())
    h = 0
    for ch in s:
        h = (h * 131 + ord(ch)) % (10 ** 15)
    return h


def company(name: str) -> dict:
    rng = random.Random(name)
    return {"name": name, "siret": siret(name), "address": f"{rng.randint(2, 80)} rue des Artisans, 49{rng.randint(0, 9)}00 Démoville",
            "phone": f"02 41 {rng.randint(10, 99)} {rng.randint(10, 99)} {rng.randint(10, 99)}"}


# --------------------------------------------------------------------------- construction des offres
class Builder:
    def __init__(self, out: Path):
        self.out = out
        self.docs: list[dict] = []
        self.anomalies: list[dict] = []

    def anomaly(self, typ: str, lot: str, doc: dict | None, detail: str, **kw):
        self.anomalies.append({"id": f"ANO-{len(self.anomalies) + 1:02d}", "type": typ, "lot": lot,
                               "entreprise": doc["entreprise"] if doc else None, "fichier": doc["fichier"] if doc else None,
                               "page": kw.pop("page", 1 if doc else None), "detail": detail, **kw})

    def offers(self):
        for code, title, items in LOTS:
            for i, name in enumerate(ENTREPRISES[code]):
                rng = random.Random(f"{code}-{i}")
                factor = rng.uniform(0.92, 1.14)
                lines = []
                for c, des, u, q, pu in items:
                    p = Decimal(str(pu)) * Decimal(str(factor * rng.uniform(0.93, 1.08)))
                    p = p.quantize(Decimal("1") if p >= 100 else Decimal("0.5"), rounding=ROUND_HALF_UP)
                    lines.append({"code": c, "designation": des, "unit": u, "quantity": q, "unit_price": p})
                self.offer(code, title, i, name, lines)

    def offer(self, lot, lot_title, i, name, lines):
        fmt = FORMATS[i]
        doc = {"kind": "devis", "lot": lot, "entreprise": name, "siret": siret(name), "format": fmt,
               "reference": f"D{lot}-{2700 + 37 * i + int(lot)}", "date": f"{5 + i:02d}/01/2027",
               "validite": "3 mois", "delai": f"{4 + i} semaines", "paiement": "30 % à la commande, solde à réception",
               "exclusions": [], "reserves": [], "mentions": ["Assurance décennale : attestation jointe."]}
        doc["fichier"] = f"Devis_Lot{lot}_{_slug(name)}.{'xlsx' if fmt == 'xlsx' else 'pdf'}"
        self._plant(lot, i, doc, lines)
        for ln in lines:
            if ln.get("total") is None and ln["quantity"] is not None and ln["unit_price"] is not None:
                ln["total"] = money(Decimal(str(ln["quantity"])) * ln["unit_price"])
        ht_lines = sum((ln["total"] for ln in lines if ln.get("total") is not None), Decimal("0"))
        doc.setdefault("declared_ht", ht_lines)
        doc.setdefault("declared_tva", money(doc["declared_ht"] * TVA / 100))
        doc["declared_ttc"] = doc["declared_ht"] + doc["declared_tva"]
        doc["lines"] = lines
        doc["sum_lines_ht"] = ht_lines
        if (lot, i) in SCANS:
            doc["format"] = "scan"
            doc["fichier"] = doc["fichier"].replace(".pdf", "_scan.pdf").replace(".xlsx", "_scan.pdf")
        self.write(doc, lot_title)
        self.docs.append(doc)

    def _plant(self, lot, i, doc, lines):
        """Anomalies volontaires : chaque cas est consigné au manifeste avec sa localisation."""
        L = {ln["code"]: ln for ln in lines}
        key = (lot, i)
        if key == ("02", 1):
            ln = L["2.4"]
            ln["total"] = money(Decimal(ln["quantity"]) * ln["unit_price"]) + Decimal("900")
            self.anomaly("erreur_calcul_ligne", lot, doc, "Quantité × PU ≠ montant de la ligne (+900,00 €).", poste="2.4",
                         attendu=str(money(Decimal(ln["quantity"]) * ln["unit_price"])), ecrit=str(ln["total"]))
        if key == ("02", 3):
            L["2.3"]["quantity"] = 24
            self.anomaly("quantite_isolee", lot, doc, "Seule cette entreprise chiffre 24 m² au lieu de 42 m².", poste="2.3",
                         attendu="42", ecrit="24")
        if key == ("05", 0):  # métré de référence faux : toutes les entreprises chiffrent 185 m²
            self.anomaly("metre_reference_suspect", lot, None, "La DPGF indique 160 m² ; toutes les offres chiffrent 185 m².",
                         poste="5.1", fichier="DPGF_Lot05.xlsx", attendu="185", ecrit="160", page=None)
        if lot == "05":
            L["5.1"]["quantity"] = 185
        if key == ("05", 2):
            L["5.1"]["designation"] = "Doublage collé PSE 100 mm R 3,15"
            self.anomaly("technique_non_equivalente", lot, doc,
                         "PSE collé R 3,15 proposé ; le CCTP (art. 5.1) exige une laine minérale sur ossature, R ≥ 3,7, PSE collé non admis.",
                         poste="5.1", attendu="R ≥ 3,7 laine minérale", ecrit="R 3,15 PSE collé")
        if key == ("06", 2):
            doc["declared_ht"] = sum(money(Decimal(ln["quantity"]) * ln["unit_price"]) for ln in lines) - Decimal("1500")
            self.anomaly("somme_lignes_differente", lot, doc, "La somme des lignes dépasse de 1 500,00 € le total HT écrit.",
                         attendu="somme des lignes", ecrit=str(doc["declared_ht"]))
        if key == ("06", 3):
            doc["validite"] = "15 jours"
            doc["mentions"] = []
            self.anomaly("assurance_non_mentionnee", lot, doc, "Aucune mention d'assurance décennale ; validité de 15 jours.")
        if key == ("09", 0):
            ht = sum(money(Decimal(ln["quantity"]) * ln["unit_price"]) for ln in lines)
            doc["declared_tva"] = money(ht * Decimal("0.20"))
            self.anomaly("tva_incoherente", lot, doc, "TVA calculée à 20 % sur des travaux annoncés à 10 %.",
                         attendu=str(money(ht * TVA / 100)), ecrit=str(doc["declared_tva"]))
        if key == ("04", 3):
            lines.remove(L["4.5"])
            self.anomaly("omission", lot, doc, "Poste 4.5 (calfeutrement et habillages) absent du devis.", poste="4.5")
        if key == ("08", 1):
            L["8.5"].update(quantity=None, unit_price=None, total=None, mention="inclus")
            self.anomaly("poste_inclus_non_chiffre", lot, doc, "Mise en service et équilibrage indiqués « inclus », sans prix.", poste="8.5")
        if key == ("10", 2):
            L["10.5"]["unit"] = "m2"
            L["10.5"]["quantity"] = 18
            self.anomaly("unite_differente", lot, doc, "Plinthes chiffrées en m² (18) au lieu de ml (120).", poste="10.5",
                         attendu="ml", ecrit="m2")
        if key == ("11", 3):
            dup = dict(L["11.3"])
            lines.insert(lines.index(L["11.3"]) + 1, dup)
            self.anomaly("ligne_en_double", lot, doc, "Le poste 11.3 (peinture des plafonds) figure deux fois.", poste="11.3")
        if key == ("03", 3):
            lines.append({"code": "3.6", "designation": "Traitement fongicide et insecticide de la charpente", "unit": "m2",
                          "quantity": 310, "unit_price": Decimal("14")})
            self.anomaly("poste_hors_dpgf", lot, doc, "Poste 3.6 (traitement de charpente) absent de la DPGF.", poste="3.6")
        if key == ("07", 4):
            for ln in lines:
                ln["unit_price"] = (ln["unit_price"] * Decimal("0.62")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            self.anomaly("offre_anormalement_basse", lot, doc, "Montant inférieur de plus de 20 % à la moyenne des autres offres.")
        if key == ("01", 1):
            doc["exclusions"] = ["Évacuation des gravats à la charge du maître d'ouvrage."]
            lines.remove(L["1.5"])
            self.anomaly("exclusion_reportant_un_cout", lot, doc,
                         "Évacuation des gravats exclue et reportée sur le maître d'ouvrage ; poste 1.5 absent.", poste="1.5")

    # ------------------------------------------------------------------ écriture des pièces
    def write(self, doc, lot_title):
        path = self.out / doc["fichier"]
        if doc["format"] == "xlsx":
            return self.xlsx(path, doc, lot_title)
        if doc["format"] == "texte":
            return self.text_pdf(path, doc, lot_title)
        target = path.with_name("_src.pdf") if doc["format"] == "scan" else path
        self.table_pdf(target, doc, f"DEVIS N° {doc['reference']}", f"LOT {doc['lot']} {lot_title.upper()}")
        if doc["format"] == "scan":
            scan(target, path)
            target.unlink()

    def head(self, doc, title, objet):
        c = company(doc["entreprise"])
        return [Paragraph(f"<b>{c['name']}</b>", h1),
                Paragraph(f"{c['address']} – Tél. {c['phone']} – SIRET {c['siret']}", small), Paragraph(FICTIF, red),
                Spacer(1, 5 * mm), Paragraph(f"<b>{title}</b> &nbsp;&nbsp; Date : {doc['date']}", norm),
                Paragraph(f"Client : {PROJET['moa']} – Maîtrise d'œuvre : {PROJET['moe']}", norm),
                Paragraph(f"Objet : {PROJET['name']} – {objet}", norm), Spacer(1, 4 * mm)]

    def table_pdf(self, path, doc, title, objet, foot: list[str] | None = None, cols=("N°", "Désignation", "U", "Qté", "PU HT", "Montant HT")):
        pdf = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                                bottomMargin=14 * mm, invariant=1, title=title, author="Archipel 41 – jeu fictif")
        el = self.head(doc, title, objet)
        data = [list(cols)]
        for ln in doc["lines"]:
            if ln.get("mention"):
                data.append([ln["code"], Paragraph(ln["designation"], small), ln["unit"], "", "", ln["mention"]])
            else:
                data.append([ln["code"], Paragraph(ln["designation"], small), ln["unit"], qfr(ln["quantity"]), fr(ln["unit_price"]), fr(ln["total"])])
        t = Table(data, colWidths=[12 * mm, 90 * mm, 10 * mm, 14 * mm, 22 * mm, 26 * mm], repeatRows=1)
        t.setStyle(TableStyle([("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.5), ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8E3D8")), ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                               ("ALIGN", (3, 1), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        el += [t, Spacer(1, 4 * mm)]
        el += [Paragraph(x, norm) for x in (foot or self.totals(doc) + self.conditions(doc))]
        pdf.build(el)

    def totals(self, doc):
        return [f"<b>TOTAL HT : {fr(doc['declared_ht'])} €</b>", f"TVA {qfr(float(TVA))} % : {fr(doc['declared_tva'])} €",
                f"<b>TOTAL TTC : {fr(doc['declared_ttc'])} €</b>"]

    def conditions(self, doc):
        out = [f"Délai d'exécution : {doc['delai']}", f"Validité de l'offre : {doc['validite']}",
               f"Conditions de paiement : {doc['paiement']}"] + doc["mentions"]
        if doc["exclusions"]:
            out += ["<b>Exclusions</b>"] + [f"- {x}" for x in doc["exclusions"]]
        return out

    def text_pdf(self, path, doc, lot_title):
        from reportlab.pdfgen import canvas

        c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
        co = company(doc["entreprise"])
        y = 285 * mm
        c.setFont("Helvetica-Bold", 14)
        c.drawString(18 * mm, y, co["name"])
        y -= 6 * mm
        c.setFont("Helvetica", 8.5)
        c.drawString(18 * mm, y, f"{co['address']} - SIRET {co['siret']}")
        y -= 5 * mm
        c.setFillColor(colors.red)
        c.drawString(18 * mm, y, FICTIF)
        c.setFillColor(colors.black)
        body = [f"##DEVIS N° {doc['reference']} du {doc['date']}", f"Objet : {PROJET['name']} - LOT {doc['lot']} {lot_title}", ""]
        for ln in doc["lines"]:
            if ln.get("mention"):
                body.append(f"{ln['code']} {ln['designation']}\t{ln['unit']}\t{ln['mention']}")
            else:
                body.append(f"{ln['code']} {ln['designation']}\t{ln['unit']}\t{qfr(ln['quantity'])}\t{fr(ln['unit_price'])}\t{fr(ln['total'])}")
        body += ["", f"Total HT : {fr(doc['declared_ht'])} EUR", f"TVA 10 % : {fr(doc['declared_tva'])} EUR",
                 f"Total TTC : {fr(doc['declared_ttc'])} EUR"] + [x.replace("<b>", "").replace("</b>", "") for x in self.conditions(doc)]
        y -= 9 * mm
        for ln in body:
            if ln.startswith("##"):
                c.setFont("Helvetica-Bold", 9.5)
                c.drawString(18 * mm, y, ln[2:])
            elif "\t" in ln:
                c.setFont("Helvetica", 8.8)
                parts = ln.split("\t")
                c.drawString(18 * mm, y, parts[0])
                for x, p in zip((137, 152, 172, 192), parts[1:]):
                    c.drawRightString(x * mm, y, p)
            else:
                c.setFont("Helvetica", 8.8)
                c.drawString(18 * mm, y, ln)
            y -= 5.2 * mm
        c.save()

    def xlsx(self, path, doc, lot_title):
        import openpyxl

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = f"Devis lot {doc['lot']}"
        ws.append([f"{doc['entreprise']} – SIRET {doc['siret']} – {FICTIF}"])
        ws.append([f"Devis n° {doc['reference']} du {doc['date']} – Lot {doc['lot']} {lot_title}"])
        ws.append([])
        ws.append(["Réf", "Désignation", "Unité", "Quantité", "Prix unitaire HT", "Total HT", "TVA"])
        for ln in doc["lines"]:
            if ln.get("mention"):
                ws.append([ln["code"], ln["designation"], ln["unit"], None, None, ln["mention"], "10%"])
            else:
                ws.append([ln["code"], ln["designation"], ln["unit"], ln["quantity"], float(ln["unit_price"]), float(ln["total"]), "10%"])
        ws.append([])
        ws.append(["", "Total HT", "", "", "", float(doc["declared_ht"])])
        ws.append(["", "TVA 10 %", "", "", "", float(doc["declared_tva"])])
        ws.append(["", "Total TTC", "", "", "", float(doc["declared_ttc"])])
        for x in self.conditions(doc):
            ws.append(["", x.replace("<b>", "").replace("</b>", "")])
        _fix_xlsx_dates(wb)
        wb.save(path)

    # ------------------------------------------------------------------ pièces de référence
    def references(self):
        import openpyxl

        for code, title, items in LOTS:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = f"DPGF Lot {code}"
            ws.append([FICTIF])
            ws.append([f"DPGF – LOT {code} {title.upper()} – {PROJET['name']}"])
            ws.append([])
            ws.append(["N°", "Désignation", "Unité", "Quantité", "PU HT estimé", "Montant HT", "Réf. CCTP"])
            for c, des, u, q, pu in items:
                ws.append([c, des, u, q, pu, q * pu, f"CCTP art. {c}"])
            _fix_xlsx_dates(wb)
            wb.save(self.out / f"DPGF_Lot{code}.xlsx")
            self.docs.append({"kind": "dpgf", "lot": code, "fichier": f"DPGF_Lot{code}.xlsx", "format": "xlsx",
                              "lines": [{"code": c, "designation": d, "unit": u, "quantity": q, "estimated_unit_price": pu}
                                        for c, d, u, q, pu in items],
                              "estimation_ht": sum(Decimal(str(q)) * Decimal(str(pu)) for _, _, _, q, pu in items)})
        # CCTP du lot 05 (prescriptions de l'exemple « doublages » du cahier des charges)
        pdf = SimpleDocTemplate(str(self.out / "CCTP_Lot05.pdf"), pagesize=A4, invariant=1, title="CCTP lot 05")
        arts = [("5.1", "Doublages des murs extérieurs", "Doublage en laine minérale de 120 mm, résistance thermique R d'au moins 3,7 m².K/W, "
                 "posé sur ossature métallique avec pare-vapeur. Les isolants PSE collés ne sont pas admis."),
                ("5.2", "Cloisons de distribution", "Cloisons de type 72/48, plaques BA13, ossature métallique."),
                ("5.3", "Faux plafonds", "Plaques BA13 sur fourrures."),
                ("5.4", "Isolation des combles perdus", "Laine soufflée de 300 mm, résistance thermique R d'au moins 7 m².K/W."),
                ("5.5", "Traitement des joints", "Bandes et joints, niveau de finition Q3.")]
        el = [Paragraph("CCTP – LOT 05 PLÂTRERIE – ISOLATION", h1), Paragraph(FICTIF, red), Spacer(1, 5 * mm)]
        for a, t, b in arts:
            el += [Paragraph(f"<b>{a} {t}</b>", norm), Paragraph(b, norm), Spacer(1, 3 * mm)]
        pdf.build(el)
        self.docs.append({"kind": "cctp", "lot": "05", "fichier": "CCTP_Lot05.pdf", "format": "pdf",
                          "articles": [{"article": a, "titre": t, "texte": b} for a, t, b in arts]})

    # ------------------------------------------------------------------ marché, avenant, situations, factures
    def contract_chain(self):
        lot = "02"
        offer = next(d for d in self.docs if d["kind"] == "devis" and d["lot"] == lot and d["entreprise"] == ENTREPRISES[lot][0])
        base = {"lot": lot, "entreprise": offer["entreprise"], "siret": offer["siret"], "exclusions": [], "mentions": [],
                "delai": offer["delai"], "validite": "—", "paiement": "Situations mensuelles, paiement à 30 jours"}

        def piece(kind, fichier, title, lines, date, extra=None, **kw):
            d = {**base, "kind": kind, "fichier": fichier, "format": "pdf", "date": date, "lines": lines, **kw}
            for ln in lines:
                ln.setdefault("total", money(Decimal(str(ln["quantity"])) * Decimal(str(ln["unit_price"]))))
            d.setdefault("declared_ht", sum((ln["total"] for ln in lines), Decimal("0")))
            d["declared_tva"] = money(d["declared_ht"] * TVA / 100)
            d["declared_ttc"] = d["declared_ht"] + d["declared_tva"]
            foot = self.totals(d) + (extra or [])
            self.table_pdf(self.out / fichier, d, title, f"LOT {lot} GROS ŒUVRE", foot)
            self.docs.append(d)
            return d

        marche = piece("marche", "Marche_Lot02.pdf", "MARCHÉ DE TRAVAUX – ACTE D'ENGAGEMENT N° M-2027-02",
                       [dict(ln) for ln in offer["lines"]], "01/02/2027", reference="M-2027-02",
                       extra=["Retenue de garantie : 5 %.", "Prix fermes et non révisables.", f"Offre de référence : devis {offer['reference']}."])
        av = piece("avenant", "Avenant1_Lot02.pdf", "AVENANT N° 1 AU MARCHÉ M-2027-02",
                   [{"code": "2.7", "designation": "Création d'une ouverture supplémentaire en mur porteur", "unit": "u", "quantity": 1,
                     "unit_price": Decimal("1950")}], "15/03/2027", reference="AV1-M-2027-02",
                   extra=["Objet : travaux supplémentaires demandés par le maître d'ouvrage."])
        total_marche = marche["declared_ht"] + av["declared_ht"]
        s1_ht = money(total_marche * Decimal("0.35"))
        s2_cumul = money(total_marche * Decimal("0.70"))
        piece("situation", "Situation1_Lot02.pdf", "SITUATION DE TRAVAUX N° 1",
              [{"code": "S1", "designation": "Avancement cumulé 35 % du marché et de l'avenant n° 1", "unit": "ft", "quantity": 1,
                "unit_price": s1_ht}], "31/03/2027", reference="SIT1-M-2027-02",
              extra=[f"Montant cumulé : {fr(s1_ht)} € HT", "Cumul antérieur : 0,00 € HT", f"Montant de la situation : {fr(s1_ht)} € HT"])
        faux_anterieur = s1_ht - Decimal("2000")
        s2 = piece("situation", "Situation2_Lot02.pdf", "SITUATION DE TRAVAUX N° 2",
                   [{"code": "S2", "designation": "Avancement cumulé 70 % du marché et de l'avenant n° 1", "unit": "ft", "quantity": 1,
                     "unit_price": s2_cumul - faux_anterieur}], "30/04/2027", reference="SIT2-M-2027-02",
                   extra=[f"Montant cumulé : {fr(s2_cumul)} € HT", f"Cumul antérieur : {fr(faux_anterieur)} € HT",
                          f"Montant de la situation : {fr(s2_cumul - faux_anterieur)} € HT"])
        self.anomaly("situation_cumul_anterieur_faux", lot, s2, "Le cumul antérieur repris (situation 1) est minoré de 2 000,00 € HT.",
                     attendu=str(s1_ht), ecrit=str(faux_anterieur))
        hors = piece("facture", "Facture_Lot02_F-2027-031.pdf", "FACTURE N° F-2027-031",
                     [{"code": "1", "designation": "Reprise de seuil de porte d'entrée", "unit": "ft", "quantity": 1,
                       "unit_price": Decimal("1240")}], "10/05/2027", reference="F-2027-031",
                     extra=["Net à payer à réception.", "Pénalités de retard : 3 fois le taux d'intérêt légal."])
        self.anomaly("facture_hors_marche", lot, hors,
                     "Prestation facturée absente du marché et de l'avenant : à examiner (ordre de service ou accord écrit à rechercher).")
        # facture multi-lots : plomberie (lot 07) et chauffage (lot 08), même entreprise
        tp = "Thermo Plomb SAS"
        multi = {**base, "lot": None, "entreprise": tp, "siret": siret(tp)}
        lines = [{"code": "1", "designation": "Salles d'eau complètes – 2 logements", "unit": "u", "quantity": 2, "unit_price": Decimal("2480"), "lot_attendu": "07"},
                 {"code": "2", "designation": "Évacuations PVC EU/EV", "unit": "ml", "quantity": 60, "unit_price": Decimal("33"), "lot_attendu": "07"},
                 {"code": "3", "designation": "Radiateurs à eau chaude en acier", "unit": "u", "quantity": 10, "unit_price": Decimal("398"), "lot_attendu": "08"},
                 {"code": "4", "designation": "Réseau de distribution en cuivre", "unit": "ml", "quantity": 90, "unit_price": Decimal("37"), "lot_attendu": "08"}]
        for ln in lines:
            ln["total"] = money(Decimal(ln["quantity"]) * ln["unit_price"])
        d = {**multi, "kind": "facture", "fichier": "Facture_ThermoPlomb_F-2027-014.pdf", "format": "pdf", "date": "20/04/2027",
             "reference": "F-2027-014", "lines": lines, "declared_ht": sum(ln["total"] for ln in lines)}
        d["declared_tva"] = money(d["declared_ht"] * TVA / 100)
        d["declared_ttc"] = d["declared_ht"] + d["declared_tva"]
        foot = self.totals(d) + ["Net à payer : " + fr(d["declared_ttc"]) + " €", "Date d'échéance : 20/05/2027"]
        self.table_pdf(self.out / d["fichier"], d, "FACTURE N° F-2027-014", "LOTS 07 PLOMBERIE ET 08 CHAUFFAGE", foot)
        self.docs.append(d)
        self.anomaly("facture_multi_lots", "07+08", d, "Une seule facture couvre deux lots : lignes 1-2 → lot 07, lignes 3-4 → lot 08.",
                     repartition={"07": str(lines[0]["total"] + lines[1]["total"]), "08": str(lines[2]["total"] + lines[3]["total"])})
        dup = {**d, "fichier": "Facture_ThermoPlomb_F-2027-014_scan.pdf", "format": "scan"}
        scan(self.out / d["fichier"], self.out / dup["fichier"])
        self.docs.append(dup)
        self.anomaly("facture_en_double", "07+08", dup, "Même facture (n° F-2027-014, même montant) remise une seconde fois en scan.",
                     doublon_de=d["fichier"])

    def tce(self):
        """Devis « tous corps d'état » d'une entreprise générale (phase 2) : SES propres libellés, sans chapitre ni lot déclaré.
        Chaque ligne porte le classement attendu : un code de lot, ou « commune », « ambigue », « sans_lot », « non_reconnue »."""
        name = "Entreprise Générale Tanneurs Bâtiment"
        doc = {"kind": "devis_tce", "lot": None, "entreprise": name, "siret": siret(name), "format": "pdf",
               "reference": "TCE-2027-008", "date": "18/01/2027", "validite": "2 mois", "delai": "5 mois",
               "paiement": "Situations mensuelles à 30 jours", "exclusions": [], "reserves": [],
               "mentions": ["Assurance décennale : attestation jointe."], "fichier": "Devis_TCE_EntrepriseGenerale.pdf"}
        rows = [  # code, désignation, unité, quantité, PU, attendu
            ("A.01", "Installation de chantier, clôture et base vie", "ft", 1, 6200, "commune"),
            ("A.02", "Protection des sols et des ouvrages conservés pendant travaux", "ft", 1, 2400, "commune"),
            ("A.03", "Évacuation des gravats en benne, tri sélectif", "ft", 1, 5100, "commune"),
            ("B.01", "Dépose soignée des cloisons existantes en carreaux de plâtre", "m2", 150, 30, "01"),
            ("B.02", "Arrachage des revêtements de sols collés", "m2", 400, 9, "01"),
            ("C.01", "Percement en mur porteur avec pose d'un linteau béton", "u", 6, 1900, "02"),
            ("C.02", "Chape ciment de ravoirage, épaisseur 50 mm", "m2", 380, 25, "02"),
            ("C.03", "Dalle béton armé sur hérisson, ép. 12 cm, béton C25/30", "m2", 42, 80, "02"),
            ("C.04", "Enduit monocouche sur façade arrière", "m2", 210, 46, "02"),
            ("D.01", "Révision de la couverture ardoise, remplacement des ardoises cassées", "m2", 310, 88, "03"),
            ("D.02", "Chéneaux et descentes en zinc", "ml", 86, 61, "03"),
            ("D.03", "Changement de chevrons abîmés", "ml", 140, 36, "03"),
            ("D.04", "Châssis de toit 78 x 118 avec raccord d'étanchéité", "u", 6, 1150, "03"),
            ("E.01", "Menuiserie PVC double vitrage 2 vantaux, Uw 1,3", "u", 24, 900, "04"),
            ("E.02", "Volet roulant motorisé en aluminium", "u", 32, 540, "04"),
            ("E.03", "Bloc-porte d'entrée de hall en aluminium", "u", 1, 4700, "04"),
            ("E.04", "Habillage et calfeutrement des menuiseries neuves", "u", 32, 130, "04"),
            ("F.01", "Cloison de distribution en plaques de plâtre 72/48", "m2", 380, 50, "05"),
            ("F.02", "Contre-cloison isolante laine de verre 120 mm", "m2", 160, 44, "05"),
            ("F.03", "Plafond suspendu en plaques sur ossature métallique", "m2", 420, 40, "05"),
            ("F.04", "Laine soufflée en combles perdus, 300 mm", "m2", 120, 27, "05"),
            ("F.05", "Traitement des joints entre plaques, finition soignée", "ft", 1, 5000, "05"),
            ("G.01", "Porte de distribution isoplane 83 x 204", "u", 48, 300, "06"),
            ("G.02", "Placard à portes coulissantes", "u", 16, 600, "06"),
            ("G.03", "Plinthes en sapin à peindre", "ml", 640, 8.5, "06"),
            ("H.01", "Ensemble WC suspendu avec bâti-support", "u", 8, 690, "07"),
            ("H.02", "Receveur extra-plat et paroi de douche", "u", 8, 980, "07"),
            ("H.03", "Chauffe-eau thermodynamique 200 litres", "u", 8, 2300, "07"),
            ("H.04", "Alimentations EF/EC en multicouche", "ft", 1, 9500, "07"),
            ("H.05", "Évier inox et raccordements", "u", 8, 410, "07"),
            ("J.01", "Radiateur acier à panneaux, robinet thermostatique", "u", 40, 400, "08"),
            ("J.02", "Chaudière à condensation gaz, collective", "u", 1, 14200, "08"),
            ("J.03", "Ventilation hygro B : bouches et caisson", "u", 8, 1300, "08"),
            ("J.04", "Tuyauterie cuivre de distribution chauffage", "ml", 420, 37, "08"),
            ("J.05", "Réseau de distribution en cuivre, parties communes", "ml", 60, 37, "ambigue"),
            ("K.01", "Tableau électrique de logement avec disjoncteurs", "u", 8, 1400, "09"),
            ("K.02", "Prises de courant 16 A encastrées", "u", 240, 52, "09"),
            ("K.03", "Luminaires LED à détection, parties communes", "ft", 1, 4400, "09"),
            ("K.04", "Visiophone et contrôle d'accès du hall", "ft", 1, 3800, "09"),
            ("L.01", "Carrelage grès cérame 30 x 60 des pièces humides", "m2", 80, 60, "10"),
            ("L.02", "Faïence murale 20 x 40 des salles d'eau", "m2", 140, 56, "10"),
            ("L.03", "Revêtement stratifié avec sous-couche acoustique", "m2", 300, 37, "10"),
            ("L.04", "Plinthes carrelées assorties", "ml", 120, 13, "10"),
            ("M.01", "Mise en peinture des murs, finition velours", "m2", 1500, 10.5, "11"),
            ("M.02", "Peinture des plafonds, mat, 2 couches", "m2", 420, 11.5, "11"),
            ("M.03", "Lessivage, rebouchage et ponçage des supports", "m2", 1900, 6, "11"),
            ("M.04", "Laque sur portes et huisseries", "m2", 180, 17, "11"),
            ("N.01", "Fourniture et plantation d'arbres tiges", "u", 4, 380, "sans_lot"),
            ("N.02", "Arrosage automatique des jardinières", "ft", 1, 1900, "sans_lot"),
            ("N.03", "Sujétions diverses d'exécution", "ft", 1, 2500, "non_reconnue"),
            ("N.04", "Nettoyage de fin de chantier, toutes zones", "ft", 1, 1700, "commune"),
        ]
        doc["lines"] = [{"code": c, "designation": d, "unit": u, "quantity": q, "unit_price": Decimal(str(pu)),
                         "total": money(Decimal(str(q)) * Decimal(str(pu))), "attendu": att} for c, d, u, q, pu, att in rows]
        doc["declared_ht"] = sum((ln["total"] for ln in doc["lines"]), Decimal("0"))
        doc["declared_tva"] = money(doc["declared_ht"] * TVA / 100)
        doc["declared_ttc"] = doc["declared_ht"] + doc["declared_tva"]
        self.table_pdf(self.out / doc["fichier"], doc, f"DEVIS N° {doc['reference']}", "TOUS CORPS D'ÉTAT")
        return doc

    def build(self):
        self.out.mkdir(parents=True, exist_ok=True)
        self.references()
        self.offers()
        self.contract_chain()
        manifest = {"objet": "Vérité terrain du jeu fictif d'analyse des marchés (phase 0).", "fictif": True, "projet": PROJET,
                    "tva": str(TVA), "lots": [{"code": c, "name": t} for c, t, _ in LOTS],
                    "entreprises": {c: [company(n) for n in ns] for c, ns in ENTREPRISES.items()},
                    "pieces": self.docs, "anomalies": self.anomalies,
                    # phase 2 : devis tous corps d'état, hors des pièces de la phase 0 (que le chargeur de la phase 0 importe)
                    "devis_tce": self.tce()}
        (self.out / "manifeste.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        return manifest


def _slug(s: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return "".join(ch for ch in s.title() if ch.isalnum())


def _fix_xlsx_dates(wb):
    from datetime import datetime

    wb.properties.created = wb.properties.modified = datetime(2027, 1, 1)


def scan(src: Path, dst: Path) -> None:
    """Simule un scan : rendu à 200 dpi, niveaux de gris, léger angle et léger flou, réenregistré en PDF image."""
    import pypdfium2 as pdfium
    from PIL import ImageFilter

    pdf = pdfium.PdfDocument(str(src))
    imgs = []
    for i in range(len(pdf)):
        img = pdf[i].render(scale=200 / 72).to_pil().convert("L").rotate(0.6, expand=True, fillcolor=255)
        imgs.append(img.filter(ImageFilter.GaussianBlur(0.6)).convert("RGB"))
    pdf.close()
    imgs[0].save(dst, "PDF", resolution=200, save_all=True, append_images=imgs[1:])


def generate(out: Path) -> dict:
    return Builder(Path(out)).build()


if __name__ == "__main__":
    m = generate(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "jeu_analyse_marches")
    print(f"{len(m['pieces'])} pièces, {len(m['anomalies'])} anomalies plantées.")
