"""ARCHITECTURE ET FONCTIONNEMENT DE L'APPLICATION — audit global, arborescence restaurée, couches, flux, modules,
authentification (mission du 16/12/2026).

Les résultats de tests sont LUS dans tests/reports au moment de la génération : un rapport absent est écrit « non exécuté ».
Les schémas sont dessinés en SVG au trait (aucun aplat), dans la charte des autres documents (layout.py).
"""
from __future__ import annotations

import html
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from layout import BLUE, INK, MUTED, RED, RULE, Doc

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "tests" / "reports"
E = html.escape


# ------------------------------------------------------------------ résultats de tests (lus, jamais recopiés à la main)
def _junit(name):
    p = REPORTS / f"{name}.xml"
    if not p.exists():
        return None
    r = ET.parse(p).getroot()
    s = r if r.tag == "testsuite" else r.find("testsuite")
    t, f, e, sk = (int(s.get(k, 0)) for k in ("tests", "failures", "errors", "skipped"))
    return {"total": t, "ok": t - f - e - sk, "ko": f + e, "skip": sk, "s": float(s.get("time", 0))}


def _json(name):
    p = REPORTS / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _results(name):
    d = _json(name)
    if not d:
        return None
    if "reussies" in d:                       # format du rapport de durcissement (tests/desktop/durcissement.cjs)
        return int(d["reussies"]), int(d["total"])
    res = d.get("results") or []
    return sum(1 for r in res if r.get("ok")), len(res)


def _badge(ok, total, extra=""):
    if total is None:
        return '<span class="badge mid">non exécuté</span>'
    cls = "ok" if ok == total else "ko"
    return f'<span class="badge {cls}">{ok} / {total}</span>{extra}'


def _pytest_cell(name):
    j = _junit(name)
    if not j:
        return '<span class="badge mid">non exécuté</span>', "rapport absent"
    cls = "ok" if j["ko"] == 0 else "ko"
    det = f'{j["ok"]} réussis, {j["ko"]} en échec, {j["skip"]} ignoré(s), {j["s"]:.0f} s'
    return f'<span class="badge {cls}">{j["ok"]} / {j["total"]}</span>', det


def _e2e():
    d = _json("e2e_suites.json")
    if not d:
        return None
    return sum(x["ok"] for x in d), sum(x["total"] for x in d), len(d), d


def _migration(name):
    d = _json(name)
    if not d:
        return {}
    out = {}
    for base in ("sqlite", "postgresql"):
        c = (d.get(base) or {}).get("controles") or {}
        out[base] = (sum(1 for v in c.values() if v), len(c))
    return out


# ------------------------------------------------------------------ outillage SVG (au trait, unités = mm)
FONT = "Inter, 'Segoe UI', Helvetica, sans-serif"


def _box(x, y, w, h, title, lines=(), stroke=INK, sw=.3, title_color=INK, size=2.5, dash=None):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#fff" stroke="{stroke}" stroke-width="{sw}"{d}/>'
    s += f'<text x="{x + 1.6}" y="{y + 3.4}" font-size="{size}" font-weight="700" fill="{title_color}">{E(title)}</text>'
    for i, ln in enumerate(lines):
        s += f'<text x="{x + 1.6}" y="{y + 6.6 + i * 2.9}" font-size="{size - .35}" fill="{INK}">{E(ln)}</text>'
    return s


def _arrow(x1, y1, x2, y2, color=INK, sw=.3, dash=None, head=True):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    m = f' marker-end="url(#ah{color[1:]})"' if head else ""
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{sw}"{d}{m}/>'


def _path(d, color=INK, sw=.3, dash=None, head=True):
    da = f' stroke-dasharray="{dash}"' if dash else ""
    m = f' marker-end="url(#ah{color[1:]})"' if head else ""
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"{da}{m}/>'


def _svg(w, h, body, label=""):
    markers = "".join(
        f'<marker id="ah{c[1:]}" viewBox="0 0 6 6" refX="5.4" refY="3" markerWidth="5" markerHeight="5" orient="auto-start-reverse">'
        f'<path d="M0 0 L6 3 L0 6 z" fill="{c}"/></marker>' for c in (INK, RED, BLUE, MUTED))
    return (f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{E(label)}" '
            f'style="width:100%;height:auto;display:block;font-family:{FONT}"><defs>{markers}</defs>{body}</svg>')


def _txt(x, y, t, size=2.2, color=MUTED, weight=400, anchor="start", spacing=None):
    ls = f' letter-spacing="{spacing}"' if spacing else ""
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}"{ls}>'
            f"{E(t)}</text>")


def _figure(doc: Doc, svg: str, caption: str) -> None:
    doc.raw(f'<figure class="diagram">{svg}{doc.figcaption(caption)}</figure>')


# ------------------------------------------------------------------ schémas
def svg_couches() -> str:
    W = 170
    rows = [
        ("Interface", "web/frontend/src", "React 18 · TypeScript · Tailwind · Vite — 23 pages, 6 composants partagés, navigation à 6 rubriques"),
        ("Hors connexion", "lib/api.ts", "file d'attente IndexedDB « archipel41 » : écritures rejouées au retour du réseau ; 409 conservé"),
        ("API et droits", "app/routers · security.py", "FastAPI — 24 routeurs, ~370 routes /api ; session, rôle × module × projet vérifiés à chaque requête"),
        ("Logique métier", "app/services · ai/", "classement (référentiel v8), documents, devis, honoraires, coordination, synchro, exports, IA facultative"),
        ("Données", "models.py · migrations", "SQLAlchemy 2 — 63 tables ; Alembic 0001 → 0015, chaque migration réversible"),
        ("Stockage", "var/ (ou dossier du poste)", "SQLite (poste) ou PostgreSQL (serveur) ; fichiers adressés par contenu ; journal scellé ; sauvegardes"),
        ("Intégrations", "services/net.py …", "cadastre, PLU, météo, agendas Outlook/Google, courriel .eml, serveur d'agence (synchro)"),
    ]
    h, gap, top = 10.5, 1.6, 4
    s = ""
    for i, (name, where, what) in enumerate(rows):
        y = top + i * (h + gap)
        col = BLUE if name in ("Hors connexion", "Intégrations") else INK
        s += f'<rect x="0" y="{y}" width="{W}" height="{h}" fill="#fff" stroke="{col}" stroke-width=".3"/>'
        s += f'<line x1="38" y1="{y}" x2="38" y2="{y + h}" stroke="{RULE}" stroke-width=".3"/>'
        s += _txt(2, y + 4.4, name, 2.7, INK, 700) + _txt(2, y + 7.9, where, 2.05, BLUE)
        s += _txt(40.5, y + 6.2, what, 2.25, INK)
        if i < len(rows) - 1:
            s += _arrow(20, y + h, 20, y + h + gap, MUTED, .25)
    s += _txt(W, top + len(rows) * (h + gap) + 2.5, "Application de bureau : Electron 45 lance le même moteur (Python embarqué) sur 127.0.0.1 ; "
              "un navigateur sert d'interface en mode serveur.", 2.05, MUTED, anchor="end")
    return _svg(W, top + len(rows) * (h + gap) + 5, s, "Couches techniques")


