import { useEffect, useState } from "react";
import { Eye, EyeOff, ShieldCheck, Sparkles } from "lucide-react";
import { api } from "../lib/api";
import { useApp } from "../lib/app";
import { ErrorBox, Field, Notice } from "../components/ui";
import logo from "../logo.svg";

declare const __APP_VERSION__: string;

function Shell({ children, title, subtitle }: { children: React.ReactNode; title: string; subtitle: string }) {
  return (
    <div className="min-h-full grid lg:grid-cols-2">
      <div className="hidden lg:flex flex-col justify-between bg-forest text-white p-12 dark:text-bg">
        <div className="flex items-center gap-3">
          <img src={logo} className="h-10 w-10" alt="" />
          <span className="tracking-[0.25em] font-semibold">ARCHIPEL41</span>
        </div>
        <div>
          <p className="text-3xl font-light leading-snug max-w-md">Le logiciel de gestion des agences d'architecture.</p>
          <p className="mt-4 text-white/70 max-w-md text-sm dark:text-bg/70">Projets, chantiers, devis, urbanisme, planning, finances et documents – réunis, analysés et sécurisés.</p>
        </div>
        <p className="text-xs text-white/50 dark:text-bg/60">Version {__APP_VERSION__} · Données hébergées par votre agence</p>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-md">
          <div className="lg:hidden flex items-center gap-2 mb-8"><img src={logo} className="h-9 w-9" alt="" /><span className="tracking-[0.25em] font-semibold text-forest">ARCHIPEL41</span></div>
          <h1 className="text-2xl font-semibold">{title}</h1>
          <p className="text-sm text-muted mt-1 mb-6">{subtitle}</p>
          {children}
        </div>
      </div>
    </div>
  );
}

type Mode = "compte" | "invite";

