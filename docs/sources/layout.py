"""Mise en page commune des documents PDF Archipel41 (HTML imprimable → PDF via Chromium).

Présentation inspirée du « Guide pédagogique CCTC » de l'agence : couverture dessinée au trait, sommaire à grands
numéros, pages d'ouverture de chapitre, titres « 1.1 » sous filet, encadrés à filet, légendes « FIGURE / TABLEAU ».
Économie d'encre : papier blanc, aucun fond de page, aucun aplat (en-têtes de tableau, encadrés, pastilles et code
sont au trait) ; seuls les grands numéros de chapitre et les filets portent la couleur d'accent.
"""
from __future__ import annotations

import base64
import html
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1]
SHOTS = DOCS / "screenshots"

INK, TEXT, MUTED, RULE, RED, BLUE = "#1F2124", "#2A2C2F", "#6B6E72", "#D6D6D2", "#D2442E", "#56697B"

CSS = f"""
@page {{ size: A4; }}
* {{ box-sizing: border-box; }}
html, body {{ background: #fff; }}
body {{ font-family: Inter, 'Segoe UI', Helvetica, sans-serif; color: {TEXT}; font-size: 9.8pt; line-height: 1.55; margin: 0; }}
b, strong {{ color: {INK}; font-weight: 600; }}
a {{ color: {INK}; text-decoration: none; border-bottom: .5px solid {MUTED}; }}
.mark {{ font-size: 2px; color: #fff; line-height: 0; position: absolute; }}
.kick {{ font-size: 7.2pt; font-weight: 700; letter-spacing: .22em; text-transform: uppercase; color: {RED}; }}
.kick.grey {{ color: {MUTED}; }}

/* ---------- couverture (rendue seule, sans en-tête ni pied) */
.cover {{ width: 210mm; height: 296mm; padding: 14mm 20mm 16mm; display: flex; flex-direction: column; page-break-after: always; }}
.cover .brand {{ text-align: center; font-size: 12pt; font-weight: 700; letter-spacing: .32em; color: #C9CACC; }}
.cover .line {{ text-align: center; font-size: 6.8pt; font-weight: 700; letter-spacing: .2em; color: {MUTED}; margin-top: 1mm; text-transform: uppercase; }}
.cover svg {{ display: block; width: 170mm; height: 118mm; margin: 7mm 0 9mm; }}
.cover h1 {{ font-family: 'Inter Display', Inter, sans-serif; font-size: 34pt; line-height: 1.08; font-weight: 700; color: {INK};
            margin: 0 0 4mm; letter-spacing: -.01em; }}
.cover .caps {{ font-size: 9.5pt; font-weight: 700; letter-spacing: .2em; text-transform: uppercase; color: {INK};
               padding-bottom: 3.5mm; border-bottom: 1.4px solid {RED}; }}
.cover .sub {{ font-size: 14pt; line-height: 1.35; color: {INK}; margin-top: 6mm; max-width: 165mm; }}
.cover .tag {{ font-size: 11.5pt; color: {RED}; margin-top: 2mm; }}
.cover .meta {{ margin-top: auto; font-size: 8.4pt; color: {MUTED}; }}
.cover .meta code {{ display: block; margin-top: 1.5mm; color: {BLUE}; font-size: 8.4pt; }}

/* ---------- sommaire */
.overview {{ page-break-after: always; }}
.overview h1, .toc h1 {{ font-family: 'Inter Display', Inter, sans-serif; font-size: 27pt; font-weight: 700; color: {INK}; margin: 1mm 0 0;
                        padding-bottom: 5mm; border-bottom: 1.4px solid {INK}; }}
.ov {{ display: grid; grid-template-columns: 1fr 1fr; column-gap: 7mm; margin-top: 7mm; }}
.ov > div {{ border-top: .75px solid {INK}; padding: 2.5mm 0 4mm; page-break-inside: avoid; }}
.ov .n {{ font-family: 'Inter Display', Inter, sans-serif; font-size: 22pt; font-weight: 700; color: {RED}; line-height: 1.1; }}
.ov .t {{ font-weight: 600; color: {INK}; font-size: 10.4pt; margin-top: 2mm; }}
.ov .d {{ font-size: 8.2pt; color: {MUTED}; line-height: 1.4; margin-top: 1mm; }}
.toc {{ page-break-after: always; }}
.toc ol {{ list-style: none; padding: 0; margin: 6mm 0 0; }}
.toc li {{ display: flex; align-items: baseline; gap: 2mm; margin: 1.1mm 0; font-size: 9.2pt; }}
.toc li.lvl1 {{ font-weight: 600; color: {INK}; font-size: 10.6pt; margin-top: 4.5mm; }}
.toc li.lvl1 .num {{ min-width: 8mm; }}
.toc li.lvl2 {{ padding-left: 6mm; }}
.toc li.lvl2 .num {{ min-width: 9mm; }}
.toc li.lvl2 .dots {{ flex: 1; border-bottom: .8px dotted #9A9C9F; transform: translateY(-1mm); }}
.toc li.lvl1 .dots {{ flex: 1; }}
.toc li .n {{ min-width: 8mm; text-align: right; font-variant-numeric: tabular-nums; }}

/* ---------- chapitres et titres */
.opener {{ page-break-before: always; padding-top: 1mm; margin-bottom: 2mm; }}
.opener .big {{ font-family: 'Inter Display', Inter, sans-serif; font-size: 64pt; font-weight: 700; color: {RED}; line-height: .95;
               letter-spacing: -.02em; margin-top: 1mm; }}
.opener h1 {{ font-family: 'Inter Display', Inter, sans-serif; font-size: 25pt; line-height: 1.15; font-weight: 700; color: {INK};
             margin: 4mm 0 0; padding-bottom: 4mm; border-bottom: 1.4px solid {INK}; }}
.opener .intro {{ font-size: 12pt; line-height: 1.6; color: {INK}; margin: 5mm 0 0; }}
.opener .inch {{ margin-top: 5mm; }}
.opener .inch ol {{ list-style: none; padding: 0; margin: 2mm 0 0; border-bottom: .5px solid {RULE}; padding-bottom: 1.5mm; }}
.opener .inch li {{ display: flex; gap: 6mm; margin: 1.2mm 0; font-size: 9.6pt; color: {INK}; }}
.opener .inch li span {{ font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace; color: {RED}; font-size: 8.4pt; min-width: 9mm; padding-top: .4mm; }}
h2 {{ font-size: 14.5pt; line-height: 1.3; color: {INK}; margin: 7mm 0 2.5mm; padding-top: 3mm; border-top: .9px solid {INK};
      page-break-after: avoid; font-weight: 700; }}
h2 .num {{ color: {RED}; margin-right: 2.2mm; }}
h3 {{ font-size: 10.8pt; color: {INK}; margin: 5mm 0 1.5mm; page-break-after: avoid; font-weight: 700; }}
p {{ margin: 1.5mm 0 2.8mm; }}

/* ---------- listes */
ul {{ list-style: none; margin: 1.5mm 0 3mm; padding-left: 6mm; }}
ul > li {{ position: relative; margin: .9mm 0; }}
ul > li::before {{ content: ""; position: absolute; left: -4.6mm; top: 2.2mm; width: 1.3mm; height: 1.3mm; background: {RED}; }}
ol.steps {{ counter-reset: s; list-style: none; padding: 0; margin: 2mm 0 4mm; }}
ol.steps > li {{ counter-increment: s; position: relative; padding: .8mm 0 .8mm 8mm; page-break-inside: avoid; }}
ol.steps > li::before {{ content: counter(s) "."; position: absolute; left: 0; top: .8mm; color: {RED}; font-weight: 700; }}

/* ---------- encadrés au trait, sans fond */
.note, .warn, .tip, .ex {{ padding: 2.6mm 4mm 2.8mm; margin: 3.5mm 0 4.5mm; page-break-inside: avoid; font-size: 9.6pt; }}
.note b.t, .warn b.t, .tip b.t, .ex b.t {{ display: block; margin-bottom: 1.2mm; font-size: 7pt; font-weight: 700; letter-spacing: .2em;
  text-transform: uppercase; }}
.note {{ border-left: 2.6px solid {RED}; }}
.note b.t {{ color: {RED}; }}
.warn {{ border: .8px solid {RED}; border-top: 2.6px solid {RED}; }}
.warn b.t {{ color: {RED}; }}
.warn b.t::before {{ content: "■  "; }}
.tip {{ border-top: 1.4px solid {BLUE}; border-bottom: 1.4px solid {BLUE}; padding-left: 3mm; }}
.tip b.t {{ color: {BLUE}; }}
.ex {{ border-left: 2.6px solid {BLUE}; }}
.ex b.t {{ color: {BLUE}; }}
.module-card {{ border-top: .75px solid {INK}; padding: 2.2mm 0 1mm; margin: 2mm 0 3.5mm; page-break-inside: avoid; }}
.module-card h4 {{ margin: 0 0 1.2mm; font-size: 7pt; font-weight: 700; color: {RED}; text-transform: uppercase; letter-spacing: .2em; }}

/* ---------- figures et tableaux */
figure {{ margin: 4mm 0 5mm; page-break-inside: avoid; }}
figure img {{ display: block; margin: 0 auto; max-width: 100%; max-height: 118mm; border: .5px solid #BFC0C2; }}
figure.phone img {{ max-height: 120mm; }}
figcaption, .tcap {{ font-size: 8.8pt; color: {INK}; margin-top: 2mm; padding-top: 1.8mm; border-top: .5px solid {RULE}; }}
.tcap {{ border-top: 0; padding-top: 0; margin: 4mm 0 1.6mm; font-weight: 600; }}
figcaption .lab, .tcap .lab {{ font-size: 7pt; font-weight: 700; letter-spacing: .2em; color: {RED}; margin-right: 2.5mm; }}
table {{ width: 100%; border-collapse: collapse; margin: 2mm 0 4.5mm; font-size: 8.8pt; line-height: 1.45; page-break-inside: auto; }}
thead {{ display: table-header-group; }}
th {{ text-align: left; padding: 1.6mm 2.2mm; font-weight: 700; color: {INK}; font-size: 8.4pt;
      border-top: 1.4px solid {INK}; border-bottom: .9px solid {INK}; }}
td {{ border-bottom: .5px solid {RULE}; padding: 1.5mm 2.2mm; vertical-align: top; }}
td:first-child {{ color: {INK}; }}
tr {{ page-break-inside: avoid; }}

/* ---------- code, pastilles */
code, kbd {{ font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace; font-size: 8.2pt; color: {BLUE}; }}
kbd {{ border: .6px solid #9A9C9F; border-radius: 1mm; padding: 0 1mm; color: {INK}; }}
pre {{ font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace; font-size: 8pt; color: {INK}; border-left: 1.6px solid #9A9C9F;
      padding: 1mm 0 1mm 4mm; margin: 2.5mm 0 4mm; white-space: pre-wrap; page-break-inside: avoid; }}
.badge {{ display: inline-block; border: .75px solid currentColor; border-radius: 1mm; padding: 0 1.4mm; font-size: 7.8pt; font-weight: 600;
         line-height: 1.5; background: none !important; }}
.ok {{ color: #2F6A47; }} .ko {{ color: #A3321F; }} .mid {{ color: #8A5A12; }}
.grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 5mm; }}
"""


