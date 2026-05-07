import { useState, useEffect } from "react"
import { motion, AnimatePresence } from "framer-motion"
import client from "../api/client"
import { Card, SectionHeader, AnimBar, NumberTicker } from "../components/ui"

interface Estimate {
  tokens_estimated: number
  cost_usd_estimated: number
  time_minutes_estimated: number
}

interface RateStatus {
  active_scans: number
  cooldown_remaining_seconds: number
  can_start_scan: boolean
}

const TIERS = [
  { tier: 20, label: "Quick", time: "~5 min", desc: "20 jobs · fast market pulse", icon: "⚡", color: "#4a90e2" },
  { tier: 50, label: "Standard", time: "~15 min", desc: "50 jobs · full source sweep", icon: "◎", color: "#34c759" },
  { tier: 100, label: "Deep", time: "~30 min", desc: "100 jobs · maximum coverage", icon: "◈", color: "#bf5af2" },
]

const SOURCES = [
  { id: "greenhouse",    label: "Greenhouse",   icon: "🌱" },
  { id: "lever",        label: "Lever",        icon: "⚙️" },
  { id: "linkedin",     label: "LinkedIn",     icon: "💼" },
  { id: "indeed",       label: "Indeed",       icon: "🔍" },
  { id: "glassdoor",    label: "Glassdoor",    icon: "🚪" },
  { id: "ziprecruiter", label: "ZipRecruiter", icon: "📮" },
  { id: "google",       label: "Google Jobs",  icon: "🔎" },
  { id: "naukri",       label: "Naukri",       icon: "🌏" },
]

const STAGES: Record<string, { label: string; pct: number; icon: string }> = {
  init:                 { label: "Initialising",         pct: 3,   icon: "◎" },
  scraping:             { label: "Scraping job boards",  pct: 15,  icon: "⟳" },
  processing:           { label: "Deduplicating",        pct: 40,  icon: "◈" },
  extracting_skills:    { label: "Extracting skills",    pct: 55,  icon: "◇" },
  scoring_displacement: { label: "Scoring AI risk",      pct: 68,  icon: "⚡" },
  gap_analysis:         { label: "Analysing gaps",       pct: 82,  icon: "△" },
  building_report:      { label: "Building report",      pct: 93,  icon: "◻" },
  completed:            { label: "Complete",             pct: 100, icon: "✓" },
}

function stageInfo(stage: string | undefined, status: string | null, jobs: number, tier: number) {
  if (status === "completed") return STAGES.completed
  if (status === "failed") return { label: "Failed", pct: 0, icon: "✕" }
  if (!stage) return { label: "Starting…", pct: 1, icon: "◎" }
  const cfg = STAGES[stage]
  if (!cfg) return { label: stage, pct: 0, icon: "◎" }
  if (stage === "scraping" && tier > 0) {
    const sp = Math.min(jobs / tier, 1)
    const pct = Math.round(cfg.pct + sp * (STAGES.processing.pct - cfg.pct - 1))
    return { label: cfg.label, pct, icon: cfg.icon }
  }
  return cfg
}

