import { FileText, Download } from "lucide-react";
import { useState } from "react";
import { api, download } from "../lib/api";
import { canModule, useApi, useApp } from "../lib/app";
import { dateTimeFr } from "../lib/format";
import { Card, Empty, Field, Notice, PageHeader, Select } from "../components/ui";

// module dont relève le contenu de chaque type de rapport (mêmes règles que le serveur, routers/reports.py) : un module
// fermé (« Aucun accès ») rend le type indisponible, il n'est donc pas proposé
const KINDS = [
  { code: "devis", module: "devis", label: "Rapport d'analyse des devis", needs: "comparison", desc: "Synthèse des offres, tableau comparatif coloré, contrôle CCTP, conclusion argumentée." },
  { code: "analyse_generale", module: "devis", label: "Rapport général d'analyse des offres", needs: "project", desc: "17 parties : budgets plancher et probable, lots, entreprises, prix unitaires, manques, risques, scénarios ; chaque remarque renvoie à sa source." },
  { code: "analyse_lot", module: "devis", label: "Rapport d'analyse d'un lot", needs: "lot", desc: "Montants comparés, poste par poste, écarts de prix, prestations non chiffrées, réserves, recommandation argumentée." },
  { code: "technique_lot", module: "devis", label: "Rapport technique d'un lot", needs: "lot", desc: "18 parties : CCTP, caractéristiques, matériaux, performances, quantités, mise en œuvre, conclusion technique." },
  { code: "synthese_moa", module: "devis", label: "Synthèse pour le maître d'ouvrage", needs: "project", desc: "Du moins-disant au budget probable, décision par lot, synthèse par entreprise, prochaines étapes." },
  { code: "courriers", module: "devis", label: "Courriers de questions aux entreprises", needs: "project", desc: "Un courrier par entreprise, regroupant ses questions sur tous ses lots, avec la référence de chaque observation." },
  { code: "urbanisme", module: "terrain", label: "Rapport urbanistique et de faisabilité", needs: "analysis", desc: "Zonage, servitudes, risques, extraits du règlement, indicateurs, sources et incertitudes." },
  { code: "chantier", module: "projets", label: "Rapport de chantier", needs: "project", desc: "Planning, avancement attendu/réel, retards, lots et entreprises, incidents." },
  { code: "compte_rendu", module: "agenda", label: "Compte rendu de réunion", needs: "event", desc: "Objet, participants, ordre du jour, compte rendu, documents associés." },
  { code: "financier", module: "finances", label: "Rapport financier", needs: "project", desc: "Budgets, marchés, TS, facturation, paiements, écarts par lot, alertes." },
  { code: "synthese", module: "projets", label: "Synthèse de projet", needs: "project", desc: "Fiche projet, phases, devis, finances et chantier en un seul document." },
];
const FORMATS = [{ value: "pdf", label: "PDF" }, { value: "xlsx", label: "Excel (XLSX)" }, { value: "docx", label: "Word (DOCX)" }, { value: "csv", label: "CSV" }];