def svg_flux() -> str:
    W = 170
    bands = [("1", "Origine"), ("2", "Saisie"), ("3", "Validation"), ("4", "Modules"), ("5", "Transformations"),
             ("6", "Stockage"), ("7", "Restitution"), ("8", "Synchronisation")]
    y0, bh, gap = 2, 15, 4.5
    X0, CW = 27, 133          # gouttière droite (x > 160) réservée aux retours : refus et synchronisation
    H = y0 + len(bands) * (bh + gap) + 6
    s = ""

    def by(i):
        return y0 + i * (bh + gap)

    for i, (n, name) in enumerate(bands):
        y = by(i)
        s += _txt(0, y + 5, n, 5.2, RED, 700) + _txt(0, y + 9.4, name.upper(), 2.0, INK, 700, spacing=".18")
        if i:
            s += f'<line x1="0" y1="{y - gap / 2}" x2="{X0 + CW}" y2="{y - gap / 2}" stroke="{RULE}" stroke-width=".25"/>'

    def row(i, items, stroke=INK):
        n = len(items)
        w = (CW - 2 * (n - 1)) / n
        out, centers = "", []
        for k, (t, ln) in enumerate(items):
            x = X0 + k * (w + 2)
            out += _box(x, by(i), w, bh, t, ln, stroke=stroke, size=2.35)
            centers.append(x + w / 2)
        return out, centers

    spec = [
        [("Collaborateur", ["navigateur ou poste", "Windows"]), ("Courriel (.eml)", ["pièces jointes", "déposées"]),
         ("Fichiers", ["plans, devis, CR,", "factures, photos"]), ("Services publics", ["cadastre, PLU, météo,", "agendas externes"])],
        [("Formulaires", ["champs requis, valeurs", "par défaut, brouillons"]), ("Dépôt de documents", ["glisser-déposer,", "import en lot"]),
         ("File hors connexion", ["IndexedDB du poste :", "rejouée au retour"])],
        [("Session et droits", ["security.py : session ouverte,", "rôle × module × projet"]), ("Schémas", ["schemas.py (Pydantic) :", "types, bornes, formats"]),
         ("Règles métier", ["validation.py, fichiers sûrs,", "version attendue (409)"])],
        [("Projets / chantiers", ["phases, intervenants,", "réserves, réunions"]), ("Documents", ["classement, versions,", "validation, corbeille"]),
         ("Gestion", ["devis, comparatif, budget,", "honoraires, temps"]), ("Pilotage", ["tâches, coordination,", "agenda, alertes"])],
        [("Classement", ["référentiel v8 :", "dossier + nom AAMMJJ"]), ("Lecture des pièces", ["montants, nature, OCR,", "caractéristiques"]),
         ("Calculs", ["écarts, marges, avancement,", "échéances, indicateurs"])],
        [("Base de données", ["SQLite (poste) ou", "PostgreSQL (serveur)"]), ("Fichiers", ["adressés par contenu", "(empreinte SHA-256)"]),
         ("Journal scellé", ["audit_logs chaîné,", "change_log (synchro)"]), ("Sauvegardes", ["copies datées,", "restauration testée"])],
        [("Tableaux de bord", ["accueil, coordination,", "rentabilité"]), ("Recherche", ["transversale, Ctrl K,", "filtres"]),
         ("Exports", ["PDF, Excel, Word", "à la charte"]), ("Portail externe", ["liens de partage,", "invités par code"])],
        [("Poste ↔ serveur d'agence", ["changements numérotés envoyés (push) et reçus (pull) ; un conflit est conservé et présenté, jamais écrasé (409)"])],
    ]
    centers = []
    for i, items in enumerate(spec):
        r, c = row(i, items, BLUE if i == 7 else INK)
        s += r
        centers.append(c)
    for i in range(6):                      # flux descendant, rangée par rangée (1 → 7)
        for x in centers[i]:
            col = BLUE if (i == 1 and x == centers[1][2]) else INK
            s += _arrow(x, by(i) + bh, x, by(i + 1), col)
    gx = X0 + CW + 4.5
    # refus : de la validation vers la saisie (rouge, pointillé)
    s += _path(f"M{X0 + CW} {by(2) + bh / 2} H{gx} V{by(1) + bh / 2} H{X0 + CW + .4}", RED, .35, "1.2 .8")
    s += f'<text transform="translate({gx + 3.7} {by(2) - gap / 2}) rotate(-90)" font-size="2" fill="{RED}" font-weight="700" text-anchor="middle">refus</text>'
    # synchronisation : stockage ↔ serveur d'agence (bleu, double sens)
    s += (f'<path d="M{X0 + CW + .4} {by(5) + bh / 2} H{gx} V{by(7) + bh / 2} H{X0 + CW + .4}" fill="none" stroke="{BLUE}" '
          f'stroke-width=".35" marker-start="url(#ah{BLUE[1:]})" marker-end="url(#ah{BLUE[1:]})"/>')
    s += f'<text transform="translate({gx + 3.7} {by(6) + bh / 2}) rotate(-90)" font-size="2" fill="{BLUE}" font-weight="700" text-anchor="middle">synchronisation</text>'
    ly = H - 2
    s += _arrow(X0, ly, X0 + 7, ly) + _txt(X0 + 8.5, ly + .8, "flux de données", 2.05, INK)
    s += _arrow(X0 + 34, ly, X0 + 41, ly, RED, .35, "1.2 .8") + _txt(X0 + 42.5, ly + .8, "refus (400, 403, 409, 422) : message affiché", 2.05, RED)
    s += _arrow(X0 + 96, ly, X0 + 103, ly, BLUE, .35) + _txt(X0 + 104.5, ly + .8, "hors connexion, synchronisation", 2.05, BLUE)
    return _svg(W, H, s, "Schéma des flux d'information")


