import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Cluster } from "./pages/Cluster";
import { Evaluation } from "./pages/Evaluation";
import { FaultLab } from "./pages/FaultLab";
import { IncidentDetail } from "./pages/IncidentDetail";
import { Incidents } from "./pages/Incidents";
import { Knowledge } from "./pages/Knowledge";
import { Login } from "./pages/Login";
import { EvidenceExplorer, Logs, Metrics, Traces } from "./pages/Observability";
import { Overview } from "./pages/Overview";
import { Settings } from "./pages/Settings";
import { getUser } from "./services/api";

function Protected({ children }: { children: JSX.Element }) {
  const location = useLocation();
  return getUser() ? children : <Navigate to="/login" replace state={{ from: location.pathname }} />;
}

export function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<Protected><Layout /></Protected>}>
          <Route path="/" element={<Overview />} />
          <Route path="/cluster" element={<Cluster />} />
          <Route path="/incidents" element={<Incidents status="open" />} />
          <Route path="/incidents/:id" element={<IncidentDetail />} />
          <Route path="/history" element={<Incidents status="resolved" />} />
          <Route path="/evidence" element={<EvidenceExplorer />} />
          <Route path="/metrics" element={<Metrics />} />
          <Route path="/logs" element={<Logs />} />
          <Route path="/traces" element={<Traces />} />
          <Route path="/knowledge" element={<Knowledge />} />
          <Route path="/fault-lab" element={<FaultLab />} />
          <Route path="/evaluation" element={<Evaluation />} />
          <Route path="/settings" element={<Settings />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
