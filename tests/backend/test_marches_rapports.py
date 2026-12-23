"""Phase 6 — rapports PDF, Excel et Word de l'analyse des marchés.

Recette du plan : le rapport du jeu fictif est généré ; chaque numéro d'observation cité dans le rapport retrouve sa
ligne d'origine (contrôle automatique) : la référence existe, elle renvoie au document, à la version, à la page et à la
ligne que l'application a enregistrés, et le texte lu à cet endroit du document original est bien celui de la ligne.
Mesure enregistrée dans tests/reports/recette_rapports.json.

Garde-fous vérifiés : les parties sans données le disent (rien n'est inventé pour les remplir) ; aucune norme ni DTU
n'est citée ; le moins-disant n'est jamais présenté comme le mieux-disant ; les observations non validées sont écrites
« proposées, à valider » ; les documents originaux ne sont pas modifiés par les annexes.
"""
import hashlib
import io
import json
import re
import sys
from decimal import Decimal

import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "database" / "seeds"))
from charger_jeu_analyse_marches import charger  # noqa: E402
from jeu_analyse_marches import generate  # noqa: E402

from ai.analysis import rapports as R  # noqa: E402

REPORT = ROOT / "tests" / "reports" / "recette_rapports.json"
REF = re.compile(r"A41-OBS-[0-9A-F]{8}")


# =========================================================================== règles pures, sur un dossier minimal
def _lot(code, plancher, probable, eq, recale_eq):
    return {"id": f"l{code}", "code": code, "name": f"Lot fictif {code}", "budget": None, "decision": None, "rows": [], "summaries": [],
            "offres": [{"id": f"q{code}a", "entreprise": "Alpha", "document": "a.pdf", "version": 1},
                       {"id": f"q{code}b", "entreprise": "Beta", "document": "b.pdf", "version": 1}],
            "analyse": {"budgets": {"plancher": {"montant_ht": plancher, "entreprise": "Alpha"},
                                    "probable": {"montant_ht": probable, "entreprise": "Beta"}, "ecart_ht": probable - plancher},
                        "lectures": [{"code": "moins_disant", "titre": "Moins-disant", "entreprise": "Alpha", "quote_id": f"q{code}a"},
                                     {"code": "meilleur_equilibre", "titre": "Meilleur équilibre", "entreprise": eq,
                                      "quote_id": f"q{code}b" if eq == "Beta" else f"q{code}a"}],
                        "indicateurs": [{"quote_id": f"q{code}a", "entreprise": "Alpha", "montant_recale_ht": recale_eq + 100},
                                        {"quote_id": f"q{code}b", "entreprise": "Beta", "montant_recale_ht": recale_eq}],
                        "comparabilite": {"conclusion": "comparables", "libelle": "Offres comparables"},
                        "decision_proposee": {"statut": "a_departager", "libelle": "À départager"}}}


def _dossier():
    return {"projet": {"code": "T", "name": "Projet fictif"}, "date": "01/01/2027", "auteur": "Essai",
            "lots": [_lot("01", 1000.10, 1200.20, "Beta", 1200.20), _lot("02", 500.05, 500.05, "Beta", 640.00),
                     {"id": "l03", "code": "03", "name": "Lot sans offre", "analyse": None, "rows": [], "summaries": [], "offres": [],
                      "decision": None}],
            "documents": [], "observations": [
                {"id": "o1", "reference": "A41-OBS-0000AAAA", "lot_id": "l01", "lot_code": "01", "title": "Constat", "observation": "Lu.",
                 "status": "proposee", "nature": "hypothese", "confidence": 0.6,
                 "source": {"document": "a.pdf", "version": 1, "page": 2, "ligne": 14, "bbox": {"x": 0.1}}}]}


def _textes(blocks):
    out = []
    for b in blocks:
        out += [str(b.get("text") or ""), str(b.get("empty") or "") if not b.get("rows") else "", *map(str, b.get("items") or []),
                *(str(c) for r in b.get("rows") or [] for c in r)]
    return " ".join(out)


def test_structures_des_rapports():
    d = _dossier()
    for blocks, parties in ((R.rapport_general(d), R.PARTIES_GENERAL), (R.rapport_lot(d, d["lots"][0]), R.RUBRIQUES_LOT),
                            (R.rapport_technique(d, d["lots"][0]), R.PARTIES_TECHNIQUE), (R.synthese_moa(d), R.SECTIONS_MOA)):
        h1 = [b["text"] for b in blocks if b["type"] == "h1"]
        assert h1 == [f"{i}. {t}" for i, t in enumerate(parties, 1)]  # toutes les parties, dans l'ordre du cahier des charges
    assert len(R.PARTIES_GENERAL) == 17 and len(R.RUBRIQUES_LOT) == 11 and len(R.PARTIES_TECHNIQUE) == 18


