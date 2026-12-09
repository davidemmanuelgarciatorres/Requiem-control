import { lazy, Suspense } from 'react';
import { HashRouter, Route, Routes } from 'react-router-dom';
import Layout from './components/Layout';
import { Loading } from './components/States';
import { MetaProvider } from './lib/meta';
import Home from './pages/Home';
import NotFound from './pages/NotFound';

// Carga diferida: el teléfono descarga solo lo que se usa.
const ReportPage = lazy(() => import('./pages/ReportPage'));
const FollowupPage = lazy(() => import('./pages/FollowupPage'));
const DirectoryPage = lazy(() => import('./pages/DirectoryPage'));
const MapPage = lazy(() => import('./pages/MapPage'));
const VerifierPage = lazy(() => import('./pages/VerifierPage'));
const VerificationDetail = lazy(() => import('./pages/VerificationDetail'));
const DocumentsPage = lazy(() => import('./pages/DocumentsPage'));
const DocumentDetail = lazy(() => import('./pages/DocumentDetail'));
const TransparencyPage = lazy(() => import('./pages/TransparencyPage'));
const MethodologyPage = lazy(() => import('./pages/MethodologyPage'));
const StaffPage = lazy(() => import('./pages/StaffPage'));

export function AppRoutes() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Home />} />
          <Route path="reportar" element={<ReportPage />} />
          <Route path="seguimiento" element={<FollowupPage />} />
          <Route path="directorio" element={<DirectoryPage />} />
          <Route path="mapa" element={<MapPage />} />
          <Route path="verificador" element={<VerifierPage />} />
          <Route path="verificador/:slug" element={<VerificationDetail />} />
          <Route path="documentos" element={<DocumentsPage />} />
          <Route path="documentos/:id" element={<DocumentDetail />} />
          <Route path="transparencia" element={<TransparencyPage />} />
          <Route path="metodologia" element={<MethodologyPage />} />
          <Route path="equipo" element={<StaffPage />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </Suspense>
  );
}

export default function App() {
  return (
    <MetaProvider>
      <HashRouter>
        <AppRoutes />
      </HashRouter>
    </MetaProvider>
  );
}
