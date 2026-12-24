import { Fragment, type ReactNode } from "react";
import { Route, Routes, useParams } from "react-router-dom";
import { Layout, NotFound } from "./components/Layout";
import { ErrorBox, Spinner } from "./components/ui";
import { useApp } from "./lib/app";
import AuthGate, { ForcePasswordChange } from "./pages/Auth";
import Dashboard from "./pages/Dashboard";
import { ProjectDetail, ProjectsList } from "./pages/Projects";
import { QuotesPage, QuoteReview, ComparisonView } from "./pages/Quotes";
import Agenda from "./pages/Agenda";
import Planning from "./pages/Planning";
import Urbanisme from "./pages/Urbanisme";
import { AssistantPage } from "./pages/Assistant";
import Documents from "./pages/Documents";
import { Directory, ClientDetail, CompanyDetail } from "./pages/Directory";
import Finances from "./pages/Finances";
import Reports from "./pages/Reports";
import SettingsPage from "./pages/Settings";
import SearchPage from "./pages/Search";
import TeamPage from "./pages/Team";
import GuestApp from "./pages/Guest";
import Chantiers from "./pages/Chantiers";
import HistoryPage from "./pages/History";
import TerrainPage from "./pages/Terrain";
import { MeetingsPage, PilotagePage, ReservesPage, TasksPage, TransmittalsPage } from "./pages/Coordination";
import SharePortal from "./pages/SharePortal";
import { CommercialPage, EconomicsPage, HonorairesPage, TimePage, WorkloadPage } from "./pages/Erp";

/**
 * Route à paramètre : l'écran est remonté (état neuf) quand l'identifiant change. Sans cette clé, React réutilise
 * l'instance de /projets/A pour /projets/B (lien, notification, précédent / suivant) et la saisie en cours sur A
 * resterait affichée — puis serait enregistrée — sur B.
 */
function ParId({ children }: { children: ReactNode }) {
  const { id } = useParams();
  return <Fragment key={id}>{children}</Fragment>;
}

/** Lien d'accès externe (#/partage/<jeton>) : affiché sans compte, avant toute connexion. */
const shareToken = () => { const m = /^#\/partage\/([A-Za-z0-9_-]{20,})/.exec(window.location.hash); return m ? m[1] : null; };

export default function App() {
  const { user, loading, guest, bootError, refreshMe } = useApp();
  const token = shareToken();
  if (token) return <SharePortal token={token} />;
  if (loading) return <div className="h-full flex items-center justify-center"><Spinner label="Démarrage d'Archipel41…" /></div>;
  if (!user && bootError) return (
    <div className="h-full flex items-center justify-center p-6"><div className="max-w-md w-full space-y-3">
      <ErrorBox error={`Archipel41 ne peut pas joindre le serveur (${bootError}). Votre session est conservée.`} />
      <button className="btn-primary" onClick={() => { refreshMe(); }}>Réessayer</button>
    </div></div>
  );
  if (!user) return <AuthGate />;
  if (guest) return <GuestApp />;
  if (user.must_change_password) return <ForcePasswordChange />;
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/projets" element={<ProjectsList />} />
        <Route path="/projets/:id" element={<ParId><ProjectDetail /></ParId>} />
        <Route path="/devis" element={<QuotesPage />} />
        <Route path="/devis/:id" element={<ParId><QuoteReview /></ParId>} />
        <Route path="/comparatifs/:id" element={<ParId><ComparisonView /></ParId>} />
        <Route path="/agenda" element={<Agenda />} />
        <Route path="/planning" element={<Planning />} />
        <Route path="/urbanisme" element={<Urbanisme />} />
        <Route path="/terrain" element={<TerrainPage />} />
        <Route path="/chantiers" element={<Chantiers />} />
        <Route path="/taches" element={<TasksPage />} />
        <Route path="/pilotage" element={<PilotagePage />} />
        <Route path="/transmissions" element={<TransmittalsPage />} />
        <Route path="/reserves" element={<ReservesPage />} />
        <Route path="/reunions" element={<MeetingsPage />} />
        <Route path="/temps" element={<TimePage />} />
        <Route path="/charge" element={<WorkloadPage />} />
        <Route path="/commercial" element={<CommercialPage />} />
        <Route path="/honoraires" element={<HonorairesPage />} />
        <Route path="/pilotage-economique" element={<EconomicsPage />} />
        <Route path="/equipe" element={<TeamPage />} />
        <Route path="/historique" element={<HistoryPage />} />
        <Route path="/assistant" element={<AssistantPage />} />
        <Route path="/documents" element={<Documents />} />
        <Route path="/annuaire" element={<Directory />} />
        <Route path="/annuaire/clients/:id" element={<ParId><ClientDetail /></ParId>} />
        <Route path="/annuaire/entreprises/:id" element={<ParId><CompanyDetail /></ParId>} />
        <Route path="/finances" element={<Finances />} />
        <Route path="/rapports" element={<Reports />} />
        <Route path="/parametres" element={<SettingsPage />} />
        <Route path="/recherche" element={<SearchPage />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Layout>
  );
}