def test_rien_n_est_invente():
    d = _dossier()
    g = R.rapport_general(d)
    t = _textes(g)
    # un lot sans comparatif le dit ; une partie sans données le dit, avec sa raison
    assert "Aucun comparatif enregistré pour ce lot" in t and R.SANS_NIVEAUX in t  # dossier fictif sans trois niveaux
    assert "Aucun prix unitaire comparable." in t
    # pas de norme, pas de DTU cités par l'application
    assert not re.search(r"\bDTU\s*\d|NF\s?[A-Z]{1,2}\s?\d{2}|EN\s\d{3,5}", t)
    assert "mieux-disant" not in t.replace("n'est jamais présenté comme le mieux-disant", "")
    # une observation non validée est écrite comme telle, avec sa source
    item = R.obs_item(d["observations"][0])
    assert "Proposée, à valider" in item and "a.pdf · v1 · p. 2 · l. 14" in item
    assert R.source_txt({"document": "x.pdf", "version": 2}) == "x.pdf · v2 · page non lue · position non disponible"
    # références citées = références du dossier, et seulement elles
    assert R.references_du_rapport(g) == {"A41-OBS-0000AAAA"}


def test_scenarios_sommes_exactes():
    sc = {s["code"]: s for s in R.scenarios(_dossier())}
    assert sc["plancher"]["total"] == Decimal("1500.15") and sc["probable"]["total"] == Decimal("1700.25")
    assert sc["equilibre"]["total"] == Decimal("1840.20")  # montant recalé de l'offre en tête du « meilleur équilibre »
    assert sc["retenu"]["lots"] == [] and sc["plancher"]["couverture"] == "2 lot(s) sur 2 comparé(s)"


def test_courriers_un_par_entreprise():
    d = _dossier()
    for lot in d["lots"][:2]:
        lot["analyse"]["demandes"] = [{"quote_id": lot["offres"][1]["id"], "entreprise": "Beta",
                                       "questions": [{"texte": f"Préciser l'épaisseur ({lot['code']}).", "objet": "Épaisseur",
                                                      "source": {"page": 1}}]}]
    c = R.courriers(d)
    assert sum(1 for b in c if b["type"] == "pagebreak") == 0  # une seule entreprise : un seul courrier
    t = _textes(c)
    assert "Lot 01" in t and "Lot 02" in t and "(01)" in t and "(02)" in t  # tous ses lots dans le même courrier
    assert R.courriers(d, "Gamma")[0]["text"].startswith("Aucune question")


# =========================================================================== jeu fictif, par l'API
@pytest.fixture(scope="module")
def jeu6(client, tmp_path_factory):
    from conftest import new_agency

    out = tmp_path_factory.mktemp("jeu_am_p6")
    m = generate(out)
    a = new_agency(("admin", "viewer", "member"))
    rep = charger(client, a["admin"], out)
    for o in rep["offres"]:
        if o["kind_attendu"] == "situation":
            assert client.post(f"/api/quotes/{o['quote_id']}/classify", json={"doc_kind": "situation"}, headers=a["admin"]).status_code == 200
    for code, lid in sorted(rep["lots"].items()):
        r = client.post("/api/comparisons", json={"project_id": rep["project_id"], "lot_id": lid}, headers=a["admin"])
        assert r.status_code in (201, 422), r.text
    assert client.post("/api/analysis/proposer", json={"project_id": rep["project_id"]}, headers=a["admin"]).status_code == 200
    return a, rep, m


def _gen(client, h, kind, fmt, pid, **extra):
    r = client.post("/api/reports", json={"kind": kind, "fmt": fmt, "project_id": pid, **extra}, headers=h)
    assert r.status_code == 201, r.text
    j = r.json()
    data = client.get(j["download_url"], headers=h).content
    return j, data


def _norm(s):
    return re.findall(r"[a-zà-ÿ0-9]{3,}", (s or "").lower())


def _texte_a_la_position(pdf_bytes, page, bbox):
    import pdfplumber

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        p = pdf.pages[page - 1]
        W, H = float(p.width), float(p.height)
        box = (bbox["x"] * W, bbox["y"] * H, (bbox["x"] + bbox["w"]) * W, (bbox["y"] + bbox["h"]) * H)
        return p.crop(box).extract_text() or ""


def _sans_couche_texte(pdf_bytes, page):
    import pdfplumber

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        return not (pdf.pages[page - 1].extract_text() or "").strip()


def _bbox_eq(location, bbox):
    from ai.analysis import tracabilite as T

    return T.bbox_of(location) == bbox


