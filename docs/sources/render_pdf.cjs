/**
 * Rendu HTML → PDF (Chromium) en deux passes pour un sommaire paginé exact.
 *   node render_pdf.cjs document.html sortie.pdf "Titre courant" [swiss]
 * Passe 1 : rendu, puis repérage de la page de chaque titre (marqueurs invisibles « ZZ…ZZ »).
 * Passe 2 : injection des numéros de page dans le sommaire et rendu final.
 *
 * Présentation (layout.py, balise <meta name="a41-layout" content="presentation">) : la couverture est imprimée
 * seule, à fond perdu et sans en-tête ni pied ; le corps reçoit un en-tête et un pied au trait ; les deux sont
 * assemblés ensuite. La numérotation commence au sommaire.
 */
const { chromium } = require("playwright");
const { execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const [html, out, title, style] = process.argv.slice(2);
const PY = process.env.PYTHON || path.resolve(__dirname, "../../.venv/bin/python");
const esc = (s) => String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

const footerSwiss = `<div style="font-family:Inter,Helvetica,Arial,sans-serif;font-size:7px;color:#111;width:100%;padding:0 18mm;display:flex;justify-content:space-between;letter-spacing:.04em">
  <span><b>ARCHIPEL41</b>&nbsp;&nbsp;&nbsp;${esc(title)}</span><span><span class="pageNumber"></span></span></div>`;
const footerDefault = `<div style="font-family:Inter,Segoe UI,sans-serif;font-size:8px;color:#718578;width:100%;padding:0 16mm;display:flex;justify-content:space-between">
  <span>ARCHIPEL41 · ${esc(title)}</span><span>Page <span class="pageNumber"></span> / <span class="totalPages"></span></span></div>`;

function presentationTemplates(meta) {
  const caps = "letter-spacing:.2em;text-transform:uppercase;font-weight:700";
  const header = `<div style="width:100%;padding:8mm 20mm 0;font-family:Inter,Helvetica,Arial,sans-serif">
  <div style="display:flex;align-items:baseline;justify-content:space-between;border-bottom:.6px solid #9A9C9F;padding-bottom:1.6mm">
  <span style="flex:1;font-size:6.8px;color:#6B6E72;${caps}">${esc(meta.short)}</span>
  <span style="font-size:9px;color:#C9CACC;letter-spacing:.32em;font-weight:700">ARCHIPEL 41</span>
  <span style="flex:1;text-align:right;font-size:6.8px;color:#1F2124;${caps}">Version ${esc(meta.version)}</span></div></div>`;
  const footer = `<div style="width:100%;padding:0 20mm 7mm;font-family:Inter,Helvetica,Arial,sans-serif">
  <div style="display:flex;justify-content:space-between;align-items:baseline;border-top:.5px solid #D6D6D2;padding-top:2mm">
  <span style="font-size:7.2px;color:#6B6E72">${esc(meta.tagline)}</span>
  <span style="font-size:8.5px;color:#1F2124" class="pageNumber"></span></div></div>`;
  return { header, footer };
}

async function main() {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto("file://" + path.resolve(html), { waitUntil: "networkidle" });
  const meta = await page.evaluate(() => {
    const m = (n) => (document.querySelector(`meta[name="a41-${n}"]`) || {}).content || "";
    return { layout: m("layout"), version: m("version"), short: m("short"), tagline: m("tagline") };
  });
  const pres = meta.layout === "presentation";

  let opts;
  if (pres) {
    const t = presentationTemplates(meta);
    opts = { format: "A4", printBackground: true, displayHeaderFooter: true, headerTemplate: t.header, footerTemplate: t.footer,
             margin: { top: "22mm", bottom: "19mm", left: "20mm", right: "20mm" } };
  } else {
    opts = { format: "A4", printBackground: true, displayHeaderFooter: true, headerTemplate: "<div></div>",
             footerTemplate: style === "swiss" ? footerSwiss : footerDefault,
             margin: style === "swiss" ? { top: "18mm", bottom: "17mm", left: "18mm", right: "18mm" } : { top: "16mm", bottom: "16mm", left: "16mm", right: "16mm" } };
  }

  // Corps seul (la couverture est masquée en présentation)
  const hideCover = pres ? await page.addStyleTag({ content: "section.cover{display:none!important}" }) : null;
  const tmp = out + ".pass1.pdf";
  await page.pdf({ ...opts, path: tmp });
  const pages = JSON.parse(execFileSync(PY, ["-c", `
import json, re, sys
from pypdf import PdfReader
r = PdfReader(sys.argv[1]); found = {}
for i, p in enumerate(r.pages, 1):
    for a, b in re.findall(r"ZZ(s\\d+)(?:.(\\d+))?ZZ", (p.extract_text() or "")):
        found.setdefault(a + ("x" + b if b else ""), i)
print(json.dumps(found))`, tmp]).toString());
  await page.evaluate((pg) => {
    document.querySelectorAll("[data-toc]").forEach((el) => { el.textContent = pg[el.getAttribute("data-toc")] || ""; });
  }, pages);
  const body = pres ? out + ".body.pdf" : out;
  await page.pdf({ ...opts, path: body });
  fs.unlinkSync(tmp);

  if (pres) {
    // Couverture seule, sans marge, sans en-tête ni pied
    await hideCover.evaluate((n) => n.remove());
    await page.addStyleTag({ content: "main.body{display:none!important}" });
    const cover = out + ".cover.pdf";
    await page.pdf({ path: cover, format: "A4", printBackground: true, displayHeaderFooter: false, margin: { top: 0, bottom: 0, left: 0, right: 0 },
                     pageRanges: "1" });
    execFileSync(PY, ["-c", `
import sys
from pypdf import PdfWriter
w = PdfWriter()
for f in sys.argv[2:]:
    w.append(f)
w.write(sys.argv[1])`, out, cover, body]);
    fs.unlinkSync(cover);
    fs.unlinkSync(body);
  }
  await browser.close();
  console.log(`${out} : ${Object.keys(pages).length} titres paginés`);
}

main().catch((e) => { console.error(e); process.exit(1); });
