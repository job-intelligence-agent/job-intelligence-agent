import { useState, useEffect } from "react"
import { motion, AnimatePresence } from "framer-motion"
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceLine } from "recharts"
import client from "../api/client"
import { Card, SectionHeader, StatusBadge, TrendBadge, SegControl, EmptyState, SkeletonCard } from "../components/ui"

interface ScanSummary {
  id: number;
  status: string;
  tier: number;
  role_target?: string;
  triggered_at?: string;
  completed_at?: string;
  total_jobs_processed: number;
  cost_usd_actual?: number;
}

interface VelocitySignal {
  canonical_name: string;
  current_pct: number;
  prior_pct: number;
  delta: number;
  trend: string;
}

interface DriftRecord {
  scan_id: number;
  drift_score: number;
  recorded_at?: string;
}

interface VelocityAlert {
  canonical_name: string;
  trend: string;
  current_pct: number;
  prior_pct: number;
  delta: number;
  alert_level: string;
  message: string;
  apply_window: boolean;
}

type Tab = "scans" | "velocity" | "alerts" | "drift";

function ScanCard({ scan, index }: { scan: ScanSummary; index: number }) {
  const [liveJobs, setLiveJobs] = useState(scan.total_jobs_processed)
  const [liveStatus, setLiveStatus] = useState(scan.status)
  const [liveStage, setLiveStage] = useState<string | undefined>()

  const isLive = ["in_progress", "started", "running"].includes(liveStatus)

  useEffect(() => {
    if (!isLive) return
    const iv = setInterval(async () => {
      try {
        const r = await client.get(`/scan/${scan.id}/status`)
        setLiveJobs(r.data.total_jobs_processed || 0)
        setLiveStatus(r.data.status)
        setLiveStage(r.data.source_progress?.current_stage)
      } catch {}
    }, 2000)
    return () => clearInterval(iv)
  }, [scan.id, isLive])

  const statusColors: Record<string, string> = {
    completed: "var(--ap-green)",
    running: "var(--ap-blue)",
    in_progress: "var(--ap-blue)",
    started: "var(--ap-blue)",
    failed: "var(--ap-red)",
    cancelled: "var(--ink-4)",
    pending: "var(--ap-orange)",
  };
  const sc = statusColors[liveStatus] || statusColors.pending;

  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.05, type: "spring", stiffness: 280, damping: 26 }}
      style={{
        background: "var(--card)", border: "1px solid var(--border)", borderRadius: 16,
        padding: "24px 28px", cursor: "default",
      }}
    >
      <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 16 }}>
        <div style={{ display: "flex", alignItems: "flex-start", gap: 18 }}>
          <div style={{
            width: 52, height: 52, borderRadius: 14, display: "flex", alignItems: "center",
            justifyContent: "center", fontSize: 14, fontWeight: 800, flexShrink: 0,
            background: sc + "20", color: sc,
          }}>
            #{scan.id}
          </div>
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 6 }}>
              <span style={{ fontSize: 16, fontWeight: 700, color: "var(--ink-1)" }}>Scan #{scan.id}</span>
              <span style={{ fontSize: 11, padding: "3px 10px", borderRadius: 999, background: sc + "20", color: sc, fontWeight: 600 }}>
                {scan.status}
              </span>
              <span style={{ fontSize: 11, padding: "3px 10px", borderRadius: 999, background: "var(--surface-3)", color: "var(--ink-3)" }}>
                Tier {scan.tier}
              </span>
            </div>
            <p style={{ fontSize: 13, color: "var(--ink-3)" }}>
              {liveJobs} jobs processed
              {scan.role_target ? ` · ${scan.role_target}` : ""}
              {isLive && liveStage && <span style={{ color: sc, marginLeft: 8 }}>· {liveStage.replace(/_/g, " ")}</span>}
            </p>
          </div>
        </div>
        <div style={{ textAlign: "right", flexShrink: 0 }}>
          {scan.triggered_at && (
            <p style={{ fontSize: 12, color: "var(--ink-4)" }}>
              {new Date(scan.triggered_at).toLocaleDateString()}
            </p>
          )}
          {scan.cost_usd_actual != null && (
            <p style={{ fontSize: 12, fontFamily: "JetBrains Mono", marginTop: 4, color: "var(--ink-3)" }}>
              ${scan.cost_usd_actual.toFixed(3)}
            </p>
          )}
        </div>
      </div>

      {isLive && (
        <div style={{ marginTop: 16, paddingTop: 16, borderTop: "1px solid var(--border)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, color: "var(--ink-4)", marginBottom: 6 }}>
            <span style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <div className="live-dot" />
              Live · scanning
            </span>
            <span style={{ fontFamily: "JetBrains Mono", color: sc }}>{liveJobs} jobs</span>
          </div>
          <div style={{ height: 4, borderRadius: 99, background: "var(--surface-3)", overflow: "hidden" }}>
            <motion.div
              animate={{ width: ["20%", "80%", "20%"] }}
              transition={{ repeat: Infinity, duration: 2, ease: "easeInOut" }}
              style={{ height: "100%", borderRadius: 99, background: sc, boxShadow: `0 0 8px ${sc}80` }}
            />
          </div>
        </div>
      )}

      {liveStatus === "completed" && (
        <div style={{ display: "flex", gap: 10, marginTop: 20, paddingTop: 20, borderTop: "1px solid var(--border)" }}>
          {[
            { label: "Results", href: `/results?scan=${scan.id}` },
            { label: "Skill Forecast", href: `/skill-forecast?scan=${scan.id}` },
            { label: "Gaps", href: `/gaps?scan=${scan.id}` },
          ].map(link => (
            <a
              key={link.label}
              href={link.href}
              style={{
                fontSize: 12, padding: "7px 14px", borderRadius: 8,
                background: "var(--surface-3)", color: "var(--ap-blue)",
                textDecoration: "none", fontWeight: 500, transition: "background 0.15s ease",
              }}
              onMouseEnter={e => (e.currentTarget.style.background = "rgba(74,144,226,0.15)")}
              onMouseLeave={e => (e.currentTarget.style.background = "var(--surface-3)")}
            >
              {link.label} →
            </a>
          ))}
        </div>
      )}
    </motion.div>
  );
}