// ─── Pipeline stage viz ───────────────────────────────────────────────────────
function PipelineViz({ currentStage, status }: { currentStage?: string; status: string | null }) {
  const stages = Object.entries(STAGES).filter(([k]) => k !== "completed")
  const currentIdx = stages.findIndex(([k]) => k === currentStage)

  return (
    <div style={{ display: "flex", alignItems: "center", gap: 0, overflowX: "auto", padding: "4px 0" }}>
      {stages.map(([key, s], i) => {
        const done = i < currentIdx || status === "completed"
        const active = i === currentIdx && status !== "completed" && status !== "failed"
        return (
          <div key={key} style={{ display: "flex", alignItems: "center", flexShrink: 0 }}>
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 4 }}>
              <motion.div
                animate={active ? { scale: [1, 1.15, 1], boxShadow: ["0 0 0px rgba(74,144,226,0)", "0 0 12px rgba(74,144,226,0.5)", "0 0 0px rgba(74,144,226,0)"] } : {}}
                transition={active ? { repeat: Infinity, duration: 1.8 } : {}}
                style={{
                  width: 28, height: 28, borderRadius: "50%", fontSize: 12,
                  display: "flex", alignItems: "center", justifyContent: "center",
                  background: done ? "var(--ap-green)" : active ? "var(--ap-blue)" : "var(--surface-3)",
                  color: done || active ? "#fff" : "var(--ink-4)",
                  border: `1px solid ${done ? "transparent" : active ? "rgba(74,144,226,0.5)" : "var(--border)"}`,
                  transition: "all 0.3s ease",
                }}
              >
                {done ? "✓" : s.icon}
              </motion.div>
              <span style={{
                fontSize: 9, color: active ? "var(--ap-blue)" : done ? "var(--ap-green)" : "var(--ink-4)",
                fontWeight: 600, textAlign: "center", maxWidth: 52, textTransform: "uppercase", letterSpacing: "0.06em",
              }}>{s.label}</span>
            </div>
            {i < stages.length - 1 && (
              <div style={{
                width: 32, height: 1, margin: "0 2px", marginBottom: 18,
                background: i < currentIdx || status === "completed"
                  ? "var(--ap-green)" : "var(--border)",
                transition: "background 0.4s ease",
              }} />
            )}
          </div>
        )
      })}
    </div>
  )
}

