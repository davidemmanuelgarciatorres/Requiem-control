import { Route, Routes } from 'react-router-dom';
import { lazyPage } from './app/lazyPage';
import { NAV_ITEMS } from './app/navigation';
import { AppShell } from './components/layout/AppShell';
import { ForgotPasswordPage, InvitePage, ResetPasswordPage, VerifyEmailPage } from './features/auth/AccountFlows';
import { LoginPage } from './features/auth/LoginPage';
import { LegalPage } from './features/public/LegalPage';
import { RegisterPage } from './features/auth/RegisterPage';
import { RedirectIfAuthenticated, RequireAuth } from './features/auth/RequireAuth';
import { DashboardPage } from './features/dashboard/DashboardPage';
import { ModulePage } from './features/modules/ModulePage';
import { NotFoundPage } from './features/modules/NotFoundPage';

// Cada sección se descarga al abrirla (el panel y el acceso van en la carga inicial).
const AgentsPage = lazyPage(() => import('./features/agents/AgentsPage'), 'AgentsPage');
const ExecutionPage = lazyPage(() => import('./features/agents/ExecutionPage'), 'ExecutionPage');
const DataPage = lazyPage(() => import('./features/data/DataPage'), 'DataPage');
const DatasetPage = lazyPage(() => import('./features/data/DatasetPage'), 'DatasetPage');
const ImportReviewPage = lazyPage(() => import('./features/data/ImportReviewPage'), 'ImportReviewPage');
const DesignSystemPage = lazyPage(() => import('./features/design-system/DesignSystemPage'), 'DesignSystemPage');
const IntegrationsPage = lazyPage(() => import('./features/integrations/IntegrationsPage'), 'IntegrationsPage');
const ReportPage = lazyPage(() => import('./features/reports/ReportPage'), 'ReportPage');
const ReportsPage = lazyPage(() => import('./features/reports/ReportsPage'), 'ReportsPage');
const AssistantPage = lazyPage(() => import('./features/assistant/AssistantPage'), 'AssistantPage');
const FinancePage = lazyPage(() => import('./features/finance/FinancePage'), 'FinancePage');
const AutomationsPage = lazyPage(() => import('./features/ops/AutomationsPage'), 'AutomationsPage');
const CustomersPage = lazyPage(() => import('./features/ops/OpsPages'), 'CustomersPage');
const EmailPage = lazyPage(() => import('./features/ops/OpsPages'), 'EmailPage');
const InventoryPage = lazyPage(() => import('./features/ops/OpsPages'), 'InventoryPage');
const SettingsPage = lazyPage(() => import('./features/settings/SettingsPage'), 'SettingsPage');
const HelpPage = lazyPage(() => import('./features/help/HelpPage'), 'HelpPage');
const PlatformPage = lazyPage(() => import('./features/help/HelpPage'), 'PlatformPage');
const RealityPage = lazyPage(() => import('./features/reality/RealityPage'), 'RealityPage');
const SimulationPage = lazyPage(() => import('./features/reality/SimulationPages'), 'SimulationPage');
const SimulationsPage = lazyPage(() => import('./features/reality/SimulationPages'), 'SimulationsPage');
const PlanPage = lazyPage(() => import('./features/reality/PlanPages'), 'PlanPage');
const PlansPage = lazyPage(() => import('./features/reality/PlanPages'), 'PlansPage');
const WorkbookRoute = lazyPage(() => import('./features/spreadsheet/WorkbookPage'), 'WorkbookRoute');
const WorkbooksPage = lazyPage(() => import('./features/spreadsheet/WorkbooksPage'), 'WorkbooksPage');

export function AppRoutes() {
  return (
    <Routes>
      <Route path="login" element={<RedirectIfAuthenticated><LoginPage /></RedirectIfAuthenticated>} />
      <Route path="register" element={<RedirectIfAuthenticated><RegisterPage /></RedirectIfAuthenticated>} />
      <Route path="forgot-password" element={<RedirectIfAuthenticated><ForgotPasswordPage /></RedirectIfAuthenticated>} />
      <Route path="reset-password" element={<ResetPasswordPage />} />
      <Route path="verify-email" element={<VerifyEmailPage />} />
      <Route path="invite" element={<InvitePage />} />
      <Route path="privacy" element={<LegalPage kind="privacy" />} />
      <Route path="terms" element={<LegalPage kind="terms" />} />
      <Route element={<RequireAuth><AppShell /></RequireAuth>}>
        <Route index element={<DashboardPage />} />
        <Route path="agents" element={<AgentsPage />} />
        <Route path="agents/runs/:executionId" element={<ExecutionPage />} />
        <Route path="data" element={<DataPage />} />
        <Route path="data/import/:uploadId" element={<ImportReviewPage />} />
        <Route path="data/:datasetId" element={<DatasetPage />} />
        <Route path="sheets" element={<WorkbooksPage />} />
        <Route path="sheets/:id" element={<WorkbookRoute />} />
        <Route path="assistant" element={<AssistantPage />} />
        <Route path="reality" element={<RealityPage />} />
        <Route path="simulations" element={<SimulationsPage />} />
        <Route path="simulations/:simulationId" element={<SimulationPage />} />
        <Route path="plans" element={<PlansPage />} />
        <Route path="plans/:planId" element={<PlanPage />} />
        <Route path="finance" element={<FinancePage />} />
        <Route path="inventory" element={<InventoryPage />} />
        <Route path="customers" element={<CustomersPage />} />
        <Route path="email" element={<EmailPage />} />
        <Route path="automations" element={<AutomationsPage />} />
        <Route path="reports" element={<ReportsPage />} />
        <Route path="reports/:reportId" element={<ReportPage />} />
        <Route path="integrations" element={<IntegrationsPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="help" element={<HelpPage />} />
        <Route path="platform" element={<PlatformPage />} />
        {/* Catálogo interno de componentes: solo en desarrollo, nunca en la versión publicada. */}
        {import.meta.env.DEV && <Route path="design-system" element={<DesignSystemPage />} />}
        {NAV_ITEMS.filter((i) => i.module).map((i) => (
          <Route key={i.id} path={i.path.slice(1)} element={<ModulePage navId={i.id} moduleId={i.module!} />} />
        ))}
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