function VelocityRow({ signal, index }: { signal: VelocitySignal; index: number }) {
  const color = signal.delta > 2 ? "var(--ap-green)" : signal.delta < -2 ? "var(--ap-red)" : "var(--ink-3)";
  const barLeft = signal.delta >= 0 ? "50%" : `calc(50% - ${Math.min(50, Math.abs(signal.delta) / 2)}%)`;
  const barWidth = `${Math.min(50, Math.abs(signal.delta) / 2)}%`;

  return (
    <motion.div
      initial={{ opacity: 0, x: -12 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ delay: index * 0.04, type: "spring", stiffness: 280, damping: 26 }}
      className="card p-4 flex items-center gap-4"
    >
      <span className="w-40 text-sm truncate" style={{ color: "var(--ink-1)" }}>{signal.canonical_name}</span>
      <div className="flex-1 flex items-center gap-3">
        <span className="text-xs font-mono w-12 text-right" style={{ color: "var(--ink-4)" }}>
          {signal.prior_pct.toFixed(1)}%
        </span>
        <div className="flex-1 relative h-4 flex items-center">
          <div className="w-full rounded-full h-px" style={{ background: "var(--surface-3)" }} />
          <div
            className="absolute h-2 rounded-full"
            style={{ left: barLeft, width: barWidth, background: color }}
          />
          <div className="absolute left-1/2 w-px h-3" style={{ background: "var(--border-hi)" }} />
        </div>
        <span className="text-xs font-mono w-12" style={{ color: "var(--ink-4)" }}>
          {signal.current_pct.toFixed(1)}%
        </span>
      </div>
      <div className="flex items-center gap-2 w-24 justify-end">
        <span className="text-sm font-mono font-bold" style={{ color }}>
          {signal.delta > 0 ? "+" : ""}{signal.delta.toFixed(1)}%
        </span>
        <TrendBadge trend={signal.trend} />
      </div>
    </motion.div>
  );
}