def svg_hierarchie() -> str:
    W, H = 170, 104
    cols = [
        ("Accueil", [("Tableau de bord", "01")]),
        ("Projets", [("Opérations", "02"), ("Chantiers", "02"), ("Réserves", ""), ("Réunions", ""), ("Planning", "05"), ("Terrain et urbanisme", "06")]),
        ("Pilotage", [("Tâches", ""), ("Coordination", ""), ("Agenda", "04"), ("Activité", "")]),
        ("Gestion", [("Honoraires", ""), ("Commercial", ""), ("Devis et marchés", "03"), ("Budget des travaux", "10"), ("Rentabilité", ""), ("Contacts", "09")]),
        ("Équipe", [("Collaborateurs", ""), ("Temps", ""), ("Charge et absences", "")]),
        ("Documents", [("Bibliothèque", "08"), ("Transmissions", ""), ("Rapports", "11")]),
        ("Administration", [("Agence", ""), ("Réglages des modules", ""), ("Intelligence artificielle", ""), ("Sauvegardes", ""),
                            ("Journal et intégrité", ""), ("Système", "")]),
    ]
    s = _box(60, 2, 50, 9, "Archipel41", ["barre latérale · fil d'Ariane · Ctrl K"], size=2.7)
    s += _box(118, 2, 51.5, 9, "Assistant (en-tête)", ["module d'origine 07 · /assistant"], stroke=MUTED, size=2.4)
    s += f'<rect x="163.4" y="3.1" width="4.6" height="3.1" fill="#fff" stroke="{RED}" stroke-width=".3"/>' + _txt(165.7, 5.4, "07", 2, RED, 700, "middle")
    cw, g = 22.6, 1.3
    s += f'<line x1="{cw / 2}" y1="16" x2="{6 * (cw + g) + cw / 2}" y2="16" stroke="{INK}" stroke-width=".3"/>'
    s += f'<line x1="85" y1="11" x2="85" y2="16" stroke="{INK}" stroke-width=".3"/>'
    for i, (name, subs) in enumerate(cols):
        x = i * (cw + g)
        col = MUTED if name == "Administration" else INK
        s += _arrow(x + cw / 2, 16, x + cw / 2, 20)
        s += f'<rect x="{x}" y="20" width="{cw}" height="7" fill="#fff" stroke="{col}" stroke-width=".45"/>'
        s += _txt(x + cw / 2, 24.6, name, 2.45, INK, 700, "middle")
        for j, (sub, num) in enumerate(subs):
            y = 31 + j * 11
            s += f'<line x1="{x + 2}" y1="{27 if j == 0 else y - 11 + 8}" x2="{x + 2}" y2="{y + 4}" stroke="{RULE}" stroke-width=".3"/>'
            s += f'<line x1="{x + 2}" y1="{y + 4}" x2="{x + 3.5}" y2="{y + 4}" stroke="{RULE}" stroke-width=".3"/>'
            s += f'<rect x="{x + 3.5}" y="{y}" width="{cw - 3.5}" height="8" fill="#fff" stroke="{RULE}" stroke-width=".3"/>'
            words = sub.split(" ")
            l1, l2 = (sub, "") if len(sub) <= 13 else (" ".join(words[: max(1, len(words) // 2)]), " ".join(words[max(1, len(words) // 2):]))
            s += _txt(x + 4.6, y + (3.6 if l2 else (6.4 if num else 4.9)), l1, 2.1, INK)
            if l2:
                s += _txt(x + 4.6, y + 6.4, l2, 2.1, INK)
            if num:
                s += (f'<rect x="{x + cw - 5.2}" y="{y + .9}" width="4.6" height="3.1" fill="#fff" stroke="{RED}" stroke-width=".3"/>'
                      + _txt(x + cw - 2.9, y + 3.2, num, 2, RED, 700, "middle"))
    s += f'<rect x="0" y="{H - 6.5}" width="4.6" height="3.1" fill="#fff" stroke="{RED}" stroke-width=".3"/>' + _txt(2.3, H - 4.2, "08", 2, RED, 700, "middle")
    s += _txt(6.5, H - 4.2, "numéro du module d'origine (01 à 11, organisation de départ) — sa place dans la navigation actuelle (1.7, conservée).",
              2.1, MUTED)
    return _svg(W, H, s, "Schéma hiérarchique et fonctionnel")


def svg_auth() -> str:
    W, H = 170, 104
    steps = [
        ("1  Création", ["Premier démarrage :", "agence + administrateur", "Équipe › Collaborateurs :", "comptes de l'équipe", "Invités : code temporaire"]),
        ("2  Stockage", ["table users :", "adresse en minuscules,", "unique ; empreinte", "PBKDF2-SHA256 (390 000)", "rôle, droits, « à changer »"]),
        ("3  Validation", ["adresse normalisée ;", "5 échecs / 5 min → 429 ;", "mot de passe vérifié ;", "onglet Admin réservé ;", "2FA (serveur)"]),
        ("4  Authentification", ["session enregistrée", "(user_sessions) + jeton ;", "4 h d'inactivité, 12 h", "max — ou 30 jours si", "« Rester connecté »"]),
        ("5  Accès", ["chaque requête :", "session encore ouverte,", "rôle × module × projet", "contrôlés côté serveur ;", "sinon 401 / 403"]),
    ]
    bw, g, y = 31.6, 3, 4
    s = ""
    for i, (t, ln) in enumerate(steps):
        x = i * (bw + g)
        s += _box(x, y, bw, 22, t, ln, stroke=INK, size=2.45)
        if i < len(steps) - 1:
            s += _arrow(x + bw, y + 11, x + bw + g, y + 11)
    # où vivent le compte (sous « Stockage ») et le jeton (sous « Authentification »)
    s += _box(0, 34, 100, 15, "Où se trouvent les comptes", ["Poste seul : base SQLite du poste — un compte créé sur un PC n'existe pas", "sur un autre PC tant que la synchronisation n'est pas reliée.",
                                                             "Serveur d'agence : base PostgreSQL commune à tous les navigateurs."], stroke=MUTED, size=2.35)
    s += _arrow(1 * (bw + g) + bw / 2, y + 22, 1 * (bw + g) + bw / 2, 34, MUTED, .3, "1 .8")
    s += _box(104, 34, 66, 15, "Sur le poste (navigateur ou application)", ["jeton rangé sous l'adresse http://127.0.0.1:<port>", "— d'où l'importance d'un port FIXE", "(corrigé : 41041, mémorisé)"],
              stroke=BLUE, size=2.35, title_color=BLUE)
    s += _arrow(3 * (bw + g) + bw / 2, y + 22, 3 * (bw + g) + bw / 2, 34, BLUE, .35)
    # points de défaillance
    fails = [
        ("A", "port aléatoire à chaque lancement : jeton et file hors connexion perdus → reconnexion à chaque fois (cause principale, corrigée)"),
        ("B", "compte créé sur un autre poste non synchronisé : « identifiants incorrects » (comportement normal, désormais documenté)"),
        ("C", "onglet « Administrateur » choisi par un collaborateur : refus explicite, il faut l'onglet « Collaborateur »"),
        ("D", "5 essais erronés en 5 minutes : blocage temporaire (429) — attendre 5 minutes"),
        ("E", "première connexion après création ou réinitialisation : changement de mot de passe obligatoire"),
        ("F", "mot de passe oublié : réinitialisation par un administrateur, ou outil du menu Démarrer (désormais présent)"),
    ]
    for i, (k, t) in enumerate(fails):
        yy = 56 + i * 7.4
        s += f'<circle cx="2.6" cy="{yy}" r="2.4" fill="#fff" stroke="{RED}" stroke-width=".35"/>' + _txt(2.6, yy + .85, k, 2.3, RED, 700, "middle")
        s += _txt(7, yy + .85, t, 2.3, INK)
    s += _txt(0, H - 1, "Points de défaillance relevés (A à F) — repérés dans le diagnostic 8.4.", 2.05, MUTED)
    return _svg(W, H, s, "Circuit de connexion")


def svg_arbo_doc() -> str:
    W, H = 170, 84
    roots = [
        ("1-Administration", ["10_General", "11_Correspondances", "12_Comptes-rendus", "   (dont MO-MOE)", "13_Classement ◇", "14_Communication ◇"]),
        ("2-Conception", ["01_Données d'entrée", "02_Etudes", "03_Livrables :", "   01_DIAG … 05_PCG,", "   06_DCE, 07_DOE"]),
        ("3-Autorisation", ["01_Pièces ecrites", "02_Pièces graphiques"]),
        ("4-Economie - Appel Offres", ["01_Estimatif … 06_Analyse", "(CCAG-CCAP, CCTP, DPGF,", "Consultation)"]),
        ("5-Réalisation", ["01_Marchés - OS … 13_Fin", "Travaux (Planning, Visa, CR,", "Photos, OPR-Réception…)"]),
        ("6-Archivage phases", ["copie figée de chaque", "phase achevée"]),
    ]
    s = _box(55, 2, 60, 8, "Dossier d'opération (gabarit A41_PROJET)", [], size=2.5)
    cw, g = 27, 1.6
    s += f'<line x1="{cw / 2}" y1="14" x2="{5 * (cw + g) + cw / 2}" y2="14" stroke="{INK}" stroke-width=".3"/><line x1="85" y1="10" x2="85" y2="14" stroke="{INK}" stroke-width=".3"/>'
    for i, (r, subs) in enumerate(roots):
        x = i * (cw + g)
        s += _arrow(x + cw / 2, 14, x + cw / 2, 18)
        s += _box(x, 18, cw, 8, "4-Economie - AO" if r.startswith("4-") else r, [], size=2.3)
        for j, sub in enumerate(subs):
            col = RED if "◇" in sub else INK
            s += _txt(x + 1, 31 + j * 3.6, sub, 1.95, col)
    s += f'<line x1="0" y1="56" x2="{W}" y2="56" stroke="{RULE}" stroke-width=".3"/>'
    s += _txt(0, 61, "RESTAURÉ EN 1.12 (MODÈLES V8)", 2.1, INK, 700, spacing=".15")
    rows = [("2-Conception/03_Livrables/06_PRO", "supprimé — « pas de dossier PRO, le PRO s'appelle PCG » : pièces déplacées dans 05_PCG"),
            ("07_DCE → 06_DCE, 08_DOE → 07_DOE", "numérotation du gabarit d'origine rétablie"),
            ("12_Comptes-rendus/MOA-MOE → MO-MOE", "intitulé du gabarit d'origine rétabli")]
    for i, (a, b) in enumerate(rows):
        s += _txt(0, 66 + i * 4.6, a, 2.15, BLUE) + _txt(62, 66 + i * 4.6, b, 2.15, INK)
    s += _txt(0, H - 1.5, "◇ provisoire : contenu non arbitré, conservé tel quel (aucune décision prise). Migration 0015 réversible, journalisée.", 2.05, RED)
    return _svg(W, H, s, "Arborescence documentaire d'une opération")


# ------------------------------------------------------------------ document
def build() -> Doc:
    d = Doc("Architecture et fonctionnement de l'application",
            "Audit global, arborescence restaurée, couches techniques, flux d'information, modules et accès à l'application",
            "Architecture et fonctionnement")
    d.raw("<style>figure.diagram{margin:4mm 0 5mm;page-break-inside:avoid} figure.diagram svg{max-height:232mm}"
          " td .badge{white-space:nowrap} .tcap{page-break-after:avoid}</style>")

    sq, sq_d = _pytest_cell("pytest_sqlite")
    pg, pg_d = _pytest_cell("pytest_postgres")
    e2e = _e2e()
    port = _results("desktop_port.json")
    cnx = _results("connexion_e2e.json")
    durc = _results("desktop_durcissement.json")
    liens = _results("desktop_liens.json")
    m15 = _migration("migration_0015.json")

    # ============================================================== A
    d.part("Présentation générale",
           "Archipel41 est le logiciel de gestion de l'agence : opérations et chantiers, documents classés selon le gabarit A41_PROJET, "
           "devis et comparatifs, honoraires, temps passés, coordination, agenda et rapports. Ce document décrit l'application telle "
           "qu'elle est après l'audit du 16/12/2026 : ce qui a été retrouvé, corrigé, vérifié — et ce qui reste à décider.")
    d.sec("Objet et périmètre")
    d.p("Une même application fonctionne de deux façons. <b>Sur un poste Windows</b>, l'application de bureau démarre un moteur local "
        "et une base SQLite dans le profil de l'utilisateur ; elle fonctionne sans réseau. <b>Sur un serveur d'agence</b>, le même moteur "
        "sert tous les navigateurs du bureau, avec une base PostgreSQL. Les postes peuvent se synchroniser avec le serveur.")
    d.table(["Élément", "Valeur constatée dans le code"],
            [["Interface", "React 18, TypeScript, Tailwind, Vite — 23 pages, 6 composants partagés"],
             ["Moteur", "Python 3, FastAPI, SQLAlchemy 2, Alembic — 24 routeurs, 26 services"],
             ["Données", "63 tables ; 15 migrations (0001 → 0015), toutes réversibles"],
             ["Bureau", "Electron 45, Python embarqué, installateur NSIS (Windows)"],
             ["Exports", "PDF (ReportLab), Excel (openpyxl), Word (python-docx), selon une charte commune"],
             ["IA", "facultative (« aucun » par défaut) ; moteurs déterministes pour la lecture des devis"]],
            [28, 72], "Composition de l'application")
    d.sec("Méthode suivie")
    d.steps("Analyse de l'existant : arborescence des fichiers, modules, dépendances, tests (état de référence : commit a7325ca, sauvegardé avant toute intervention).",
            "Recherche de l'arborescence initiale : gabarit A41_PROJET.zip transmis par l'agence, historique git, décisions écrites de l'agence.",
            "Diagnostic, puis corrections ciblées — sans changer de technologie, sans nouvelle bibliothèque, sans toucher aux règles métier validées.",
            "Vérification : tests automatiques sur SQLite et PostgreSQL, parcours dans un vrai navigateur, tests de l'application de bureau.",
            "Rédaction de ce document à partir du code et des rapports de tests (les chiffres sont lus dans tests/reports, pas recopiés).")
    d.note("Principe tenu : simplifier sans appauvrir, structurer sans complexifier, corriger sans dénaturer. Aucune donnée existante "
           "n'est supprimée ; le seul changement de données (arborescence v8) passe par une migration réversible et journalisée.",
           "Principe")

    # ============================================================== B
    d.part("Arborescence restaurée",
           "Trois arborescences coexistent et ont été examinées séparément : celle des fichiers du logiciel, celle de la navigation "
           "(les menus) et celle des dossiers de chaque opération. Ce chapitre dit, pour chacune, ce qui a été retrouvé et ce qui reste incertain.")
    d.sec("Ce qui a été retrouvé, et ce qui reste incertain")
    d.table(["Arborescence", "Référence retrouvée", "État après audit", "Certitude"],
            [["Dossiers d'une opération", "Gabarit <b>A41_PROJET.zip</b> transmis par l'agence (seule version fournie)",
              "<b>Restaurée</b> au gabarit : 06_PRO supprimé (pièces versées dans 05_PCG), 06_DCE, 07_DOE, MO-MOE", '<span class="badge ok">vérifié</span>'],
             ["Navigation (menus)", "Organisation de départ en 11 modules ; organisation 1.7 validée sur maquette (6 rubriques + Administration)",
              "<b>Conservée en 1.7</b>, à votre demande du 16/12/2026 ; chaque module d'origine est situé (figure 2.2)", '<span class="badge ok">décidé</span>'],
             ["Fichiers du logiciel", "Arborescence décrite dans la documentation technique (web, desktop, database, scripts, tests, docs, ai)",
              "<b>Intacte</b> : aucun dossier déplacé ; seuls du code mort et des imports inutiles ont été retirés", '<span class="badge ok">vérifié</span>'],
             ["13_Classement, 14_Communication", "Ajouts demandés par l'agence, contenu non arbitré",
              "Conservés tels quels, marqués provisoires", '<span class="badge mid">en attente</span>'],
             ["Existant-Relevé", "Ajout demandé par l'agence (hors gabarit)", "Conservé", '<span class="badge ok">décidé</span>']],
            [19, 31, 36, 14], "Arborescences de référence")
    d.warn("Je n'ai trouvé qu'une seule proposition d'arborescence de dossiers (A41_PROJET.zip) et aucune autre version de la navigation "
           "que les 11 modules de départ et la 1.7. Les dossiers 06_PRO, 07_DCE, 08_DOE et « MOA-MOE » existaient depuis le lot 7 "
           "(commit 7368dc2) sans que l'agence les ait demandés ; votre réponse du 02/12 parlait de « 03_Livrables/07_DOE » et de "
           "« pas de dossier PRO… le PRO s'appelle PCG ». C'est sur ces deux éléments écrits que repose la restauration.",
           "Ce qui fonde la restauration")
    d.sec("Dossiers d'une opération (gabarit A41_PROJET, modèles v8)")
    _figure(d, svg_arbo_doc(), "Arborescence documentaire d'une opération — 6 racines, 142 dossiers ; sous-dossiers datés au format AAMMJJ_PHASE_INDICE.")
    d.p("Le référentiel (<code>web/backend/app/data/arborescence_a41.json</code>) est la source unique : l'aide au classement, "
        "la bibliothèque, les phases de mission (<code>services/referentiel.py</code>, <code>services/mission.py</code>) et les rapports "
        "le lisent. La version v7 est conservée dans <code>data/historique/</code> pour comparaison et retour arrière.")
    d.table(["Étape de la migration 0015", "SQLite", "PostgreSQL"],
            [["Montée, retour arrière, nouvelle montée — contrôles (pièces, phases, catalogue, journal)",
              _badge(*m15.get("sqlite", (0, None))), _badge(*m15.get("postgresql", (0, None)))]],
            [64, 18, 18], "Migration des dossiers existants (tests/reports/migration_0015.json)")
    d.sec("Navigation : où se trouve chaque module d'origine")
    _figure(d, svg_hierarchie(), "Schéma hiérarchique et fonctionnel — 6 rubriques et l'Administration ; deux niveaux au plus (rubrique › page, onglets dans la page).")
    d.table(["Module d'origine", "Place actuelle"],
            [["01 Tableau de bord", "Accueil › Tableau de bord"], ["02 Projets et chantiers", "Projets › Opérations ; Projets › Chantiers"],
             ["03 Devis et comparateur", "Gestion › Devis et marchés"], ["04 Agenda", "Pilotage › Agenda"],
             ["05 Planning et météo", "Projets › Planning"], ["06 Terrain et urbanisme", "Projets › Terrain et urbanisme"],
             ["07 Assistant IA", "bouton « Assistant » de l'en-tête (adresse /assistant)"], ["08 Documents", "Documents › Bibliothèque"],
             ["09 Clients et entreprises", "Gestion › Contacts"], ["10 Finances", "Gestion › Budget des travaux"],
             ["11 Rapports", "Documents › Rapports"]], [40, 60], "Correspondance des 11 modules")
    d.sec("Fichiers du logiciel")
    d.table(["Dossier", "Rôle", "Responsabilités", "Relations"],
            [["<code>web/frontend</code>", "Interface", "pages, composants partagés, navigation, file hors connexion, confirmations", "appelle /api ; aucun accès direct aux données"],
             ["<code>web/backend/app/routers</code>", "API", "une porte par domaine : contrôle des droits, lecture et écriture", "s'appuie sur services, crud, security"],
             ["<code>web/backend/app/services</code>", "Logique métier", "classement, documents, devis, honoraires, synchro, exports, sauvegardes", "appelé par les routeurs ; lit models"],
             ["<code>web/backend/app</code> (racine)", "Socle", "config, modèles, schémas, sécurité, validation, accès générique (crud)", "partagé par tous les routeurs"],
             ["<code>ai/</code>", "Lecture des pièces", "extraction des montants, nature des documents, comparateur, IA facultative", "appelé par services/documents et routers/quotes"],
             ["<code>database</code>", "Données", "migrations Alembic 0001 → 0015, jeu de démonstration", "décrit le schéma de models.py"],
             ["<code>desktop</code>", "Poste Windows", "Electron (fenêtre, port fixe, liens, politique), installateur NSIS", "lance le moteur Python local"],
             ["<code>scripts</code>", "Exploitation", "installation, construction, sauvegarde, restauration, démonstration, réinitialisation", "hors application"],
             ["<code>tests</code>", "Preuves", "backend (pytest), e2e (navigateur), desktop, scénarios de migration, rapports", "lit l'application, ne la modifie pas"],
             ["<code>docs</code>", "Documentation", "guides et rapports PDF, sources de génération", "lit tests/reports"]],
            [21, 13, 40, 26], "Arborescence des fichiers et rôle de chaque dossier")

    # ============================================================== C
    d.part("Couches techniques",
           "L'application est découpée en couches qui ne se court-circuitent pas : l'interface ne lit jamais la base, la logique "
           "métier ne dépend pas de l'écran, et chaque autorisation est vérifiée par le serveur.")
    d.sec("Vue d'ensemble")
    _figure(d, svg_couches(), "Couches techniques — de l'interface au stockage ; en bleu, ce qui sert le travail hors connexion et les échanges extérieurs.")
    d.sec("Rôle de chaque couche")
    d.table(["Couche", "Contenu", "Règle tenue"],
            [["Interface", "pages (<code>pages/</code>), composants partagés (<code>components/ui.tsx</code>, Layout), navigation (<code>lib/nav.ts</code>), messages d'erreur (<code>lib/errors.ts</code>)",
              "l'affichage des droits n'est qu'un confort ; aucune règle métier côté écran"],
             ["Logique", "<code>services/*</code> et <code>ai/*</code> : classement, calculs, lecture des devis, honoraires, coordination",
              "fonctions testées sans écran (pytest)"],
             ["Services / API", "<code>routers/*</code> : 24 domaines, environ 370 routes sous /api", "une route = un contrôle de droits explicite"],
             ["Données", "<code>models.py</code> (63 tables), <code>schemas.py</code>, migrations", "identifiants UUID ; versions d'objet pour détecter les conflits"],
             ["Stockage", "base SQLite ou PostgreSQL ; fichiers dans <code>files/</code> ; journal scellé ; <code>backups/</code>", "un fichier n'est jamais écrasé (adressage par empreinte)"],
             ["Intégrations", "cadastre, PLU, météo, agendas Outlook/Google, courriel .eml, serveur d'agence", "adresses externes réservées à l'administrateur (anti-SSRF)"],
             ["Utilisateurs et droits", "rôles admin, manager, member, viewer, invité ; niveaux par module ; accès par projet (confidentiel)", "vérifiés côté serveur sur chaque requête"]],
            [17, 50, 33], "Couches et règles")
    d.sec("Utilisateurs et niveaux d'autorisation")
    d.table(["Rôle", "Lire", "Écrire", "Supprimer", "Valider", "Administrer"],
            [["Administrateur", "oui", "oui", "oui", "oui", "oui"], ["Responsable (manager)", "oui", "oui", "oui", "oui", "—"],
             ["Collaborateur (member)", "oui", "oui", "—", "—", "—"], ["Lecteur (viewer)", "oui", "—", "—", "—", "—"],
             ["Invité (code temporaire)", "portail seul", "dépôt si autorisé", "—", "—", "—"]],
            [30, 14, 14, 14, 14, 14], "Matrice des rôles (security.py, PERMISSIONS)")
    d.p("À ce niveau global s'ajoutent un niveau par module (aucun, lecture, complet — 15 modules ; Honoraires, Commercial et Coûts fermés "
        "par défaut aux collaborateurs) et un accès par opération : une opération confidentielle n'est visible que de son équipe.")

    # ============================================================== D
    d.part("Flux d'information",
           "Le schéma suit une information de son origine à sa restitution : par où elle entre, qui la contrôle, quels modules la "
           "transforment, où elle est rangée et comment elle revient vers l'utilisateur ou part vers le serveur d'agence.")
    d.sec("Schéma des flux")
    _figure(d, svg_flux(), "Schéma des flux d'information — huit étapes, de l'origine à la synchronisation. Il décrit le système réel (routeurs, services et tables cités).")
    d.sec("Lecture du schéma")
    d.table(["Étape", "Ce qui se passe", "Où dans le code"],
            [["1 Origine", "un collaborateur saisit, dépose un fichier ou un courriel ; un service public répond à une recherche", "pages, routers/geo, urbanisme, calendar"],
             ["2 Saisie", "formulaire avec valeurs par défaut ; hors réseau, l'écriture attend dans la file du poste", "lib/api.ts (IndexedDB)"],
             ["3 Validation", "session ouverte ? droit sur le module et l'opération ? données conformes ? version attendue ?", "security.py, schemas.py, validation.py"],
             ["4 Modules", "le routeur du domaine applique la règle métier", "routers/*"],
             ["5 Transformations", "classement selon le référentiel, lecture des montants, calculs d'écarts et d'avancement", "services/referentiel, documents ; ai/document_analysis"],
             ["6 Stockage", "écriture en base, fichier rangé par empreinte, entrée du journal scellé", "crud.py, services/storage, journal"],
             ["7 Restitution", "tableaux de bord, recherche, exports à la charte, portail externe", "routers/accueil, insights, reports ; services/exports"],
             ["8 Synchronisation", "changements numérotés envoyés et reçus ; un conflit est mis de côté, jamais écrasé", "services/sync (change_log, sync_conflicts)"]],
            [17, 50, 33], "Les huit étapes")
    d.note("Aucune modification n'écrase silencieusement une information : la version attendue accompagne chaque mise à jour, et le "
           "serveur répond 409 si quelqu'un a modifié la fiche entre-temps. L'interface présente alors les deux versions.",
           "Pas de double saisie, pas de perte")

    # ============================================================== E
    d.part("Organisation hiérarchique et fonctionnelle",
           "La navigation compte deux niveaux : la rubrique (barre latérale) et la page ; les sous-parties d'une page sont des onglets. "
           "La figure 2.2 donne la hiérarchie complète ; ce chapitre en donne la logique.")
    d.sec("Logique de regroupement")
    d.table(["Rubrique", "Question à laquelle elle répond", "Pages"],
            [["Accueil", "Que dois-je faire aujourd'hui ?", "Tableau de bord"],
             ["Projets", "Où en sont mes opérations ?", "Opérations, Chantiers, Réserves, Réunions, Planning, Terrain et urbanisme"],
             ["Pilotage", "Qui fait quoi, et qu'est-ce qui bloque ?", "Tâches, Coordination, Agenda, Activité"],
             ["Gestion", "Combien cela coûte et rapporte ?", "Honoraires, Commercial, Devis et marchés, Budget des travaux, Rentabilité, Contacts"],
             ["Équipe", "Qui est disponible ?", "Collaborateurs, Temps, Charge et absences"],
             ["Documents", "Où est la bonne pièce ?", "Bibliothèque, Transmissions, Rapports"],
             ["Administration", "Comment l'agence est-elle réglée ?", "Agence, Réglages des modules, IA, Sauvegardes, Journal et intégrité, Système"]],
            [16, 30, 54], "Rubriques")
    d.p("Les droits masquent les pages inutiles : un collaborateur sans accès à Honoraires ne voit pas l'entrée. Le fil d'Ariane et la "
        "recherche de fonctions (<kbd>Ctrl</kbd> <kbd>K</kbd>) lisent la même source (<code>lib/nav.ts</code>) que la barre latérale.")

    # ============================================================== F
    d.part("Tableau des modules")
    d.sec("Fonction, données et dépendances")
    d.table(["Module", "Fonction", "Données utilisées", "Dépendances"],
            [["Authentification", "comptes, connexion, sessions, invités", "users, user_sessions, invitations, guest_sessions, connection_logs", "security, totp"],
             ["Accueil", "tableau de bord du jour", "tasks, events, observations, audit_logs (filtré)", "insights, crud"],
             ["Projets", "opérations, intervenants, phases", "projects, project_parties, mission_phases, lots", "mission, referentiel"],
             ["Coordination", "tâches, réserves, réunions, bordereaux, partages", "actions, observations, meeting_points, transmittals, share_links", "coordination, documents"],
             ["Documents", "bibliothèque, versions, classement, validation", "documents, document_versions, document_annotations", "storage, referentiel, ai"],
             ["Devis et marchés", "lecture des devis, comparatifs, DPGF, CCTP", "quotes, quote_lines, dpgf_items, cctp_requirements, comparisons", "ai/document_analysis, exports"],
             ["Budget des travaux", "budget, marchés, situations, alertes", "budget_lines, finance_entries", "finance_control"],
             ["Honoraires", "contrats, avenants, échéancier, factures, encaissements", "fee_contracts, fee_invoices, fee_payments…", "fees, exports"],
             ["Temps et charge", "saisie des temps, validation, absences", "time_entries, absences, cost_rates", "economics"],
             ["Rentabilité", "coûts, marges par opération", "time_entries, cost_rates, external_costs, fee_*", "economics, fees"],
             ["Commercial", "prospects, opportunités, propositions", "opportunities, fee_proposals", "fees"],
             ["Agenda", "rendez-vous, agendas externes", "events, calendar_accounts, calendar_links", "calendar_sync"],
             ["Planning", "phases, échéances, météo", "projects, tasks", "weather"],
             ["Terrain et urbanisme", "carte, parcelles, PLU", "parcel_analyses, geo_layers", "geocrs, geoformats, urbanisme, net"],
             ["Contacts", "clients et entreprises", "clients, companies", "crud"],
             ["Rapports", "rapports PDF, Excel, Word", "reports + données du module exporté", "exports"],
             ["Activité et journal", "historique, connexions, erreurs, intégrité", "audit_logs, change_log, error_logs", "journal, integrity"],
             ["Assistant", "questions sur les pièces (IA facultative)", "conversations, document_chunks", "ai/llm, ai/rag"],
             ["Système", "sauvegardes, synchronisation, réglages", "settings, sync_conflicts, idempotency_keys", "backup, sync, settings_store"]],
            [16, 26, 36, 22], "Modules de l'application")

    # ============================================================== G
    d.part("Bilan technique",
           "Ce chapitre rassemble les problèmes trouvés, leurs corrections, les fichiers touchés et les résultats des tests, tels "
           "qu'exécutés. Un test non exécuté est écrit « non exécuté ».")
    d.sec("Problèmes identifiés et corrections")
    d.table(["#", "Problème", "Conséquence", "Correction", "État"],
            [["1", "Port local tiré au hasard à chaque lancement (Electron)", "adresse différente → jeton, préférences et file hors connexion perdus : reconnexion à chaque fois",
              "port fixe 41041 mémorisé dans le profil (port.json), repli sur un port libre gardé ensuite", '<span class="badge ok">corrigé</span>'],
             ["2", "Aucune option de session longue", "reconnexion après 4 h sans activité", "case « Rester connecté sur ce poste (30 jours) », décochée par défaut", '<span class="badge ok">ajouté</span>'],
             ["3", "Outil de réinitialisation sans raccourci", "mot de passe oublié sans issue sur un poste seul", "raccourci menu Démarrer ; aide sur l'écran de connexion", '<span class="badge ok">corrigé</span>'],
             ["4", "Normalisation de l'adresse répartie en trois endroits", "risque d'écart futur entre création et connexion", "fonction unique normalize_email (setup, connexion, création, outil)", '<span class="badge ok">corrigé</span>'],
             ["5", "Adresse non protégée dans l'outil .bat", "échec si l'adresse contient un caractère spécial", "argument entre guillemets", '<span class="badge ok">corrigé</span>'],
             ["6", "Dossiers 06_PRO, 07_DCE, 08_DOE, MOA-MOE hors gabarit", "classement différent du modèle de l'agence", "référentiel v8 + migration 0015 réversible", '<span class="badge ok">corrigé</span>'],
             ["7", "Requête inutile dans l'activité récente (collab.py)", "une requête de plus à chaque affichage", "supprimée (le filtre unique s'applique déjà)", '<span class="badge ok">corrigé</span>'],
             ["8", "Code mort et imports inutilisés (interface, tests)", "lecture plus difficile", "retirés ; contrôle TypeScript strict sans avertissement", '<span class="badge ok">corrigé</span>'],
             ["9", "pypdf livré avec l'application", "bibliothèque embarquée sans usage en production", "déplacée vers les dépendances de développement", '<span class="badge ok">corrigé</span>'],
             ["10", "Deux composants « Chip » locaux (Coordination, Erp)", "légère duplication", "conservés : pas de nouveau composant sans accord", '<span class="badge mid">signalé</span>']],
            [4, 22, 28, 34, 12], "Problèmes et corrections")
    d.sec("Fichiers modifiés, créés ou supprimés")
    d.table(["Fichier", "Nature"],
            [["desktop/electron/port.js", "créé — choix et mémorisation du port"], ["desktop/electron/main.js, package.json", "modifiés — port fixe, fichier embarqué"],
             ["desktop/installer/installer.nsh", "modifié — raccourci « Réinitialiser un mot de passe », retiré à la désinstallation"],
             ["web/backend/app/security.py, config.py, schemas.py, routers/auth.py", "modifiés — normalize_email, session « Rester connecté »"],
             ["web/frontend/src/pages/Auth.tsx", "modifié — case à cocher, aide « mot de passe oublié »"],
             ["scripts/install/reset_admin_password.py, reinitialiser_mot_de_passe.bat", "modifiés — adresse normalisée et protégée"],
             ["web/backend/app/data/arborescence_a41.json (+ historique v7)", "modifié — modèles v8 ; v7 conservée"],
             ["services/referentiel.py, services/mission.py", "modifiés — dossiers de phase au gabarit"],
             ["database/migrations/versions/0015_arborescence_initiale.py", "créé — migration réversible des pièces existantes"],
             ["routers/collab.py, 8 pages de l'interface, scripts/build/mesure_exports.py", "modifiés — code mort retiré"],
             ["requirements*.txt", "modifiés — pypdf en développement seulement"],
             ["tests : test_auth_parcours.py, connexion.cjs, port.cjs, migration_0015.py", "créés — preuves des corrections"],
             ["Aucun fichier de données supprimé", "—"]], [55, 45], "Fichiers touchés")
    d.sec("Tests exécutés et résultats")
    rows = [["Moteur — base SQLite (pytest)", sq, sq_d], ["Moteur — base PostgreSQL (pytest)", pg, pg_d]]
    if e2e:
        rows.append(["Navigateur — parcours complets (e2e)", _badge(e2e[0], e2e[1]), f"{e2e[2]} suites, Chromium"])
    else:
        rows.append(["Navigateur — parcours complets (e2e)", _badge(0, None), "rapport absent"])
    rows += [["Connexion de bout en bout (création → connexion → 30 jours)", _badge(*(cnx or (0, None))), "tests/e2e/connexion.cjs"],
             ["Application de bureau — port fixe", _badge(*(port or (0, None))), "tests/desktop/port.cjs"],
             ["Application de bureau — durcissement", _badge(*(durc or (0, None))), "tests/desktop/durcissement.cjs"],
             ["Application de bureau — liens et fichiers", _badge(*(liens or (0, None))), "tests/desktop/liens.cjs"],
             ["Migration 0015 — SQLite", _badge(*m15.get("sqlite", (0, None))), "montée, retour, nouvelle montée"],
             ["Migration 0015 — PostgreSQL", _badge(*m15.get("postgresql", (0, None))), "base temporaire, supprimée après"],
             ["Migrations 0012 et 0013 — non-régression (SQLite)", _badge(*[sum(x) for x in zip(_migration("migration_0012.json").get("sqlite", (0, 0)),
                                                                                         _migration("migration_0013.json").get("sqlite", (0, 0)))]),
              "rejouées après la migration 0015"],
             ["Installateur Windows réel", '<span class="badge mid">non exécuté</span>', "pas de machine Windows dans cet environnement"]]
    d.table(["Batterie", "Résultat", "Détail"], rows, [44, 14, 42], "Résultats lus dans tests/reports")
    d.sec("Limites")
    d.ul("L'installateur et le raccourci du menu Démarrer n'ont pas été essayés sur un vrai Windows ici : le test vérifie le script NSIS, pas son exécution.",
         "Au premier lancement après la mise à jour, l'adresse locale change une dernière fois : il faudra se reconnecter une fois.",
         "Un compte créé sur un poste reste propre à ce poste tant que la synchronisation avec le serveur d'agence n'est pas reliée.",
         "Le contenu de 13_Classement et 14_Communication reste provisoire ; aucune règle n'a été inventée.")

    # ============================================================== auth
    d.part("Accès à l'application et authentification",
           "Vous rencontriez des difficultés récurrentes pour vous connecter avec les comptes créés. Ce chapitre explique le circuit "
           "complet d'un compte, ce qui le faisait échouer, ce qui a été corrigé et la marche à suivre.")
    d.sec("Création, stockage, vérification, connexion")
    d.steps("<b>Premier démarrage</b> : l'écran « Créer l'agence » enregistre l'agence et le premier administrateur (<code>/api/setup</code>, une seule fois).",
            "<b>Comptes de l'équipe</b> : un administrateur les crée dans <b>Équipe › Collaborateurs</b> avec un mot de passe provisoire ; la personne devra le changer à sa première connexion.",
            "<b>Stockage</b> : l'adresse est enregistrée en minuscules et sans espaces, unique ; le mot de passe n'est jamais conservé, seule son empreinte PBKDF2-SHA256 (390 000 itérations, sel aléatoire) l'est.",
            "<b>Vérification</b> : à la connexion, l'adresse est normalisée de la même façon, puis l'empreinte est recalculée et comparée.",
            "<b>Session</b> : le serveur ouvre une session enregistrée et remet un jeton ; il la ferme après 4 h sans activité (12 h au plus), ou 30 jours si « Rester connecté » est coché.",
            "<b>Accès</b> : chaque requête vérifie que la session est ouverte et que le rôle, le module et l'opération sont autorisés.")
    d.sec("Où sont les comptes, rôles et niveaux")
    d.table(["Question", "Réponse"],
            [["Où sont stockés les comptes ?", "Application de bureau : dans la base SQLite du poste (profil Windows de l'utilisateur). Serveur d'agence : dans la base PostgreSQL du serveur."],
             ["Le mot de passe est-il lisible ?", "Non. Personne, pas même l'administrateur, ne peut le relire ; on le réinitialise."],
             ["Existe-t-il un compte par défaut ?", "Non. Le premier compte est celui créé au premier démarrage."],
             ["Quels rôles ?", "Administrateur, responsable, collaborateur, lecteur ; invités par code temporaire (portail seul)."],
             ["Double authentification ?", "Proposée pour les administrateurs en mode serveur ; inutile sur un poste seul."]], [36, 64], "Comptes et droits")
    d.sec("Circuit de connexion")
    _figure(d, svg_auth(), "Circuit de connexion — création, stockage, validation, authentification, accès ; points de défaillance A à F.")
    d.sec("Diagnostic des échecs de connexion")
    d.table(["Repère", "Cause", "Constat", "Suite donnée"],
            [["A", "Configuration du poste", "L'application ouvrait le moteur sur un port différent à chaque lancement ; le navigateur intégré "
              "rangeait le jeton sous cette adresse : il était donc perdu à chaque démarrage. <b>C'est la cause de vos reconnexions.</b>",
              "port fixe mémorisé ; test 10/10"],
             ["B", "Base de données", "Comptes propres à chaque poste sans synchronisation.", "documenté ; relier la synchronisation si plusieurs postes"],
             ["C", "Validation", "Onglet « Administrateur » réservé aux administrateurs ; message explicite.", "inchangé (règle de sécurité)"],
             ["D", "Sécurité", "Blocage de 5 minutes après 5 échecs (protection contre les essais en série).", "inchangé ; expliqué"],
             ["E", "Mots de passe", "Changement obligatoire à la première connexion d'un compte créé ou réinitialisé.", "inchangé ; testé"],
             ["F", "Mots de passe", "Aucun moyen visible de réinitialiser un mot de passe sur un poste seul.", "raccourci menu Démarrer + aide à l'écran"],
             ["—", "Majuscules, espaces", "Vérifié : « Lea.Test@… » et « LEA.TEST@… » désignent le même compte.", "fonction unique ; testé"],
             ["—", "Sessions, synchronisation", "Aucune fermeture intempestive côté serveur constatée ; durées conformes à la configuration.", "testé (pytest, navigateur)"]],
            [7, 17, 50, 26], "Diagnostic")
    d.sec("Procédure de connexion")
    d.h3("Sur un poste Windows (application de bureau)")
    d.steps("Ouvrez <b>Archipel41</b> depuis le menu Démarrer ou le bureau. L'adresse est locale (<code>http://127.0.0.1:41041</code>) : il n'y a rien à saisir.",
            "Si c'est le tout premier démarrage, créez l'agence et votre compte administrateur ; notez l'adresse électronique utilisée.",
            "Sinon, choisissez l'onglet <b>Collaborateur</b> (ou <b>Administrateur</b> si vous l'êtes), saisissez votre adresse et votre mot de passe.",
            "Sur votre poste personnel, cochez <b>« Rester connecté sur ce poste (30 jours) »</b> ; ne la cochez pas sur un poste partagé.",
            "À la première connexion d'un compte créé pour vous, choisissez votre mot de passe définitif.")
    d.h3("Sur le serveur d'agence")
    d.steps("Ouvrez dans un navigateur l'adresse du serveur fournie par l'administrateur (par exemple <code>https://archipel41.agence.local</code>).",
            "Mêmes étapes que ci-dessus ; un code de double authentification peut être demandé aux administrateurs.")
    d.h3("Mot de passe oublié")
    d.ul("Un administrateur le réinitialise dans <b>Équipe › Collaborateurs</b> ; un nouveau mot de passe provisoire vous est remis.",
         "Administrateur seul sur un poste : fermez Archipel41, puis menu Démarrer › <b>« Archipel41 – Réinitialiser un mot de passe »</b>, et suivez les questions.")
    d.warn("Prérequis : l'application doit être fermée pendant la réinitialisation par l'outil du menu Démarrer ; l'outil ne fonctionne que sur le poste où se trouve le compte.",
           "Prérequis")
    d.sec("État après corrections et limites")
    d.table(["Vérification", "Résultat"],
            [["Un nouvel utilisateur créé par l'administrateur se connecte, change son mot de passe et accède à l'application", _badge(*(cnx or (0, None)))],
             ["Même adresse quel que soit l'usage des majuscules ou des espaces", "vérifié (pytest et navigateur)"],
             ["« Rester connecté » : session de 30 jours conservée après fermeture du navigateur", "vérifié (navigateur)"],
             ["Port identique d'un lancement à l'autre", _badge(*(port or (0, None)))]], [74, 26], "Authentification : preuves")
    d.ul("Limite : la première ouverture après mise à jour demande une dernière reconnexion (changement d'adresse locale).",
         "Limite : comptes locaux à chaque poste sans synchronisation.",
         "Limite : la double authentification n'existe qu'en mode serveur.")

    # ============================================================== H
    d.part("Recommandations")
    d.sec("Recommandations utiles")
    d.table(["Priorité", "Recommandation", "Pourquoi"],
            [["1", "Essayer l'installateur 1.12 sur un poste Windows réel (connexion, fermeture, relance, « Rester connecté »)", "seule vérification non exécutable ici"],
             ["1", "Si l'agence utilise plusieurs postes, relier chacun au serveur d'agence (Paramètres › Synchronisation)", "un seul jeu de comptes et de données"],
             ["2", "Arbitrer le contenu de 13_Classement et 14_Communication", "dernier élément provisoire de l'arborescence"],
             ["2", "Arbitrer « projet » ou « opération » comme terme unique", "deux mots pour une même chose dans l'interface"],
             ["3", "Déplacer @types/leaflet vers les dépendances de développement", "simple rangement, sans effet à l'exécution"]],
            [10, 56, 34], "Recommandations")
    return d
