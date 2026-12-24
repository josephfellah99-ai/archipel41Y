"""Rapports de l'analyse des marchés (phase 6) : ce qui demande la base et les fichiers.

`dossier` rassemble, pour un projet, ce que les phases précédentes ont établi : les lots et leur dernier comparatif
(phase 3), les offres, les documents analysés, les observations non rejetées avec leur source (phase 5) et les
annexes. `construire` en tire les blocs d'un rapport (ai/analysis/rapports.py) ; services/exports.py les rend en PDF,
Excel ou Word à la charte commune.

Annexes : chaque observation dont la position est connue est illustrée par un extrait de sa page, rendu à partir de la
version citée du fichier, avec ses annotations (surlignage, cadre, flèche) et sa référence dessinées sur une COPIE de
l'image. Le fichier original n'est jamais modifié. Graphique : barres empilées par lot, plancher plein et part à
ajouter pour atteindre le budget probable hachurée.
"""
from __future__ import annotations

import io
from datetime import date

from sqlalchemy.orm import Session

from ai.analysis import rapports as R
from ai.analysis import tracabilite as T

from ..models import (Agency, AnalysisObservation, Client, Comparison, Document, DocumentAnnotation, DocumentVersion,
                      FinancePiece, Lot, MarketScenario, Project, Quote, User)
from . import storage
from .tracabilite import _company, _ligne

KINDS = {"analyse_generale": "Rapport général d'analyse des offres", "analyse_lot": "Rapport d'analyse du lot",
         "technique_lot": "Rapport technique du lot", "synthese_moa": "Synthèse pour le maître d'ouvrage",
         "courriers": "Courriers de questions aux entreprises"}
LECTURE = {"ok": "Texte natif", "ocr": "Reconnaissance de caractères (OCR)", "vide": "Aucun texte lu", "non_supporte": "Format non lu",
           "erreur": "Erreur de lecture", "en_attente": "En attente de lecture"}
NATURE_PIECE = {"facture": "Facture", "situation": "Situation de travaux", "acompte": "Demande d'acompte", "decompte": "Décompte",
                "avoir": "Avoir", "avenant": "Avenant", "travaux_supp": "Travaux supplémentaires", "marche": "Marché",
                "bon_commande": "Bon de commande"}


# --------------------------------------------------------------------------- dossier
def _version(db: Session, doc_id: str | None) -> tuple[Document | None, int | None]:
    doc = db.get(Document, doc_id) if doc_id else None
    if doc is None or doc.deleted:
        return None, None
    return doc, doc.current_version