function Login({ hasDemo, demoLogin, demoEnv, desktop, onSetup }: { hasDemo: boolean; demoLogin?: string | null; demoEnv?: boolean; desktop?: boolean; onSetup?: () => void }) {
  const { login } = useApp();
  // Un seul formulaire pour les comptes : le serveur connaît le rôle (administrateur ou collaborateur), la personne n'a pas
  // à le choisir. L'accès invité (code d'invitation, sans compte) reste à part, derrière un lien.
  const [mode, setMode] = useState<Mode>(() => (new URLSearchParams(window.location.search).get("invitation") ? "invite" : "compte"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [voir, setVoir] = useState(false);
  const [totp, setTotp] = useState("");
  const [remember, setRemember] = useState(false);
  const [needTotp, setNeedTotp] = useState(false);
  const [code, setCode] = useState(() => new URLSearchParams(window.location.search).get("invitation") || "");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setErr(null);
    try {
      if (mode === "invite") {
        const r = await api.call("POST", "/api/guest/redeem", { code });
        await login(r.token);
      } else {
        const r = await api.call("POST", "/api/auth/login", { email: email.trim(), password, remember, ...(needTotp ? { totp } : {}) });
        await login(r.token);
      }
    } catch (e: any) {
      if (e?.data?.detail?.code === "totp_requis") { setNeedTotp(true); setErr(null); return; }
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  // Format du code : XXXX-XXXX-XXXX (saisie tolérante : minuscules, espaces, sans tirets)
  const fmtCode = (v: string) => {
    const raw = v.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 12);
    return raw.match(/.{1,4}/g)?.join("-") || "";
  };
  const changer = (m: Mode) => { setMode(m); setErr(null); };
  return (
    <Shell title={mode === "invite" ? "Accès invité" : "Connexion"}
      subtitle={mode === "invite" ? "Vous avez reçu un code d'invitation de l'agence." : "Votre espace de travail : projets, documents, agenda et tâches."}>
      <form onSubmit={submit} className="space-y-4">
        {mode === "invite" ? (
          <>
            <Field label="Code d'invitation" hint="12 caractères, au format XXXX-XXXX-XXXX, transmis par l'agence.">
              <input className="input text-center tracking-[0.25em] font-mono text-lg uppercase" autoComplete="one-time-code" required value={code}
                onChange={(e) => setCode(fmtCode(e.target.value))} placeholder="XXXX-XXXX-XXXX" aria-label="Code d'invitation" /></Field>
            <ErrorBox error={err} />
            <button className="btn-primary w-full" disabled={busy || code.replace(/-/g, "").length !== 12}>{busy ? "Vérification…" : "Accéder en tant qu'invité"}</button>
            <p className="text-xs text-muted">Un accès invité est limité dans le temps et ne donne accès qu'aux éléments que l'agence a choisi de partager.</p>
            <button type="button" className="text-sm text-sage hover:underline" onClick={() => changer("compte")}>← Se connecter avec un compte de l'agence</button>
          </>
        ) : (
          <>
            <Field label="Adresse e-mail"><input className="input" type="email" autoComplete="username" required aria-invalid={!!err || undefined} value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
            {/* champ écrit hors de <Field> (qui est un <label>) : le bouton « afficher » ne doit pas entrer dans le nom du champ */}
            <div><label htmlFor="connexion-mdp" className="label">Mot de passe</label>
              <span className="relative block">
                <input id="connexion-mdp" className="input pr-11" type={voir ? "text" : "password"} autoComplete="current-password" required aria-invalid={!!err || undefined} value={password} onChange={(e) => setPassword(e.target.value)} />
                <button type="button" className="absolute inset-y-0 right-0 w-11 flex items-center justify-center text-muted hover:text-ink rounded-r-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage/40"
                  aria-label={voir ? "Masquer le mot de passe" : "Afficher le mot de passe"} aria-pressed={voir} title={voir ? "Masquer le mot de passe" : "Afficher le mot de passe"}
                  onClick={() => setVoir(!voir)}>{voir ? <EyeOff size={16} aria-hidden /> : <Eye size={16} aria-hidden />}</button>
              </span></div>
            {needTotp && <Field label="Code de double authentification" hint="Code à 6 chiffres affiché par votre application d'authentification.">
              <input className="input text-center tracking-[0.3em] font-mono text-lg" inputMode="numeric" autoComplete="one-time-code" autoFocus required maxLength={7}
                value={totp} onChange={(e) => setTotp(e.target.value.replace(/[^0-9]/g, "").slice(0, 6))} aria-label="Code de double authentification" /></Field>}
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
              Rester connecté sur ce poste (30 jours)</label>
            <ErrorBox error={err} />
            <button className="btn-primary w-full" disabled={busy}>{busy ? "Connexion…" : "Se connecter"}</button>
            <p className="text-xs text-muted" data-testid="aide-mot-de-passe">Mot de passe oublié : un administrateur le réinitialise depuis Équipe › Collaborateurs.
              {desktop ? " Administrateur seul sur ce poste : menu Démarrer › « Archipel41 – Réinitialiser un mot de passe »." : ""}
              {" "}Ne cochez pas « Rester connecté » sur un poste partagé.</p>
            <div className="border-t border-line pt-3"><button type="button" className="text-sm text-sage hover:underline" onClick={() => changer("invite")}>J'ai un code d'invitation</button></div>
            {onSetup && <button type="button" className="btn-secondary w-full" onClick={onSetup}>Créer mon agence réelle</button>}
            {demoEnv ? <p className="text-xs text-muted" data-testid="demo-env">Environnement de <b>démonstration</b> (données fictives, base séparée) : identifiants dans le fichier IDENTIFIANTS-DEMO.txt du dossier de démonstration.</p>
              : hasDemo && demoLogin && <p className="text-xs text-muted">Espace de démonstration disponible : compte <b>{demoLogin}</b> avec le mot de passe choisi lors de sa création.</p>}
          </>
        )}
      </form>
    </Shell>
  );
}

function Setup() {
  const { login } = useApp();
  const [f, setF] = useState({ agency_name: "", agency_siret: "", agency_address: "", admin_name: "", admin_email: "", admin_password: "", confirm: "" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [demoPw, setDemoPw] = useState("");
  const [tab, setTab] = useState<"agence" | "demo">("agence");
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    if (f.admin_password !== f.confirm) return setErr("Les deux mots de passe ne correspondent pas.");
    setBusy(true);
    try {
      const { confirm, ...payload } = f;
      const r = await api.call("POST", "/api/setup", { ...payload, agency_siret: payload.agency_siret || null, agency_address: payload.agency_address || null });
      await login(r.token);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  const demo = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await api.call("POST", "/api/demo", { password: demoPw });
      const r = await api.call("POST", "/api/auth/login", { email: "demo@archipel41.demo", password: demoPw });
      await login(r.token);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Shell title="Bienvenue dans Archipel41" subtitle="Première ouverture : créez votre agence et le compte administrateur.">
      <div className="flex gap-2 mb-5">
        <button className={tab === "agence" ? "btn-primary" : "btn-secondary"} onClick={() => setTab("agence")}><ShieldCheck size={15} /> Créer mon agence</button>
        <button className={tab === "demo" ? "btn-primary" : "btn-secondary"} onClick={() => setTab("demo")}><Sparkles size={15} /> Explorer la démonstration</button>
      </div>
      {tab === "agence" ? (
        <form onSubmit={submit} className="space-y-3">
          <Field label="Nom de l'agence *"><input className="input" required value={f.agency_name} onChange={set("agency_name")} placeholder="Atelier …" /></Field>
          <div className="grid sm:grid-cols-2 gap-3">
            <Field label="SIRET"><input className="input" value={f.agency_siret} onChange={set("agency_siret")} /></Field>
            <Field label="Adresse"><input className="input" value={f.agency_address} onChange={set("agency_address")} /></Field>
          </div>
          <hr className="border-line my-2" />
          <Field label="Nom de l'administrateur *"><input className="input" required value={f.admin_name} onChange={set("admin_name")} /></Field>
          <Field label="E-mail de l'administrateur *"><input className="input" type="email" required value={f.admin_email} onChange={set("admin_email")} /></Field>
          <div className="grid sm:grid-cols-2 gap-3">
            <Field label="Mot de passe *" hint="10 caractères minimum, 3 types (minuscules, majuscules, chiffres, symboles)">
              <input className="input" type="password" required value={f.admin_password} onChange={set("admin_password")} autoComplete="new-password" /></Field>
            <Field label="Confirmation *"><input className="input" type="password" required value={f.confirm} onChange={set("confirm")} autoComplete="new-password" /></Field>
          </div>
          <ErrorBox error={err} />
          <button className="btn-primary w-full" disabled={busy}>{busy ? "Création…" : "Créer l'agence et me connecter"}</button>
        </form>
      ) : (
        <form onSubmit={demo} className="space-y-3">
          <Notice tone="warn">L'espace de démonstration est une <b>agence fictive séparée</b> (projet « Maison Lambert », devis, planning, rendez-vous…). Il ne mélange jamais ses données avec les vôtres ; vous pourrez créer votre agence réelle ensuite.</Notice>
          <Field label="Mot de passe des comptes de démonstration" hint="Il protège les comptes demo@archipel41.demo et ses collaborateurs fictifs.">
            <input className="input" type="password" required value={demoPw} onChange={(e) => setDemoPw(e.target.value)} autoComplete="new-password" />
          </Field>
          <ErrorBox error={err} />
          <button className="btn-primary w-full" disabled={busy}>{busy ? "Préparation de la démonstration…" : "Créer l'espace de démonstration"}</button>
        </form>
      )}
    </Shell>
  );
}

/** Mot de passe fixé par un administrateur (création ou réinitialisation) : la personne choisit le sien avant d'accéder
 *  à l'application. Le serveur refuse de toute façon les autres requêtes tant que ce n'est pas fait. */
export function ForcePasswordChange() {
  const { user, refreshMe, logout } = useApp();
  const [f, setF] = useState({ current_password: "", new_password: "", confirm: "" });
  const [err, setErr] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (f.new_password !== f.confirm) return setErr(new Error("Les deux saisies du nouveau mot de passe sont différentes."));
    setBusy(true); setErr(null);
    try { await api.call("POST", "/api/auth/change-password", { current_password: f.current_password, new_password: f.new_password }); await refreshMe(); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return (
    <div className="min-h-full flex items-center justify-center p-6">
      <form onSubmit={submit} className="card w-full max-w-md p-7 space-y-4">
        <img src={logo} alt="" className="h-9 w-9" />
        <div><h1 className="text-2xl font-semibold tracking-tight">Choisissez votre mot de passe</h1>
          <p className="text-sm text-muted mt-1">Bonjour {user?.full_name}. Votre mot de passe a été fixé par un administrateur : remplacez-le par un mot de passe que vous seul connaissez.</p></div>
        <ErrorBox error={err} />
        <Field label="Mot de passe reçu"><input className="input" type="password" autoComplete="current-password" required value={f.current_password} onChange={(e) => setF({ ...f, current_password: e.target.value })} /></Field>
        <Field label="Nouveau mot de passe" hint="10 caractères au moins, mêlant trois types parmi : minuscules, majuscules, chiffres, caractères spéciaux."><input className="input" type="password" autoComplete="new-password" required value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} /></Field>
        <Field label="Confirmation"><input className="input" type="password" autoComplete="new-password" required value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} /></Field>
        <div className="flex gap-2 pt-1"><button className="btn-primary flex-1" disabled={busy}>Enregistrer et continuer</button><button type="button" className="btn-secondary" onClick={logout}>Se déconnecter</button></div>
      </form>
    </div>
  );
}

export default function AuthGate() {
  const [status, setStatus] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [forceSetup, setForceSetup] = useState(false);
  const load = () => api.call("GET", "/api/setup/status").then((s) => { setErr(null); setStatus(s); }).catch((e) => setErr(e.message));
  useEffect(() => {
    load();
    // serveur injoignable (coupure réseau) : nouvel essai dès le retour de la connexion, sans recharger la page
    window.addEventListener("online", load);
    return () => window.removeEventListener("online", load);
  }, []);
  if (err) return <div className="p-10 max-w-lg mx-auto space-y-3"><ErrorBox error={`Impossible de joindre le serveur Archipel41 : ${err}`} />
    <p className="text-sm text-muted">Vos modifications non envoyées restent enregistrées sur cet appareil.</p>
    <button className="btn-secondary" onClick={load}>Réessayer</button></div>;
  if (!status) return null;
  if (status.needs_setup || forceSetup) return <Setup />;
  return <Login hasDemo={status.has_demo} demoLogin={status.demo_login} demoEnv={status.demo_environment} desktop={status.mode === "desktop"}
    onSetup={!status.has_real_agency && !status.demo_environment ? () => setForceSetup(true) : undefined} />;
}
