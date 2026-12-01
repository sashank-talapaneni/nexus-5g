import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import Audit from "./pages/Audit";
import Dashboard from "./pages/Dashboard";
import Diagnosis from "./pages/Diagnosis";
import Intelligence from "./pages/Intelligence";
import Sources from "./pages/Sources";
import Topology from "./pages/Topology";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="topology" element={<Topology />} />
        <Route path="diagnosis" element={<Diagnosis />} />
        <Route path="intelligence" element={<Intelligence />} />
        <Route path="sources" element={<Sources />} />
        <Route path="audit" element={<Audit />} />
        <Route path="*" element={<Dashboard />} />
      </Route>
    </Routes>
  );
}