def dossier(db: Session, user: User, project: Project, *, annexes: bool = True) -> dict:
    agency = db.get(Agency, user.agency_id)
    client = db.get(Client, project.client_id) if project.client_id else None
    lots = db.query(Lot).filter(Lot.project_id == project.id, Lot.deleted.is_(False)).all()
    lots.sort(key=lambda x: x.code or "")
    latest: dict[str, Comparison] = {}
    for c in db.query(Comparison).filter(Comparison.agency_id == user.agency_id, Comparison.project_id == project.id,
                                         Comparison.deleted.is_(False)).order_by(Comparison.created_at):
        if c.lot_id and (c.result or {}).get("analyse_marche"):
            latest[c.lot_id] = c
    docs: dict[str, dict] = {}

    def add_doc(doc: Document | None, nature: str, lot: str | None = None):
        if doc is not None and doc.id not in docs:
            docs[doc.id] = {"name": doc.name, "nature": nature, "version": doc.current_version, "pages": doc.page_count,
                            "lot": lot, "lecture": LECTURE.get(doc.text_status, doc.text_status)}

    out_lots = []
    for lt in lots:
        c = latest.get(lt.id)
        res = (c.result or {}) if c else {}
        offres = []
        qids = [s["quote_id"] for s in res.get("summaries") or []] if c else [
            q.id for q in db.query(Quote).filter(Quote.agency_id == user.agency_id, Quote.lot_id == lt.id, Quote.deleted.is_(False))]
        for qid in qids:
            q = db.get(Quote, qid)
            if q is None:
                continue
            doc, ver = _version(db, q.document_id)
            add_doc(doc, "Devis" if (q.doc_kind or "devis").startswith("devis") else q.doc_kind, f"Lot {lt.code}")
            offres.append({"id": q.id, "entreprise": _company(db, q.company_id, q.company_name_raw) or "Entreprise non identifiée",
                           "reference": q.reference, "date": q.quote_date.strftime("%d/%m/%Y") if q.quote_date else None,
                           "validite": q.validity_days, "delai": q.delay_text, "delai_jours": q.delay_days,
                           "document": doc.name if doc else None, "document_id": doc.id if doc else None, "version": ver})
        a = res.get("analyse_marche")
        for art in (a or {}).get("cctp") or []:
            doc, _ = _version(db, art.get("document_id"))
            add_doc(doc, "CCTP", f"Lot {lt.code}")
        dec = res.get("decision") or {}
        out_lots.append({"id": lt.id, "code": lt.code, "name": lt.name, "budget": float(lt.budget) if lt.budget is not None else None,
                         "comparison_id": c.id if c else None, "analyse": a, "rows": res.get("rows") or [],
                         "summaries": res.get("summaries") or [], "offres": offres,
                         "decision": dec if dec.get("etat") == "validee" else None})
    for p in db.query(FinancePiece).filter(FinancePiece.agency_id == user.agency_id, FinancePiece.project_id == project.id,
                                           FinancePiece.deleted.is_(False), FinancePiece.status != "ecartee"):
        doc, _ = _version(db, p.document_id)
        lt = db.get(Lot, p.lot_id) if p.lot_id else None
        add_doc(doc, NATURE_PIECE.get(p.kind, p.kind), f"Lot {lt.code}" if lt else "plusieurs lots ou non indiqué")

    lot_code = {x["id"]: x["code"] for x in out_lots}
    obs = []
    for o in db.query(AnalysisObservation).filter(AnalysisObservation.agency_id == user.agency_id,
                                                  AnalysisObservation.project_id == project.id,
                                                  AnalysisObservation.deleted.is_(False),
                                                  AnalysisObservation.status != "rejetee").order_by(AnalysisObservation.created_at):
        s = next((x for x in o.sources or [] if x.get("type") == "document"), None)
        src = None
        if s:
            doc = db.get(Document, s["document_id"])
            src = {"document_id": s["document_id"], "document": doc.name if doc is not None and not doc.deleted else None,
                   "version": s.get("version") or (doc.current_version if doc is not None else None), "page": s.get("page"),
                   "bbox": s.get("bbox"), "excerpt": s.get("excerpt"), "ligne": _ligne(db, o, s)}
        obs.append({"id": o.id, "reference": o.reference, "lot_id": o.lot_id, "lot_code": lot_code.get(o.lot_id),
                    "quote_id": o.quote_id, "entreprise": _company(db, o.company_id), "title": o.title,
                    "observation": o.observation, "question": o.question, "recommendation": o.recommendation, "nature": o.nature,
                    "level": o.level, "confidence": o.confidence, "status": o.status, "rule_id": o.rule_id, "source": src})
    d = {"projet": {"code": project.code, "name": project.name, "description": project.description, "programme": project.program,
                    "adresse": ", ".join(x for x in [project.address, " ".join(y for y in [project.postal_code, project.city] if y)] if x) or None,
                    "client": client.name if client else None, "surface": project.surface_m2,
                    "budget_initial": float(project.budget_initial) if project.budget_initial is not None else None},
         "agence": agency.name if agency else None, "date": f"{date.today():%d/%m/%Y}", "auteur": user.full_name,
         "lots": out_lots, "documents": sorted(docs.values(), key=lambda x: (x.get("lot") or "", x["nature"], x["name"])),
         "observations": obs}
    # phase 7 : trois niveaux de chaque lot comparé et scénarios (livrés et enregistrés), calculés sans rien écrire
    from . import marches_niveaux as mn

    cache: dict = {}
    ctx, _, _, _ = mn._ctx_cache(db, user, project.id, cache)
    par_id = {x["id"]: x for x in ctx}
    from ai.analysis import niveaux as N

    for lot in out_lots:
        c = par_id.get(lot["id"])
        if c and c.get("analyse"):
            lot["niveaux"] = N.analyser(c, c["analyse"], c["summaries"], ctx)
    sc = [{"nom": x["nom"], "predefini": True, "resultat": x["resultat"]} for x in mn.predefinis(db, user, project.id, cache)]
    for m in (db.query(MarketScenario).filter(MarketScenario.agency_id == user.agency_id, MarketScenario.project_id == project.id,
                                              MarketScenario.deleted.is_(False)).order_by(MarketScenario.created_at)):
        try:
            sc.append({"nom": m.name, "predefini": False,
                       "resultat": mn.calculer(db, user, project.id, m.base, m.operations or [], m.reference, cache)})
        except ValueError:  # données changées depuis l'enregistrement : le scénario est omis du rapport, jamais inventé
            continue
    d["scenarios_p7"] = sc if any(x["resultat"]["lots"] for x in sc) else []
    d["graphique"] = graphique(out_lots)
    if annexes:
        d["annexes"] = construire_annexes(db, user, obs)
    return d