export default function Reports() {
  const { projectId, projects, perms, toast, toastError } = useApp();
  const kinds = KINDS.filter((x) => canModule(perms, x.module));
  // le rapport est classé dans les documents de l'opération ; sans le module Documents, il se génère et se télécharge
  // d'ici (download_url : module Rapports et module d'origine, contrôlés par le serveur — audit de mission B41)
  const docs = canModule(perms, "documents");
  const [kind, setKind] = useState(() => (kinds.some((x) => x.code === "synthese") ? "synthese" : kinds[0]?.code || ""));
  const [fmt, setFmt] = useState("pdf");
  const [pid, setPid] = useState(projectId || "");
  const [target, setTarget] = useState("");
  const [entreprise, setEntreprise] = useState("");
  const [busy, setBusy] = useState(false);
  const k = kinds.find((x) => x.code === kind) || kinds[0] || { code: "", module: "", label: "", needs: "project", desc: "" };
  const cmps = useApi<any[]>(k.needs === "comparison" ? `/api/comparisons${pid ? `?project_id=${pid}` : ""}` : null, [kind]);
  const analyses = useApi<any[]>(k.needs === "analysis" ? "/api/urbanisme/analyses" : null, [kind]);
  const events = useApi<any[]>(k.needs === "event" ? `/api/events${pid ? `?project_id=${pid}` : ""}` : null, [kind]);
  const lots = useApi<any[]>(k.needs === "lot" && pid ? `/api/lots?project_id=${pid}` : null, [kind, pid]);
  const quotes = useApi<any[]>(kind === "courriers" && pid ? `/api/quotes?project_id=${pid}` : null, [kind, pid]);
  const companies = [...new Set((quotes.data || []).map((q) => q.company_name).filter(Boolean))].sort((a, b) => a.localeCompare(b, "fr"));
  const list = useApi<any[]>(`/api/reports${pid ? `?project_id=${pid}` : ""}`);
  const options = k.needs === "comparison" ? (cmps.data || []).map((c) => ({ value: c.id, label: c.title }))
    : k.needs === "analysis" ? (analyses.data || []).map((a) => ({ value: a.id, label: a.label || a.query }))
    : k.needs === "event" ? (events.data || []).map((e) => ({ value: e.id, label: `${new Date(e.start).toLocaleDateString("fr-FR")} – ${e.title}` }))
    : k.needs === "lot" ? (lots.data || []).map((l) => ({ value: l.id, label: `Lot ${l.code} – ${l.name}` })) : [];
  const ready = k.needs === "project" ? !!pid : k.needs === "lot" ? !!pid && !!target : !!target;
  const gen = async () => {
    setBusy(true);
    try {
      const body: any = { kind, fmt };
      if (k.needs === "project") body.project_id = pid;
      if (k.needs === "comparison") body.comparison_id = target;
      if (k.needs === "analysis") body.analysis_id = target;
      if (k.needs === "event") body.event_id = target;
      if (k.needs === "lot") { body.project_id = pid; body.lot_id = target; }
      if (kind === "courriers" && entreprise) body.entreprise = entreprise;
      const r = await api.call("POST", "/api/reports", body);
      toast(docs ? "Rapport généré et classé dans les documents." : "Rapport généré.");
      await download(r.download_url);
      list.reload();
    } catch (e) { toastError(e); } finally { setBusy(false); }
  };
  return (
    <div>
      <PageHeader title="Rapports" icon={<FileText size={22} />} subtitle="Rapports PDF, XLSX, DOCX et CSV aux couleurs de l'agence." />
      <div className="grid lg:grid-cols-[1fr_380px] gap-6">
        <div className="grid sm:grid-cols-2 gap-3">{!kinds.length && <div className="sm:col-span-2"><Empty title="Aucun type de rapport disponible">Chaque rapport reprend le contenu d'un module (projets, devis, finances, agenda, terrain) ; aucun ne fait partie de vos accès.</Empty></div>}{kinds.map((x) => (
          <button key={x.code} onClick={() => { setKind(x.code); setTarget(""); setEntreprise(""); }} className={`card p-4 text-left transition ${kind === x.code ? "ring-2 ring-sage" : "hover:border-sage"}`}>
            <div className="font-medium text-sm">{x.label}</div><div className="text-xs text-muted mt-1">{x.desc}</div></button>))}</div>
        <Card title="Paramètres du rapport">
          <div className="space-y-3">
            {!docs && <Notice>Un rapport est classé dans les documents de l'opération. Le module « Documents » ne fait pas partie de vos accès : vous générez et téléchargez vos rapports depuis cet écran.</Notice>}
            <Field label="Projet"><Select value={pid} onChange={(v) => { setPid(v); setTarget(""); setEntreprise(""); }} placeholder="— Tous —" options={projects.map((p) => ({ value: p.id, label: `${p.code} – ${p.name}` }))} /></Field>
            {k.needs !== "project" && <Field label={k.needs === "comparison" ? "Comparatif" : k.needs === "analysis" ? "Analyse urbanistique" : k.needs === "lot" ? "Lot" : "Rendez-vous"}>
              <Select value={target} onChange={setTarget} placeholder="— Choisir —" options={options} /></Field>}
            {k.needs !== "project" && !options.length && <Notice>{k.needs === "comparison" ? "Aucun comparatif : comparez d'abord des devis." : k.needs === "analysis" ? "Aucune analyse : lancez une recherche dans Urbanisme." : k.needs === "lot" ? (pid ? "Aucun lot pour ce projet." : "Choisissez d'abord le projet.") : "Aucun rendez-vous pour ce projet."}</Notice>}
            {kind === "courriers" && pid && <Field label="Entreprise"><Select value={entreprise} onChange={setEntreprise} placeholder="— Toutes, un courrier chacune —" options={companies.map((c) => ({ value: c, label: c }))} /></Field>}
            {(k.needs === "project" && !pid && ["analyse_generale", "synthese_moa", "courriers"].includes(kind)) && <Notice>Choisissez le projet dont les offres ont été comparées.</Notice>}
            <Field label="Format"><Select value={fmt} onChange={setFmt} options={FORMATS} /></Field>
            <button className="btn-primary w-full" disabled={!ready || busy || !perms.write || !k.code} onClick={gen}><Download size={15} /> {busy ? "Génération…" : "Générer et télécharger"}</button>
          </div>
        </Card>
      </div>
      <div className="mt-6"><Card title="Rapports générés" pad={false}>
        {!list.data?.length ? <Empty title="Aucun rapport généré" /> : <table className="table"><thead><tr><th>Titre</th><th>Format</th><th>Date</th><th /></tr></thead>
          <tbody>{list.data.map((r) => <tr key={r.id}><td>{r.title}</td><td className="uppercase text-xs">{r.fmt}</td><td className="text-muted">{dateTimeFr(r.created_at)}</td>
            <td><button className="btn-ghost p-1" onClick={() => download(r.download_url).catch(toastError)} aria-label="Télécharger"><Download size={15} /></button></td></tr>)}</tbody></table>}
      </Card></div>
    </div>
  );
}
