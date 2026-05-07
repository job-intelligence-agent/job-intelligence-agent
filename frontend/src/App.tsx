import { useEffect, useState } from "react"
import { Routes, Route, NavLink, useLocation } from "react-router-dom"
import { AnimatePresence, motion } from "framer-motion"
import Upload from "./pages/Upload"
import Scan from "./pages/Scan"
import Results from "./pages/Results"
import SkillForecast from "./pages/SkillForecast"
import Gaps from "./pages/Gaps"
import History from "./pages/History"
import Trending from "./pages/Trending"
import Admin from "./pages/Admin"
import client from "./api/client"
import { LogoNav } from "./components/LogoNav"

function Icon({ d, size = 15 }: { d: string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round">
      <path d={d} />
    </svg>
  )
}

const ICONS: Record<string, string> = {
  upload:   "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12",
  scan:     "M21 21l-6-6m2-5a7 7 0 1 1-14 0 7 7 0 0 1 14 0",
  results:  "M9 17H7A5 5 0 0 1 7 7h2M15 7h2a5 5 0 1 1 0 10h-2M8 12h8",
  forecast: "M13 2L3 14h9l-1 8 10-12h-9l1-8z",
  gaps:     "M22 12h-4l-3 9L9 3l-3 9H2",
  trending: "M22 7l-9.5 9.5-5-5L1 17",
  history:  "M12 8v4l3 3m6-3a9 9 0 1 1-18 0 9 9 0 0 1 18 0",
  admin:    "M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 0 0 2.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 0 0 1.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 0 0-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 0 0-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 0 0-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 0 0-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 0 0 1.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z",
  bell:     "M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9M13.73 21a2 2 0 0 1-3.46 0",
}

const NAV_LINKS = [
  { to: "/",              icon: "upload",   label: "Upload",        exact: true },
  { to: "/scan",          icon: "scan",     label: "Scan" },
  { to: "/results",       icon: "results",  label: "Results" },
  { to: "/skill-forecast",icon: "forecast", label: "Skill Forecast" },
  { to: "/gaps",          icon: "gaps",     label: "Gaps" },
  { to: "/trending",      icon: "trending", label: "Trending" },
  { to: "/history",       icon: "history",  label: "History" },
  { to: "/admin",         icon: "admin",    label: "Admin" },
]

function NotifBell() {
  const [count, setCount] = useState(0)
  const [open, setOpen] = useState(false)
  const [alerts, setAlerts] = useState<any[]>([])

  useEffect(() => {
    client.get("/history/alerts").then(r => {
      const critical = (r.data as any[]).filter((a: any) => a.alert_level !== "info")
      setAlerts(critical.slice(0, 4))
      setCount(critical.length)
    }).catch(() => {})
  }, [])

  return (
    <div style={{ position: "relative", flexShrink: 0 }}>
      <button
        onClick={() => setOpen(o => !o)}
        style={{
          width: 32, height: 32, borderRadius: 6,
          background: "transparent", border: "1px solid var(--border)",
          display: "flex", alignItems: "center", justifyContent: "center",
          color: "var(--ink-3)", cursor: "pointer", position: "relative",
          transition: "border-color 0.12s",
        }}
        onMouseEnter={e => (e.currentTarget.style.borderColor = "var(--divider)")}
        onMouseLeave={e => (e.currentTarget.style.borderColor = "var(--border)")}
      >
        <Icon d={ICONS.bell} size={13} />
        {count > 0 && <div className="notif-dot" />}
      </button>
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, y: 6, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 6, scale: 0.95 }}
            transition={{ duration: 0.12 }}
            style={{
              position: "absolute", top: "calc(100% + 8px)", right: 0,
              width: 280, background: "var(--card)",
              border: "1px solid var(--divider)", borderRadius: 10,
              boxShadow: "0 16px 40px rgba(0,0,0,0.7)", zIndex: 100,
            }}
          >
            <div style={{ padding: "10px 14px 8px", borderBottom: "1px solid var(--border)" }}>
              <span style={{ fontSize: 12, fontWeight: 600, color: "var(--ink-2)" }}>
                Alerts{count > 0 ? ` (${count})` : ""}
              </span>
            </div>
            {alerts.length === 0 ? (
              <div style={{ padding: "16px 14px", textAlign: "center", color: "var(--ink-3)", fontSize: 12 }}>
                No alerts. Run 2+ scans.
              </div>
            ) : alerts.map((a, i) => (
              <div key={i} style={{
                padding: "9px 14px",
                borderBottom: i < alerts.length - 1 ? `1px solid var(--border)` : "none",
                display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8,
              }}>
                <div>
                  <div style={{ fontSize: 12, fontWeight: 600, color: "var(--ink-1)", marginBottom: 2 }}>{a.canonical_name}</div>
                  <div style={{ fontSize: 11, color: "var(--ink-3)" }}>{(a.message || "").slice(0, 55)}…</div>
                </div>
                <span style={{
                  fontSize: 11, fontFamily: "monospace", fontWeight: 600, flexShrink: 0,
                  color: (a.delta || 0) > 0 ? "var(--zone-future)" : "#ef4444",
                }}>
                  {(a.delta || 0) > 0 ? "+" : ""}{(a.delta || 0).toFixed(1)}%
                </span>
              </div>
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

function TopNav() {
  return (
    <nav className="topnav">
      {/* Logo */}
      <LogoNav />

      {/* Nav links */}
      <div className="topnav-links">
        {NAV_LINKS.map(n => (
          <NavLink
            key={n.to}
            to={n.to}
            end={n.exact}
            className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
          >
            <Icon d={ICONS[n.icon]} size={13} />
            {n.label}
          </NavLink>
        ))}
      </div>

      {/* Right side */}
      <NotifBell />
    </nav>
  )
}

export default function App() {
  const location = useLocation()
  return (
    <div style={{ minHeight: "100dvh", background: "var(--bg)" }}>
      <TopNav />
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={location.pathname}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.16, ease: "easeOut" }}
          className="page-content"
        >
          <Routes location={location}>
            <Route path="/"               element={<Upload />} />
            <Route path="/upload"         element={<Upload />} />
            <Route path="/scan"           element={<Scan />} />
            <Route path="/results"        element={<Results />} />
            <Route path="/skill-forecast" element={<SkillForecast />} />
            <Route path="/displacement"   element={<SkillForecast />} />
            <Route path="/gaps"           element={<Gaps />} />
            <Route path="/trending"       element={<Trending />} />
            <Route path="/history"        element={<History />} />
            <Route path="/admin"          element={<Admin />} />
          </Routes>
        </motion.div>
      </AnimatePresence>
    </div>
  )
}
