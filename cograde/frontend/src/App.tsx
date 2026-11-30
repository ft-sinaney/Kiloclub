import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Layout from "./components/Layout";
import { Spinner } from "./components/ui";
import Dashboard from "./pages/Dashboard";
import ExamDetail from "./pages/ExamDetail";
import Exams from "./pages/Exams";
import Login from "./pages/Login";
import Organisation from "./pages/Organisation";
import SheetReview from "./pages/SheetReview";

export default function App() {
  const { user, loading } = useAuth();
  if (loading) return <Spinner label="Starting CoGrade" />;
  if (!user) return <Routes><Route path="*" element={<Login />} /></Routes>;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="exams" element={<Exams />} />
        <Route path="exams/:examId" element={<ExamDetail />} />
        <Route path="sheets/:sheetId" element={<SheetReview />} />
        <Route path="organisation" element={<Organisation />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