function AlertCard({ alert, index }: { alert: VelocityAlert; index: number }) {
  const levelColor = alert.alert_level === "critical" ? "var(--ap-red)"
    : alert.alert_level === "warning" ? "var(--ap-orange)"
    : "var(--ink-4)";
  const trendColor = alert.trend === "spike" ? "var(--ap-red)"
    : alert.trend === "rising" ? "var(--ap-green)"
    : alert.trend === "fading" ? "var(--ap-orange)"
    : "var(--ink-4)";

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.05, type: "spring", stiffness: 260, damping: 24 }}
      className="card p-4 flex items-start gap-4"
      style={{ borderColor: levelColor + "30" }}
    >
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap mb-1">
          <span className="font-medium text-sm" style={{ color: "var(--ink-1)" }}>{alert.canonical_name}</span>
          <span className="text-xs px-2 py-0.5 rounded-full" style={{ background: trendColor + "20", color: trendColor }}>
            {alert.trend}
          </span>
          {alert.apply_window && (
            <span className="text-xs px-2 py-0.5 rounded-full" style={{ background: "var(--ap-green)20", color: "var(--ap-green)" }}>
              apply window
            </span>
          )}
        </div>
        <p className="text-xs" style={{ color: "var(--ink-3)" }}>{alert.message}</p>
      </div>
      <div className="text-right flex-shrink-0">
        <p className="text-sm font-mono font-bold" style={{ color: alert.delta > 0 ? "var(--ap-green)" : "var(--ap-red)" }}>
          {alert.delta > 0 ? "+" : ""}{alert.delta.toFixed(1)}%
        </p>
        <p className="text-xs mt-0.5" style={{ color: "var(--ink-4)" }}>
          {alert.prior_pct.toFixed(1)}% → {alert.current_pct.toFixed(1)}%
        </p>
      </div>
    </motion.div>
  );
}