def _cover_drawing() -> str:
    """Dessin d'architecte au trait (trame, axes, cadres, cote, arc) : des filets seulement, aucune surface pleine."""
    w, h, s = 170, 118, 8.5
    g = "".join(f'<line x1="{i * s}" y1="0" x2="{i * s}" y2="{h}"/>' for i in range(int(w / s) + 1))
    g += "".join(f'<line x1="0" y1="{i * s}" x2="{w}" y2="{i * s}"/>' for i in range(int(h / s) + 1))
    hatch = "".join(f'<line x1="{x}" y1="51" x2="{x + 17}" y2="34"/>' for x in range(51, 103, 3))
    axes = [(25.5, "A"), (59.5, "B"), (93.5, "C"), (127.5, "D")]
    circles = "".join(f'<circle cx="{x}" cy="6" r="2.6"/>' for x, _ in axes)
    letters = "".join(f'<text x="{x}" y="6.9">{t}</text>' for x, t in axes)
    ticks = "".join(f'<line x1="{42.5 + i * 8.5}" y1="100" x2="{42.5 + i * 8.5}" y2="104"/>' for i in range(6))
    labels = "".join(f'<text x="{42.5 + i * 8.5}" y="109">{i}{" m" if i == 5 else ""}</text>' for i in range(6))
    return f"""<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg">
<defs><clipPath id="hz"><rect x="68" y="34" width="34" height="17"/></clipPath></defs>
<g stroke="#E4E4E1" stroke-width=".18">{g}</g>
<line x1="17" y1="0" x2="17" y2="{h}" stroke="{INK}" stroke-width=".25"/>
<g fill="none" stroke="{INK}" stroke-width=".22">{circles}</g>
<g font-family="Inter, sans-serif" font-size="2.4" text-anchor="middle" fill="{INK}">{letters}</g>
<g fill="none" stroke="{INK}" stroke-width=".3">
  <rect x="25.5" y="17" width="102" height="68"/><rect x="42.5" y="25.5" width="59.5" height="42.5"/>
  <rect x="68" y="34" width="34" height="17"/></g>
<g stroke="{INK}" stroke-width=".16" clip-path="url(#hz)">{hatch}</g>
<g fill="none" stroke="{BLUE}" stroke-width=".35"><rect x="25.5" y="68" width="17" height="17"/>
  {''.join(f'<line x1="25.5" y1="{y}" x2="42.5" y2="{y}"/>' for y in (72.25, 76.5, 80.75))}</g>
<g fill="none" stroke="{RED}" stroke-width=".45"><rect x="102" y="17" width="25.5" height="8.5"/>
  <line x1="0" y1="93.5" x2="{w}" y2="93.5"/><path d="M68 51 A34 34 0 0 1 102 17" stroke-width=".3"/>
  <circle cx="102" cy="51" r="1.6" fill="#fff"/></g>
<line x1="25.5" y1="17" x2="127.5" y2="85" stroke="{INK}" stroke-width=".18" stroke-dasharray="1.2 1"/>
<g stroke="{INK}" stroke-width=".22"><line x1="42.5" y1="102" x2="85" y2="102"/>{ticks}</g>
<g font-family="JetBrains Mono, monospace" font-size="2.2" fill="{MUTED}" text-anchor="middle">{labels}</g>
</svg>"""


