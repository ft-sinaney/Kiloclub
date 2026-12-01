import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Layout from "./components/Layout";
import { Spinner } from "./components/ui";
import Admin from "./pages/Admin";
import AiSettingsPage from "./pages/AiSettings";
import Camp from "./pages/Camp";
import Dashboard from "./pages/Dashboard";
import ExamDetail from "./pages/ExamDetail";
import Exams from "./pages/Exams";
import Login from "./pages/Login";
import Results from "./pages/Results";
import SheetReview from "./pages/SheetReview";
import Setup from "./pages/Setup";

export default function App() {
  const { user, loading } = useAuth();
  if (loading) return <Spinner label="Starting CoGrade" />;
  if (!user) return <Routes><Route path="*" element={<Login />} /></Routes>;
  const admin = user.role === "admin";
  const chair = user.role === "chairman";
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={admin ? <Admin /> : <Dashboard />} />
        {!admin && <Route path="exams" element={<Exams />} />}
        {!admin && <Route path="exams/:examId" element={<ExamDetail />} />}
        {!admin && <Route path="sheets/:sheetId" element={<SheetReview />} />}
        {!chair && <Route path="ai" element={<AiSettingsPage />} />}
        {chair && <Route path="results" element={<Results />} />}
        {chair && <Route path="team" element={<Camp />} />}
        {chair && <Route path="setup" element={<Setup />} />}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
