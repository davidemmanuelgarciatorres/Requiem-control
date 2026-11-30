import { Route, Routes } from 'react-router-dom';
import { NAV_ITEMS } from './app/navigation';
import { AppShell } from './components/layout/AppShell';
import { ForgotPasswordPage, InvitePage, ResetPasswordPage, VerifyEmailPage } from './features/auth/AccountFlows';
import { LoginPage } from './features/auth/LoginPage';
import { LegalPage } from './features/public/LegalPage';
import { RegisterPage } from './features/auth/RegisterPage';
import { RedirectIfAuthenticated, RequireAuth } from './features/auth/RequireAuth';
import { AgentsPage } from './features/agents/AgentsPage';
import { ExecutionPage } from './features/agents/ExecutionPage';
import { DashboardPage } from './features/dashboard/DashboardPage';
import { DataPage } from './features/data/DataPage';
import { DatasetPage } from './features/data/DatasetPage';
import { ImportReviewPage } from './features/data/ImportReviewPage';
import { DesignSystemPage } from './features/design-system/DesignSystemPage';
import { IntegrationsPage } from './features/integrations/IntegrationsPage';
import { ModulePage } from './features/modules/ModulePage';
import { NotFoundPage } from './features/modules/NotFoundPage';
import { ReportPage } from './features/reports/ReportPage';
import { ReportsPage } from './features/reports/ReportsPage';
import { AssistantPage } from './features/assistant/AssistantPage';
import { FinancePage } from './features/finance/FinancePage';
import { AutomationsPage } from './features/ops/AutomationsPage';
import { CustomersPage, EmailPage, InventoryPage } from './features/ops/OpsPages';
import { SettingsPage } from './features/settings/SettingsPage';
import { HelpPage, PlatformPage } from './features/help/HelpPage';
import { RealityPage } from './features/reality/RealityPage';
import { SimulationPage, SimulationsPage } from './features/reality/SimulationPages';
import { PlanPage, PlansPage } from './features/reality/PlanPages';
import { WorkbookRoute } from './features/spreadsheet/WorkbookPage';
import { WorkbooksPage } from './features/spreadsheet/WorkbooksPage';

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