class Doc:
    def __init__(self, title: str, subtitle: str, short: str, tagline: str = ""):
        self.title, self.subtitle, self.short, self.tagline = title, subtitle, short, tagline
        self.parts: list = []
        self.toc: list[tuple[int, str, str, str]] = []   # (niveau, numéro, titre, ancre)
        self.chapters: list[dict] = []
        self.n1 = 0
        self.n2 = 0
        self.nfig = 0
        self.ntab = 0

    # --------------------------------------------------------- structure
    def part(self, title: str, intro: str | None = None):
        self.n1 += 1
        self.n2 = self.nfig = self.ntab = 0
        sid = f"s{self.n1}"
        ch = {"n": self.n1, "title": title, "sid": sid, "intro": intro, "secs": []}
        self.chapters.append(ch)
        self.toc.append((1, f"{self.n1:02d}", title, sid))
        self.parts.append(ch)

    def sec(self, title: str):
        self.n2 += 1
        sid = f"s{self.n1}x{self.n2}"
        num = f"{self.n1}.{self.n2}"
        self.toc.append((2, num, title, sid))
        if self.chapters:
            self.chapters[-1]["secs"].append((num, title))
        self.parts.append(f'<h2 id="{sid}"><span class="mark">ZZ{sid}ZZ</span><span class="num">{num}</span>{html.escape(title)}</h2>')

    def h3(self, t: str):
        self.parts.append(f"<h3>{t}</h3>")

    def p(self, *paras: str):
        self.parts += [f"<p>{x}</p>" for x in paras]

    def steps(self, *items: str):
        self.parts.append('<ol class="steps">' + "".join(f"<li>{i}</li>" for i in items) + "</ol>")

    def ul(self, *items: str):
        self.parts.append("<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>")

    def box(self, kind: str, title: str, body: str):
        self.parts.append(f'<div class="{kind}"><b class="t">{title}</b>{body}</div>')

    def note(self, body, title="À savoir"):
        self.box("note", title, body)

    def warn(self, body, title="Attention"):
        self.box("warn", title, body)

    def tip(self, body, title="Bonne pratique"):
        self.box("tip", title, body)

    def ex(self, body, title="Exemple"):
        self.box("ex", title, body)

    def table(self, head: list[str], rows: list[list[str]], widths: list[int] | None = None, caption: str | None = None):
        cap = ""
        if caption:
            self.ntab += 1
            cap = f'<div class="tcap"><span class="lab">TABLEAU {self.n1}.{self.ntab}</span>{caption}</div>'
        cols = "".join(f'<col style="width:{w}%">' for w in widths) if widths else ""
        h = "".join(f"<th>{c}</th>" for c in head)
        b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
        self.parts.append(f"{cap}<table><colgroup>{cols}</colgroup><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>")

    def pre(self, text: str):
        self.parts.append(f"<pre>{html.escape(text)}</pre>")

    def figcaption(self, caption: str) -> str:
        self.nfig += 1
        return f'<figcaption><span class="lab">FIGURE {self.n1}.{self.nfig}</span>{caption}</figcaption>'

    def img(self, name: str, caption: str, phone: bool = False, maxh: int | None = None):
        path = SHOTS / f"{name}.png"
        if not path.exists():
            raise FileNotFoundError(f"Capture manquante : {path}")
        import io

        from PIL import Image

        im = Image.open(path).convert("RGB")
        if im.width > 2200:
            im = im.resize((2200, int(im.height * 2200 / im.width)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=84, optimize=True)
        data = base64.b64encode(buf.getvalue()).decode()
        style = f' style="max-height:{maxh}mm"' if maxh else ""
        self.parts.append(f'<figure class="{"phone" if phone else ""}"><img src="data:image/jpeg;base64,{data}"{style}>'
                          f"{self.figcaption(caption)}</figure>")

    def raw(self, s: str):
        self.parts.append(s)

    def module(self, objectif, utilite, infos, procedure, exemple, resultats, bonnes, limites):
        rows = [("1. Objectif", objectif), ("2. Utilité professionnelle", utilite), ("3. Informations nécessaires", infos),
                ("4. Procédure d'utilisation", procedure), ("5. Exemple concret", exemple), ("6. Résultats obtenus", resultats),
                ("7. Bonnes pratiques", bonnes), ("8. Limites", limites)]
        self.parts.append("".join(f'<div class="module-card"><h4>{t}</h4>{c}</div>' for t, c in rows))

    # --------------------------------------------------------- rendu
    def _opener(self, ch: dict) -> str:
        e = html.escape
        intro = f'<p class="intro">{ch["intro"]}</p>' if ch["intro"] else ""
        inch = ""
        if ch["secs"]:
            inch = ('<div class="inch"><div class="kick">Dans ce chapitre</div><ol>'
                    + "".join(f"<li><span>{n}</span>{e(t)}</li>" for n, t in ch["secs"]) + "</ol></div>")
        return (f'<section class="opener" id="{ch["sid"]}"><span class="mark">ZZ{ch["sid"]}ZZ</span>'
                f'<div class="kick grey">Chapitre</div><div class="big">{ch["n"]:02d}</div><h1>{e(ch["title"])}</h1>{intro}{inch}</section>')

    def html(self, version: str, date: str) -> str:
        e = html.escape
        body = "".join(self._opener(x) if isinstance(x, dict) else x for x in self.parts)
        ov = "".join(
            f'<div><div class="n">{c["n"]:02d}</div><div class="t">{e(c["title"])}</div>'
            f'<div class="d">{e(" · ".join(t for _, t in c["secs"][:4]) + (" …" if len(c["secs"]) > 4 else ""))}</div></div>'
            for c in self.chapters)
        toc = "".join(
            f'<li class="lvl{l}"><span class="num">{n}</span><span>{e(t)}</span><span class="dots"></span><span class="n" data-toc="{i}"></span></li>'
            for l, n, t, i in self.toc)
        tag = f'<div class="tag">{e(self.tagline)}</div>' if self.tagline else ""
        # Vue d'ensemble à grands numéros : seulement pour les documents longs (7 chapitres ou plus), pour ne pas
        # ajouter une page aux documents courts dont la table détaillée tient déjà sur une page.
        overview = (f'<section class="overview"><div class="kick">Vue d\'ensemble</div><h1>Sommaire</h1><div class="ov">{ov}</div></section>'
                    if len(self.chapters) >= 7 else "")
        toc_kick = "Table des matières détaillée" if overview else "Sommaire"
        return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>{e(self.title)}</title>
<meta name="a41-layout" content="presentation"><meta name="a41-version" content="{e(version)}">
<meta name="a41-short" content="{e(self.short)}"><meta name="a41-tagline" content="{e(self.tagline or self.short)}">
<style>{CSS}</style></head><body>
<section class="cover"><div class="brand">ARCHIPEL 41</div>
<div class="line">Documentation · Logiciel de gestion d'agence d'architecture · Version {e(version)}</div>
{_cover_drawing()}
<h1>{e(self.title)}</h1><div class="caps">Application web et application Windows</div>
<div class="sub">{e(self.subtitle)}</div>{tag}
<div class="meta">Archipel41 · {e(self.short)}<code>Version {e(version)} · {e(date)}</code></div></section>
<main class="body">
{overview}
<nav class="toc"><div class="kick">{toc_kick}</div>{"" if overview else "<h1>Sommaire</h1>"}<ol>{toc}</ol></nav>
{body}
</main>
</body></html>"""