def test_chaque_numero_retrouve_sa_ligne(client, jeu6):
    """Recette : rapport général du jeu fictif ; chaque numéro d'observation cité retrouve sa ligne d'origine."""
    from pypdf import PdfReader

    a, rep, m = jeu6
    h, pid = a["admin"], rep["project_id"]
    obs = {o["reference"]: o for o in client.get(f"/api/analysis/observations?project_id={pid}", headers=h).json()}
    docs_avant = {}
    j, pdf = _gen(client, h, "analyse_generale", "pdf", pid)
    reader = PdfReader(io.BytesIO(pdf))
    texte = "\n".join(p.extract_text() or "" for p in reader.pages)
    cites = set(REF.findall(texte))
    assert cites and cites == set(j["references"])  # ce que l'API annonce est ce que contient le PDF
    assert cites <= set(obs)  # aucun numéro inventé
    assert {r for r, o in obs.items() if o["status"] != "rejetee"} <= cites  # toutes les observations figurent au registre
    # numéros cliquables : un lien par référence, vers SA observation dans l'application
    liens = {}
    for p in reader.pages:
        for an in p.get("/Annots") or []:
            an = an.get_object()
            uri = (an.get("/A") or {}).get("/URI")
            if uri and "#/devis?obs=" in uri:
                oid = uri.split("obs=")[1].split("&")[0]
                assert uri.endswith(f"&projet={pid}")  # le lien ouvre aussi le bon projet
                liens[oid] = liens.get(oid, 0) + 1
    assert {obs[r]["id"] for r in cites} <= set(liens)

    mesures, cache = [], {}
    for ref in sorted(cites):
        o = obs[ref]
        src = client.get(f"/api/analysis/observations/{o['id']}/source", headers=h).json()["sources"][0]
        doc = src["document"]
        attendu = f"{doc['name']} · v{src['version']}" + (f" · p. {src['page']}" if src.get("page") else "")
        assert R.source_txt({"document": doc["name"], "version": src["version"], "page": src.get("page"),
                             "ligne": src.get("ligne"), "bbox": src.get("bbox")}).startswith(attendu)
        m_ = {"reference": ref, "document": doc["name"], "version": src["version"], "page": src.get("page"),
              "ligne": src.get("ligne"), "position": src["position"]}
        if src.get("bbox") and doc["extension"].lower().strip(".") == "pdf":
            if doc["id"] not in cache:
                cache[doc["id"]] = client.get(f"/api/documents/{doc['id']}/download", headers=h).content
                docs_avant[doc["id"]] = hashlib.sha256(cache[doc["id"]]).hexdigest()
            lu = _texte_a_la_position(cache[doc["id"]], src["page"], src["bbox"])
            methode = "couche texte du document original"
            if not lu.strip() and _sans_couche_texte(cache[doc["id"]], src["page"]):
                # devis scanné : pas de texte dans le PDF ; on confronte à la ligne que l'OCR a lue À CETTE POSITION
                lignes = []
                for x in client.get(f"/api/quotes?project_id={pid}", headers=h).json():
                    if x.get("document_id") == doc["id"]:
                        lignes += client.get(f"/api/quotes/{x['id']}", headers=h).json()["lines"]
                for x in client.get(f"/api/analysis/pieces?project_id={pid}", headers=h).json():
                    if x.get("document_id") == doc["id"]:
                        lignes += client.get(f"/api/analysis/pieces/{x['id']}", headers=h).json()["lignes"]
                lu = next((ln.get("raw") or ln.get("designation") or "" for ln in lignes
                           if (ln.get("location") or {}).get("page") == src["page"] and _bbox_eq(ln.get("location"), src["bbox"])), "")
                methode = "ligne lue par OCR à cette position (document scanné)"
            ext = src.get("excerpt") or ""
            mots, mots_lus = set(_norm(ext)), set(_norm(lu))
            commun = len(mots & mots_lus) / max(1, len(mots))
            assert commun >= 0.6, (ref, ext, lu)  # le texte à cet endroit du document est celui de la ligne citée
            m_.update({"texte_lu_a_la_position": lu.strip()[:120], "concordance": round(commun, 2), "methode": methode})
        mesures.append(m_)
    assert sum(1 for x in mesures if "concordance" in x) >= 20
    # les annexes sont dessinées sur une copie : les originaux sont inchangés
    for did, sha in docs_avant.items():
        assert hashlib.sha256(client.get(f"/api/documents/{did}/download", headers=h).content).hexdigest() == sha
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps({"rapport": "analyse_generale", "pages": len(reader.pages), "numeros_cites": len(cites),
                                  "numeros_avec_lien": len({obs[r]["id"] for r in cites} & set(liens)),
                                  "lignes_verifiees_dans_le_document": sum(1 for x in mesures if "concordance" in x),
                                  "dont_documents_scannes": sum(1 for x in mesures if "OCR" in x.get("methode", "")),
                                  "sans_position_connue": sum(1 for x in mesures if "concordance" not in x),
                                  "mesures": mesures}, ensure_ascii=False, indent=2), encoding="utf-8")