export default function History() {
  const [scans, setScans] = useState<ScanSummary[]>([]);
  const [velocity, setVelocity] = useState<VelocitySignal[]>([]);
  const [drift, setDrift] = useState<DriftRecord[]>([]);
  const [alerts, setAlerts] = useState<VelocityAlert[]>([]);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<Tab>("scans");

  const loadAll = () => {
    setLoading(true);
    Promise.all([
      client.get("/history/scans?limit=20"),
      client.get("/history/velocity?limit=20"),
      client.get("/history/drift?limit=10"),
      client.get("/history/alerts"),
    ])
      .then(([s, v, d, a]) => {
        setScans(s.data);
        setVelocity(v.data);
        setDrift(d.data);
        setAlerts(a.data);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  };

  useEffect(() => { loadAll(); }, []);

  const driftChartData = [...drift].reverse().map(d => ({
    scan: `#${d.scan_id}`,
    drift: d.drift_score,
  }));

  const alertCount = alerts.filter(a => a.alert_level !== "info").length;
  const applyWindowCount = alerts.filter(a => a.apply_window).length;

  const tabs = [
    { id: "scans" as Tab, label: "Scans", count: scans.length },
    { id: "alerts" as Tab, label: "Alerts", count: alertCount || undefined },
    { id: "velocity" as Tab, label: "Velocity" },
    { id: "drift" as Tab, label: "Drift Score" },
  ];

  if (loading) {
    return (
      <div style={{ maxWidth: 980, margin: "0 auto", display: "flex", flexDirection: "column", gap: 16 }}>
        <SkeletonCard lines={3} />
        <SkeletonCard lines={3} />
        <SkeletonCard lines={3} />
      </div>
    );
  }

  return (
    <div style={{ maxWidth: 980, margin: "0 auto", width: "100%" }}>
      <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", marginBottom: 48 }}>
        <div>
          <h1 style={{ fontSize: 40, fontWeight: 800, color: "var(--ink-1)", letterSpacing: "-1px", marginBottom: 10 }}>
            Market Pulse &amp; History
          </h1>
          <p style={{ fontSize: 15, color: "var(--ink-3)" }}>Skill velocity, demand alerts and scan records</p>
        </div>
        <button
          onClick={loadAll}
          style={{
            padding: "10px 18px", borderRadius: 12, fontSize: 13, cursor: "pointer",
            background: "var(--surface-2)", color: "var(--ink-2)", border: "1px solid var(--border)",
            transition: "background 0.15s ease", marginTop: 4, flexShrink: 0,
          }}
          onMouseEnter={e => (e.currentTarget.style.background = "var(--surface-3)")}
          onMouseLeave={e => (e.currentTarget.style.background = "var(--surface-2)")}
        >
          ↻ Refresh
        </button>
      </div>

      {applyWindowCount > 0 && (
        <motion.div
          initial={{ opacity: 0, y: -8 }}
          animate={{ opacity: 1, y: 0 }}
          className="card mb-6 p-4"
          style={{ borderColor: "var(--ap-green)40", background: "linear-gradient(135deg, var(--ap-green)08, var(--surface-2))" }}
        >
          <p className="text-xs font-medium mb-2" style={{ color: "var(--ap-green)" }}>
            🟢 Apply Window — {applyWindowCount} skill{applyWindowCount > 1 ? "s" : ""} in high-demand momentum
          </p>
          <div className="space-y-1">
            {alerts.filter(a => a.apply_window).map(a => (
              <p key={a.canonical_name} className="text-sm" style={{ color: "var(--ink-2)" }}>
                <span className="font-medium" style={{ color: "var(--ap-green)" }}>{a.canonical_name}</span>
                {" "}is rising ({a.current_pct.toFixed(1)}% demand, +{a.delta.toFixed(1)}%) — prime time to apply.
              </p>
            ))}
          </div>
        </motion.div>
      )}

      <SegControl<Tab> tabs={tabs} active={tab} onChange={setTab} />

      <div style={{ marginTop: 28 }}>
        <AnimatePresence mode="wait">
          {tab === "scans" && (
            <motion.div
              key="scans"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.18 }}
              style={{ display: "flex", flexDirection: "column", gap: 14 }}
            >
              {scans.length > 0
                ? scans.map((s, i) => <ScanCard key={s.id} scan={s} index={i} />)
                : <EmptyState icon="🔍" title="No scans yet" body="Start your first scan to build history." />
              }
            </motion.div>
          )}

          {tab === "alerts" && (
            <motion.div
              key="alerts"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.18 }}
              style={{ display: "flex", flexDirection: "column", gap: 14 }}
            >
              {alerts.length > 0
                ? alerts.map((a, i) => <AlertCard key={a.canonical_name} alert={a} index={i} />)
                : <EmptyState icon="📊" title="No alerts yet" body="Need 2+ completed scans to generate velocity alerts." />
              }
            </motion.div>
          )}

          {tab === "velocity" && (
            <motion.div
              key="velocity"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.18 }}
            >
              <p className="text-sm mb-5" style={{ color: "var(--ink-3)" }}>
                Skill demand shift between the two most recent completed scans.
              </p>
              {velocity.length > 0 ? (
                <div className="space-y-2">
                  {velocity.map((v, i) => <VelocityRow key={v.canonical_name} signal={v} index={i} />)}
                </div>
              ) : (
                <EmptyState icon="⚡" title="No velocity data" body="Need 2+ completed scans to show velocity." />
              )}
            </motion.div>
          )}

          {tab === "drift" && (
            <motion.div
              key="drift"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.18 }}
            >
              <p className="text-sm mb-5" style={{ color: "var(--ink-3)" }}>
                Resume drift score over time — 100 means fully misaligned with market.
              </p>
              {driftChartData.length > 0 ? (
                <div className="card p-6">
                  <ResponsiveContainer width="100%" height={260}>
                    <LineChart data={driftChartData} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
                      <XAxis dataKey="scan" stroke="var(--ink-4)" tick={{ fontSize: 11, fill: "var(--ink-4)" }} />
                      <YAxis domain={[0, 100]} stroke="var(--ink-4)" tick={{ fontSize: 11, fill: "var(--ink-4)" }} />
                      <Tooltip
                        contentStyle={{
                          background: "var(--surface-2)",
                          border: "1px solid var(--border-hi)",
                          borderRadius: 12,
                          color: "var(--ink-1)",
                        }}
                        labelStyle={{ color: "var(--ink-2)" }}
                        itemStyle={{ color: "var(--ap-blue)" }}
                      />
                      <ReferenceLine y={50} stroke="var(--border-hi)" strokeDasharray="4 4" />
                      <Line
                        type="monotone"
                        dataKey="drift"
                        stroke="var(--ap-blue)"
                        strokeWidth={2.5}
                        dot={{ r: 5, fill: "var(--ap-blue)", strokeWidth: 0 }}
                        activeDot={{ r: 7, strokeWidth: 0 }}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <EmptyState icon="📈" title="No drift records yet" body="Drift score is recorded after each completed scan with gap analysis." />
              )}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
