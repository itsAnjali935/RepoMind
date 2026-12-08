import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "@/components/Layout";
import { RepoProvider } from "@/context/RepoContext";
import { AskCodebasePage } from "@/pages/AskCodebasePage";
import { BugInvestigatorPage } from "@/pages/BugInvestigatorPage";
import { EvaluationPage } from "@/pages/EvaluationPage";
import { OverviewPage } from "@/pages/OverviewPage";
import { RepositoryExplorerPage } from "@/pages/RepositoryExplorerPage";
import { SettingsPage } from "@/pages/SettingsPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      refetchOnWindowFocus: false,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <RepoProvider>
          <Layout>
            <Routes>
              <Route path="/" element={<OverviewPage />} />
              <Route path="/ask" element={<AskCodebasePage />} />
              <Route path="/investigator" element={<BugInvestigatorPage />} />
              <Route path="/explorer" element={<RepositoryExplorerPage />} />
              <Route path="/evaluation" element={<EvaluationPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Layout>
        </RepoProvider>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