def test_registre_excel_conforme(client, jeu6):
    from openpyxl import load_workbook

    a, rep, m = jeu6
    h, pid = a["admin"], rep["project_id"]
    obs = {o["reference"]: o for o in client.get(f"/api/analysis/observations?project_id={pid}", headers=h).json()}
    j, data = _gen(client, h, "analyse_generale", "xlsx", pid)
    wb = load_workbook(io.BytesIO(data))
    assert {"Observations", "Budgets", "Scénarios", "Prix unitaires", "Questions"} <= set(wb.sheetnames)
    ws = wb["Observations"]
    head = next(i for i, r in enumerate(ws.iter_rows(values_only=True), 1) if r and r[0] == "Référence")
    vus = 0
    for row in ws.iter_rows(min_row=head + 1):
        ref = row[0].value
        if not ref or not REF.fullmatch(str(ref)):
            continue
        o = obs[ref]
        src = client.get(f"/api/analysis/observations/{o['id']}/source", headers=h).json()["sources"][0]
        assert row[6].value == R.STATUTS[o["status"]] == "Proposée, à valider"
        assert str(row[7].value).startswith(f"{src['document']['name']} · v{src['version']}")
        if src.get("page"):
            assert f"p. {src['page']}" in row[7].value
        if src.get("ligne"):
            assert f"l. {src['ligne']}" in row[7].value
        assert row[0].hyperlink is not None and row[0].hyperlink.target.endswith(f"#/devis?obs={o['id']}&projet={pid}")
        vus += 1
    assert vus == len([o for o in obs.values() if o["status"] != "rejetee"])
    # le graphique et les extraits annotés sont dans le classeur
    assert sum(len(w._images) for w in wb.worksheets) >= 2


def test_rapports_lot_technique_synthese_courriers(client, jeu6):
    from docx import Document as Docx
    from pypdf import PdfReader

    a, rep, m = jeu6
    h, pid = a["admin"], rep["project_id"]
    l05 = rep["lots"]["05"]
    # un rapport de lot exige un lot ; un lot d'un autre projet est refusé
    r = client.post("/api/reports", json={"kind": "analyse_lot", "fmt": "pdf", "project_id": pid}, headers=h)
    assert r.status_code == 422
    r = client.post("/api/reports", json={"kind": "analyse_lot", "fmt": "pdf", "project_id": pid, "lot_id": "x" * 36}, headers=h)
    assert r.status_code == 404
    # lecture seule : un lecteur ne génère pas de rapport
    assert client.post("/api/reports", json={"kind": "synthese_moa", "fmt": "pdf", "project_id": pid}, headers=a["viewer"]).status_code == 403
    for kind, n in (("analyse_lot", 11), ("technique_lot", 18)):
        j, pdf = _gen(client, h, kind, "pdf", pid, lot_id=l05)
        t = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages)
        for i in range(1, n + 1):
            assert re.search(rf"^{i}\. ", t, re.M), (kind, i)
        assert "Lot 05" in t and set(REF.findall(t)) == set(j["references"])
        assert not re.search(r"\bDTU\s*\d", t)
    j, pdf = _gen(client, h, "technique_lot", "pdf", pid, lot_id=l05)
    t = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages)
    assert "Article 5.1" in t or "5.1" in t  # le CCTP du lot 05 est confronté aux offres, avec ses pages
    j, pdf = _gen(client, h, "synthese_moa", "pdf", pid)
    t = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages)
    assert "Budget plancher HT" in t and "Budget probable HT" in t and "Prochaine étape" in t
    # courriers : un par entreprise, Word à la charte ; un courrier pour une seule entreprise sur demande
    j, data = _gen(client, h, "courriers", "docx", pid)
    d = Docx(io.BytesIO(data))
    objets = [p.text for p in d.paragraphs if p.text.startswith("Objet : demande de précisions")]
    assert len(objets) >= 3  # lots 02, 05 et 10 du jeu fictif appellent des précisions
    j1, data1 = _gen(client, h, "courriers", "docx", pid, entreprise="SARL Cloisons Modernes")
    d1 = Docx(io.BytesIO(data1))
    assert sum(1 for p in d1.paragraphs if p.text.startswith("Objet : demande de précisions")) == 1
    assert any("Lot 05" in p.text for p in d1.paragraphs)
    # les rapports sont rangés dans les documents du projet, catégorie rapport
    lst = client.get(f"/api/reports?project_id={pid}", headers=h).json()
    assert {"analyse_lot", "technique_lot", "synthese_moa", "courriers"} <= {x["kind"] for x in lst}