# --------------------------------------------------------------------------- dessin (Pillow, déjà présent)
def _font(size: int, bold: bool = False):
    from PIL import ImageFont

    from .exports import FONTS_DIR

    try:
        return ImageFont.truetype(str(FONTS_DIR / ("Inter-latin-700.ttf" if bold else "Inter-latin-400.ttf")), size)
    except OSError:
        return ImageFont.load_default()


def _rgb(hexa: str, a: int = 255) -> tuple:
    h = hexa.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def _dashed_rect(dr, box, color, width=3, dash=12):
    x0, y0, x1, y1 = box
    for (a, b, c, d_) in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
        length = max(abs(c - a), abs(d_ - b))
        n = max(1, int(length // dash))
        for i in range(0, n, 2):
            t0, t1 = i / n, min(1, (i + 1) / n)
            dr.line((a + (c - a) * t0, b + (d_ - b) * t0, a + (c - a) * t1, b + (d_ - b) * t1), fill=color, width=width)


def _arrow(dr, x1, y1, x2, y2, color, width=4):
    import math

    dr.line((x1, y1, x2, y2), fill=color, width=width)
    ang = math.atan2(y2 - y1, x2 - x1)
    L = 18
    for s in (-0.45, 0.45):
        dr.line((x2, y2, x2 - L * math.cos(ang + s), y2 - L * math.sin(ang + s)), fill=color, width=width)


def annexe_png(page_png: bytes, items: list[dict], refs_cible: list[str]) -> tuple[bytes, dict]:
    """Extrait d'une page avec ses annotations, dessinées sur une COPIE de l'image de la page.
    items : [{geometry, arrow, shape, color, status, references}]. Le recadrage couvre toutes les annotations, sur toute la
    largeur de la page ; les numéros d'observation sont écrits dans une marge ajoutée à gauche, reliés à leur cadre, pour
    ne masquer aucun texte du document."""
    from PIL import Image, ImageDraw

    im = Image.open(io.BytesIO(page_png)).convert("RGBA")
    W, H = im.size
    over = Image.new("RGBA", im.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(over)
    ys, labels = [], []  # labels : (texte, couleur, y du repère, x du repère)
    for it in items:
        col = _rgb(it.get("color") or "#B42318")
        refs = ", ".join(it["references"])
        g, ar = it.get("geometry") or {}, it.get("arrow")
        if ar:
            x1, y1, x2, y2 = ar["x1"] * W, ar["y1"] * H, ar["x2"] * W, ar["y2"] * H
            _arrow(dr, x1, y1, x2, y2, col)
            ys += [y1, y2]
            labels.append((refs, col, y1, x1))
            continue
        if not g or g.get("w") is None:
            if g.get("x") is not None:  # repère ou note
                cx, cy = g["x"] * W, g["y"] * H
                dr.ellipse((cx - 12, cy - 12, cx + 12, cy + 12), fill=col)
                ys += [cy - 12, cy + 12]
                labels.append((refs, col, cy, cx - 12))
            continue
        box = (g["x"] * W, g["y"] * H, (g["x"] + g["w"]) * W, (g["y"] + g["h"]) * H)
        dr.rectangle(box, fill=col[:3] + (46,))
        if it.get("status") == "proposee":
            _dashed_rect(dr, box, col)
        else:
            dr.rectangle(box, outline=col, width=3)
        ys += [box[1], box[3]]
        labels.append((refs, col, (box[1] + box[3]) / 2, box[0]))
    im = Image.alpha_composite(im, over).convert("RGB")
    top, bot = 0.0, float(H)
    if ys:
        top, bot = max(0, min(ys) - 0.07 * H), min(H, max(ys) + 0.07 * H)
        if bot - top < 0.2 * H:
            mid = (top + bot) / 2
            top, bot = max(0, mid - 0.1 * H), min(H, mid + 0.1 * H)
        im = im.crop((0, int(top), W, int(bot)))
    f = _font(20, True)
    probe = ImageDraw.Draw(im)
    G = int(max(probe.textlength(t, font=f) for t, *_ in labels) + 40) if labels else 0
    out = Image.new("RGB", (im.width + G, im.height), "white")
    out.paste(im, (G, 0))
    dr = ImageDraw.Draw(out)
    used: list[float] = []
    for t, col, y, x in sorted(labels, key=lambda z: z[2]):
        y = max(2, y - top - 14)
        while any(abs(y - u) < 32 for u in used):  # deux numéros à la même hauteur : décalés
            y += 32
        used.append(y)
        tw = dr.textlength(t, font=f)
        dr.rounded_rectangle((6, y, 18 + tw, y + 28), radius=6, fill=col)
        dr.text((12, y + 3), t, font=f, fill="white")
        dr.line((18 + tw, y + 14, G + x, y + 14), fill=col, width=3)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue(), {"crop": [0, round(top / H, 4), 1, round(bot / H, 4)]}


def _geo_key(it: dict) -> tuple:
    g = it.get("arrow") or it.get("geometry") or {}
    return tuple(round(float(g[k]), 3) for k in sorted(g) if isinstance(g.get(k), (int, float)))


def construire_annexes(db: Session, user: User, obs: list[dict], limite: int = 60) -> list[dict]:
    """Un extrait annoté par ligne citée : les observations qui portent sur la même ligne (même document, version,
    page et position) partagent un extrait, qui porte toutes leurs références."""
    from ai.document_analysis.pdfium_safe import render_png

    by_id = {o["id"]: o for o in obs}
    groupes: dict[tuple, dict] = {}
    for o in obs:
        s = o.get("source") or {}
        if not s.get("page") or not s.get("document_id"):
            continue
        doc = db.get(Document, s["document_id"])
        if doc is None or doc.deleted or doc.agency_id != user.agency_id or (doc.extension or "").lower().strip(".") != "pdf":
            continue
        v = db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id, DocumentVersion.number == s["version"]).first()
        if v is None:
            continue
        anns = [a for a in db.query(DocumentAnnotation).filter(DocumentAnnotation.agency_id == user.agency_id,
                                                               DocumentAnnotation.document_id == doc.id,
                                                               DocumentAnnotation.deleted.is_(False))
                if a.page == s["page"] and (a.version_number or doc.current_version) == s["version"] and a.status != "rejetee"
                and o["id"] in (a.observation_ids or [])]
        items = [{"geometry": a.geometry, "arrow": a.arrow, "shape": a.kind, "color": a.color or T.type_info(a.annotation_type)["color"],
                  "status": a.status, "references": [by_id[i]["reference"] for i in a.observation_ids or [] if i in by_id] or [o["reference"]]}
                 for a in anns]
        if not items and s.get("bbox"):  # position lue sans annotation : la ligne est surlignée, en pointillés
            items.append({"geometry": s["bbox"], "color": "#6B7280", "status": "proposee", "references": [o["reference"]]})
        if not items:
            continue
        key = (v.id, s["page"], tuple(sorted(_geo_key(it) for it in items)))
        if key not in groupes:
            if len(groupes) >= limite:
                continue
            groupes[key] = {"doc": doc, "v": v, "s": s, "items": {}, "obs": []}
        g = groupes[key]
        g["obs"].append(o)
        for it in items:
            k = _geo_key(it)
            if k in g["items"]:
                g["items"][k]["references"] = sorted(set(g["items"][k]["references"]) | set(it["references"]))
                if it["status"] != "proposee":
                    g["items"][k]["status"] = it["status"]
            else:
                g["items"][k] = dict(it)
    out, cache = [], {}
    for (vid, page, _), g in groupes.items():
        if (vid, page) not in cache:
            try:
                cache[(vid, page)] = render_png(storage.path_for(g["v"].storage_key), page, 1.6)
            except (IndexError, OSError):
                cache[(vid, page)] = None
        if not cache[(vid, page)]:
            continue
        items, s = list(g["items"].values()), g["s"]
        png, info = annexe_png(cache[(vid, page)], items, [o["reference"] for o in g["obs"]])
        titres = list(dict.fromkeys(o["title"] for o in g["obs"]))
        out.append({"references": sorted({r for it in items for r in it["references"]} | {o["reference"] for o in g["obs"]}),
                    "titre": titres[0] if len(titres) == 1 else f"{len(g['obs'])} observations sur cette ligne : " + " ; ".join(titres),
                    "png": png, **info,
                    "legende": f"Extrait de {g['doc'].name}, version {s['version']}, page {page}"
                               + (f", ligne {s['ligne']}" if s.get("ligne") else "")
                               + (" ; annotation proposée par l'analyse, à valider" if any(it["status"] == "proposee" for it in items) else "")})
    return out


def graphique(lots: list[dict]) -> dict | None:
    """Barres empilées par lot : budget plancher (plein) et part à ajouter pour le budget probable (hachurée)."""
    from PIL import Image, ImageDraw

    data = []
    for x in lots:
        b = (x.get("analyse") or {}).get("budgets") or {}
        if b.get("plancher") and b.get("probable"):
            pl, pr = float(b["plancher"]["montant_ht"]), float(b["probable"]["montant_ht"])
            data.append((f"Lot {x['code']}", pl, pr))
    if not data:
        return None
    W, row = 1700, 54
    H = 190 + row * len(data)
    im = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(im)
    f, fb = _font(24), _font(24, True)
    vmax = max(max(p, q) for _, p, q in data) or 1
    x0, x1 = 190, W - 240
    ink, accent = (31, 33, 36), (37, 58, 51)
    for i, (lab, pl, pr) in enumerate(data):
        y = 40 + i * row
        dr.text((10, y + 8), lab, font=fb, fill=ink)
        aj = max(0.0, pr - pl)
        wp = (x1 - x0) * pl / vmax
        wa = (x1 - x0) * aj / vmax
        dr.rectangle((x0, y, x0 + wp, y + 36), fill=accent)
        if wa >= 1:
            dr.rectangle((x0 + wp, y, x0 + wp + wa, y + 36), outline=accent, width=2)
            k = -36
            while k < wa:
                a0, a1 = max(0, k), min(wa, k + 36)
                dr.line((x0 + wp + a0, y + 36 - (a0 - k), x0 + wp + a1, y + 36 - (a1 - k)), fill=accent, width=2)
                k += 12
        if pr < pl:  # recalage plus bas que l'offre : repère du budget probable dans la barre
            xp = x0 + (x1 - x0) * pr / vmax
            dr.line((xp, y - 4, xp, y + 40), fill=(180, 35, 24), width=4)
        tot = f"{pr:,.0f} €".replace(",", " ") + (f"  (plancher {pl:,.0f} €)".replace(",", " ") if pr < pl else "")
        dr.text((x0 + wp + wa + 12, y + 8), tot, font=f, fill=ink)
    y = 50 + row * len(data)
    dr.rectangle((x0, y, x0 + 36, y + 24), fill=accent)
    dr.text((x0 + 46, y), "Budget plancher (moins-disant tel que présenté)", font=f, fill=ink)
    y += 40
    dr.rectangle((x0, y, x0 + 36, y + 24), outline=accent, width=2)
    for k in range(-24, 36, 10):
        a0, a1 = max(0, k), min(36, k + 24)
        dr.line((x0 + a0, y + 24 - (a0 - k), x0 + a1, y + 24 - (a1 - k)), fill=accent, width=2)
    dr.text((x0 + 46, y), "Part à ajouter pour le budget probable (même périmètre)", font=f, fill=ink)
    if any(q < p for _, p, q in data):
        y += 40
        dr.line((x0 + 18, y - 2, x0 + 18, y + 26), fill=(180, 35, 24), width=4)
        dr.text((x0 + 46, y), "Budget probable inférieur au plancher (l'offre chiffre plus que les quantités de référence)", font=f, fill=ink)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return {"png": buf.getvalue(), "legende": "Du moins-disant au budget probable, par lot. Le montant affiché est le budget probable HT, recalculé par "
                                                        "l'application ; la partie hachurée est ce que coûte la remise au même périmètre."}


# --------------------------------------------------------------------------- construction d'un rapport
def construire(db: Session, user: User, project: Project, kind: str, *, lot_id: str | None = None, entreprise: str | None = None,
               base_url: str | None = None) -> tuple[str, list[dict], dict]:
    d = dossier(db, user, project, annexes=kind not in ("courriers", "synthese_moa"))
    lot = None
    if kind in ("analyse_lot", "technique_lot"):
        lot = next((x for x in d["lots"] if x["id"] == lot_id), None)
        if lot is None:
            raise LookupError("Lot introuvable dans ce projet.")
    blocks = {"analyse_generale": lambda: R.rapport_general(d), "analyse_lot": lambda: R.rapport_lot(d, lot),
              "technique_lot": lambda: R.rapport_technique(d, lot), "synthese_moa": lambda: R.synthese_moa(d),
              "courriers": lambda: R.courriers(d, entreprise)}[kind]()
    title = f"{KINDS[kind]} – " + (f"Lot {lot['code']} {lot['name']} – " if lot else "") + (f"{entreprise} – " if entreprise else "") \
        + f"{project.code} {project.name}"
    meta = {"subtitle": f"Édité le {d['date']} par {user.full_name}"}
    if base_url:
        meta["liens"] = {o["reference"]: f"{base_url.rstrip('/')}/#/devis?obs={o['id']}&projet={project.id}" for o in d["observations"]}
    meta["references"] = sorted(R.references_du_rapport(blocks))
    return title, blocks, meta