// ─── Main page ────────────────────────────────────────────────────────────────
export default function Scan() {
  const [tier, setTier] = useState(50)
  const [role, setRole] = useState(() => localStorage.getItem("jia_role_target") || "")
  const [roleSource] = useState(() => localStorage.getItem("jia_role_target_source") || "current_background")
  const [sources, setSources] = useState(["greenhouse", "lever", "linkedin", "indeed", "glassdoor", "ziprecruiter", "google", "naukri"])
  const [estimate, setEstimate] = useState<Estimate | null>(null)
  const [rateStatus, setRateStatus] = useState<RateStatus | null>(null)
  const [scanId, setScanId] = useState<number | null>(() => {
    const s = localStorage.getItem("jia_active_scan_id")
    return s ? parseInt(s) : null
  })
  const [scanStatus, setScanStatus] = useState<string | null>(() =>
    localStorage.getItem("jia_active_scan_status")
  )
  const [jobsProcessed, setJobsProcessed] = useState(0)
  const [currentStage, setCurrentStage] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)

  // On mount, if we have a stored scan that's not terminal, fetch its current status
  useEffect(() => {
    const storedId = localStorage.getItem("jia_active_scan_id")
    const storedStatus = localStorage.getItem("jia_active_scan_status")
    if (storedId && storedStatus && !["completed", "failed", "cancelled"].includes(storedStatus)) {
      client.get(`/scan/${storedId}/status`).then(r => {
        setScanStatus(r.data.status)
        setJobsProcessed(r.data.total_jobs_processed || 0)
        setCurrentStage(r.data.source_progress?.current_stage)
        localStorage.setItem("jia_active_scan_status", r.data.status)
      }).catch(() => {})
    }
  }, [])

  useEffect(() => {
    client.get(`/scan/estimate?tier=${tier}`).then(r => setEstimate(r.data)).catch(() => {})
  }, [tier])

  useEffect(() => {
    const load = () => client.get("/scan/status").then(r => setRateStatus(r.data)).catch(() => {})
    load()
    const iv = setInterval(load, 5000)
    return () => clearInterval(iv)
  }, [])

  useEffect(() => {
    if (!scanId || ["completed", "failed", "cancelled"].includes(scanStatus || "")) return
    const iv = setInterval(async () => {
      try {
        const r = await client.get(`/scan/${scanId}/status`)
        setScanStatus(r.data.status)
        setJobsProcessed(r.data.total_jobs_processed || 0)
        setCurrentStage(r.data.source_progress?.current_stage)
        localStorage.setItem("jia_active_scan_status", r.data.status)
        if (["completed", "failed", "cancelled"].includes(r.data.status)) {
          localStorage.removeItem("jia_active_scan_id")
        }
      } catch {}
    }, 2000)
    return () => clearInterval(iv)
  }, [scanId, scanStatus])

  const toggleSource = (s: string) =>
    setSources(prev => prev.includes(s) ? prev.filter(x => x !== s) : [...prev, s])

  const startScan = async () => {
    setError(null); setStarting(true)
    try {
      const r = await client.post("/scan/start", {
        tier, role_target: role || null, role_target_source: roleSource, sources,
      })
      setScanId(r.data.scan_id)
      setScanStatus("started")
      setJobsProcessed(0)
      setCurrentStage(undefined)
      localStorage.setItem("jia_active_scan_id", String(r.data.scan_id))
      localStorage.setItem("jia_active_scan_status", "started")
    } catch (e: any) {
      setError(e?.response?.data?.detail || e?.message || "Failed to start scan")
    } finally {
      setStarting(false)
    }
  }

  const canStart = rateStatus?.can_start_scan && sources.length > 0 && !starting
  const si = stageInfo(currentStage, scanStatus, jobsProcessed, tier)
  const isRunning = scanId && !["completed", "failed", "cancelled"].includes(scanStatus || "")

  return (
    <div style={{ maxWidth: 920, margin: "0 auto", width: "100%" }}>
      <div style={{ textAlign: "center", marginBottom: 48 }}>
        <h1 style={{ fontSize: 40, fontWeight: 800, color: "var(--ink-1)", letterSpacing: "-1px", marginBottom: 10 }}>
          Configure Scan
        </h1>
        <p style={{ fontSize: 15, color: "var(--ink-3)" }}>Set your target, pick a depth, and let the agent do the work.</p>
      </div>

      {/* Role banner */}
      <AnimatePresence>
        {role ? (
          <motion.div
            key="role"
            initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }}
            style={{
              marginBottom: 24, padding: "12px 16px", borderRadius: 12,
              background: "rgba(74,144,226,0.07)", border: "1px solid rgba(74,144,226,0.2)",
              display: "flex", alignItems: "center", justifyContent: "space-between",
            }}
          >
            <div style={{ fontSize: 13 }}>
              <span style={{ color: "var(--ink-3)" }}>Targeting </span>
              <span style={{ color: "var(--ink-1)", fontWeight: 600 }}>"{role}"</span>
              {roleSource === "agent_suggested" && (
                <span style={{ marginLeft: 8, fontSize: 11, color: "var(--ap-purple)" }}>agent suggested</span>
              )}
            </div>
            <a href="/" style={{ fontSize: 11, color: "var(--ap-blue)", textDecoration: "none" }}>Change →</a>
          </motion.div>
        ) : (
          <motion.div
            key="no-role"
            initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }}
            style={{
              marginBottom: 24, padding: "12px 16px", borderRadius: 12,
              background: "rgba(255,159,10,0.07)", border: "1px solid rgba(255,159,10,0.2)",
              fontSize: 12, color: "var(--ap-orange)",
            }}
          >
            No role target set — searching broadly.{" "}
            <a href="/" style={{ color: "inherit", fontWeight: 600 }}>Upload resume to set one →</a>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Tier selection */}
      <div style={{ marginBottom: 36 }}>
        <div style={{ fontSize: 11, fontWeight: 700, color: "var(--ink-4)", textTransform: "uppercase", letterSpacing: "0.12em", marginBottom: 16 }}>
          Scan depth
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 16 }}>
          {TIERS.map(t => (
            <motion.div
              key={t.tier}
              onClick={() => setTier(t.tier)}
              whileHover={{ y: -3 }}
              whileTap={{ scale: 0.98 }}
              style={{
                padding: "28px 24px", borderRadius: 20, cursor: "pointer",
                background: tier === t.tier ? `${t.color}0e` : "var(--surface-1)",
                border: `1px solid ${tier === t.tier ? `${t.color}40` : "var(--border)"}`,
                boxShadow: tier === t.tier ? `0 0 40px ${t.color}18, 0 0 0 1px ${t.color}28` : "var(--shadow-card)",
                transition: "all 0.18s ease",
              }}
            >
              <div style={{ fontSize: 30, marginBottom: 14 }}>{t.icon}</div>
              <div style={{ fontSize: 18, fontWeight: 700, color: tier === t.tier ? t.color : "var(--ink-1)", marginBottom: 6 }}>
                {t.label}
              </div>
              <div style={{ fontSize: 13, color: "var(--ink-3)", marginBottom: 6 }}>{t.time}</div>
              <div style={{ fontSize: 12, color: "var(--ink-4)" }}>{t.desc}</div>
            </motion.div>
          ))}
        </div>
      </div>

      {/* Role input + sources row */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr auto", gap: 20, marginBottom: 24, alignItems: "start" }}>
        <div>
          <div style={{ fontSize: 11, fontWeight: 700, color: "var(--ink-4)", textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>
            Role override (optional)
          </div>
          <input className="inp" value={role} onChange={e => setRole(e.target.value)}
            placeholder="e.g. Security Engineer, ML Engineer" />
        </div>
        <div>
          <div style={{ fontSize: 11, fontWeight: 700, color: "var(--ink-4)", textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>
            Sources
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {SOURCES.map(s => (
              <motion.button
                key={s.id}
                onClick={() => toggleSource(s.id)}
                whileTap={{ scale: 0.95 }}
                style={{
                  padding: "5px 10px", borderRadius: 999, fontSize: 11, fontWeight: 500,
                  background: sources.includes(s.id) ? "rgba(74,144,226,0.12)" : "var(--surface-2)",
                  border: `1px solid ${sources.includes(s.id) ? "rgba(74,144,226,0.3)" : "var(--border)"}`,
                  color: sources.includes(s.id) ? "var(--ap-blue)" : "var(--ink-3)",
                  cursor: "pointer", transition: "all 0.15s ease",
                  display: "flex", alignItems: "center", gap: 5,
                }}
              >
                <span>{s.icon}</span> {s.label}
              </motion.button>
            ))}
          </div>
        </div>
      </div>

      {/* Cost estimate */}
      {estimate && (
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }}
          style={{
            marginBottom: 24, padding: "14px 18px", borderRadius: 14,
            background: "var(--surface-1)", border: "1px solid var(--border)",
            display: "flex", gap: 36,
          }}
        >
          {[
            { label: "Tokens", value: estimate.tokens_estimated.toLocaleString(), mono: true },
            { label: "Est. cost", value: `$${estimate.cost_usd_estimated.toFixed(3)}`, mono: true },
            { label: "Est. time", value: `${estimate.time_minutes_estimated} min`, mono: true },
          ].map(stat => (
            <div key={stat.label}>
              <div style={{ fontSize: 10, color: "var(--ink-4)", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 4 }}>
                {stat.label}
              </div>
              <div style={{ fontSize: 16, fontWeight: 700, fontFamily: "JetBrains Mono", color: "var(--ink-1)" }}>
                {stat.value}
              </div>
            </div>
          ))}
        </motion.div>
      )}

      {/* Rate limit warning */}
      {rateStatus && !rateStatus.can_start_scan && (
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }}
          style={{
            marginBottom: 16, padding: "12px 16px", borderRadius: 12,
            background: "rgba(255,159,10,0.08)", border: "1px solid rgba(255,159,10,0.2)",
            color: "var(--ap-orange)", fontSize: 12,
          }}
        >
          {rateStatus.active_scans > 0
            ? "A scan is already running. Please wait for it to finish."
            : `Cooldown active — ${rateStatus.cooldown_remaining_seconds}s remaining`}
        </motion.div>
      )}

      {error && (
        <div style={{
          marginBottom: 16, padding: "12px 16px", borderRadius: 12,
          background: "rgba(255,59,48,0.08)", border: "1px solid rgba(255,59,48,0.25)",
          color: "var(--ap-red)", fontSize: 13,
        }}>{error}</div>
      )}

      <motion.button
        className="btn-primary"
        onClick={startScan}
        disabled={!canStart}
        whileTap={canStart ? { scale: 0.97 } : undefined}
        style={{ fontSize: 14, padding: "12px 28px" }}
      >
        {starting ? "Starting…" : "Start Scan →"}
      </motion.button>

      {/* Live status card */}
      <AnimatePresence>
        {scanId && (
          <motion.div
            key="live"
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            style={{ marginTop: 28 }}
          >
            <Card className="p-6">
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 20 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  <span style={{ fontSize: 14, fontWeight: 700, color: "var(--ink-1)" }}>Scan #{scanId}</span>
                  {isRunning && (
                    <div style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 11, color: "var(--ap-blue)" }}>
                      <motion.div
                        animate={{ opacity: [1, 0.3, 1] }}
                        transition={{ repeat: Infinity, duration: 1.2 }}
                        style={{ width: 6, height: 6, borderRadius: "50%", background: "var(--ap-blue)" }}
                      />
                      live
                    </div>
                  )}
                </div>
                <span style={{
                  padding: "3px 10px", borderRadius: 999, fontSize: 11, fontWeight: 600,
                  background: scanStatus === "completed" ? "rgba(52,199,89,0.12)"
                    : scanStatus === "failed" ? "rgba(255,59,48,0.12)" : "rgba(74,144,226,0.12)",
                  color: scanStatus === "completed" ? "var(--ap-green)"
                    : scanStatus === "failed" ? "var(--ap-red)" : "var(--ap-blue)",
                }}>{scanStatus}</span>
              </div>

              {/* Progress bar */}
              <div style={{ marginBottom: 8, display: "flex", justifyContent: "space-between", fontSize: 12, color: "var(--ink-3)" }}>
                <span>{si.label}</span>
                <span style={{ fontFamily: "JetBrains Mono", color: "var(--ink-1)" }}>{si.pct}%</span>
              </div>
              <div style={{ marginBottom: 20 }}>
                <div className="progress-track" style={{ height: 6 }}>
                  <motion.div
                    className="progress-fill"
                    style={{ height: 6,
                      background: scanStatus === "failed" ? "var(--ap-red)"
                        : scanStatus === "completed" ? "var(--ap-green)"
                        : "linear-gradient(90deg, var(--ap-blue), #7ab8ff)"
                    }}
                    animate={{ width: `${si.pct}%` }}
                    transition={{ duration: 0.6 }}
                  />
                </div>
              </div>

              {/* Pipeline visualization */}
              <div style={{ marginBottom: 16, overflowX: "auto" }}>
                <PipelineViz currentStage={currentStage} status={scanStatus} />
              </div>

              <div style={{ fontSize: 12, color: "var(--ink-3)" }}>
                {jobsProcessed} job{jobsProcessed !== 1 ? "s" : ""} processed
              </div>

              {scanStatus === "completed" && (
                <motion.div
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  style={{ display: "flex", gap: 10, marginTop: 20 }}
                >
                  <a href={`/results?scan=${scanId}`} className="btn-primary" style={{ textDecoration: "none" }}>
                    Results →
                  </a>
                  <a href={`/displacement?scan=${scanId}`} className="btn-secondary" style={{ textDecoration: "none" }}>
                    Displacement
                  </a>
                  <a href={`/gaps?scan=${scanId}`} className="btn-secondary" style={{ textDecoration: "none" }}>
                    Gap Analysis
                  </a>
                </motion.div>
              )}
            </Card>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
