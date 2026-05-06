import { Routes, Route, NavLink } from "react-router-dom";
import Upload from "./pages/Upload";
import Scan from "./pages/Scan";
import Results from "./pages/Results";
import Displacement from "./pages/Displacement";
import Gaps from "./pages/Gaps";
import History from "./pages/History";

export default function App() {
  return (
    <div className="min-h-screen bg-gray-950 text-gray-100">
      <nav className="border-b border-gray-800 px-6 py-3 flex gap-6 text-sm">
        <NavLink to="/" className="hover:text-white">Upload</NavLink>
        <NavLink to="/scan" className="hover:text-white">Scan</NavLink>
        <NavLink to="/results" className="hover:text-white">Results</NavLink>
        <NavLink to="/displacement" className="hover:text-white">Displacement</NavLink>
        <NavLink to="/gaps" className="hover:text-white">Gaps</NavLink>
        <NavLink to="/history" className="hover:text-white">History</NavLink>
      </nav>
      <main className="p-6">
        <Routes>
          <Route path="/" element={<Upload />} />
          <Route path="/scan" element={<Scan />} />
          <Route path="/results" element={<Results />} />
          <Route path="/displacement" element={<Displacement />} />
          <Route path="/gaps" element={<Gaps />} />
          <Route path="/history" element={<History />} />
        </Routes>
      </main>
    </div>
  );
}
