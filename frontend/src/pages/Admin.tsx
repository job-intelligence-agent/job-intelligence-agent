import { useState, useEffect, useRef } from "react"
import { motion, AnimatePresence } from "framer-motion"
import client from "../api/client"
import { Card, SectionHeader, StatCard, SegControl, EmptyState, NumberTicker } from "../components/ui"

interface SystemHealth {
  status: string;
  db_ok: boolean;
  key_vault_ok: boolean;
  active_scans: number;
  total_scans: number;
  total_jobs: number;
  total_resumes: number;
  uptime_seconds?: number;
}

interface TokenUsage {
  scan_id: number;
  tokens_actual?: number;
  cost_usd_actual?: number;
  triggered_at?: string;
}

interface KeyStatus {
  role: string;
  count: number;
  available: number;
}

interface LogEntry {
  event?: string;
  level?: string;
  timestamp?: string;
  [key: string]: unknown;
}

type Tab = "health" | "tokens" | "keys" | "logs";

function StatusPill({ ok, labels }: { ok: boolean; labels: [string, string] }) {
  const color = ok ? "var(--ap-green)" : "var(--ap-red)";
  return (
    <span className="text-xs px-2 py-0.5 rounded-full font-medium" style={{ background: color + "20", color }}>
      {ok ? labels[0] : labels[1]}
    </span>
  );
}

function HealthMetric({ label, value, ok }: { label: string; value: string; ok: boolean }) {
  const color = ok ? "var(--ap-green)" : "var(--ap-red)";
  return (
    <div className="card p-5" style={{ borderColor: color + "30" }}>
      <p className="text-xs font-medium mb-1" style={{ color: "var(--ink-4)" }}>{label}</p>
      <p className="text-xl font-bold font-mono" style={{ color }}>{value}</p>
    </div>
  );
}

function KeyCard({ k, index }: { k: KeyStatus; index: number }) {
  const pct = k.count > 0 ? (k.available / k.count) * 100 : 0;
  const color = k.available > 0 ? "var(--ap-green)" : "var(--ap-red)";
  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.06, type: "spring", stiffness: 280, damping: 26 }}
      className="card p-5"
    >
      <div className="flex items-start justify-between mb-3">
        <p className="text-xs font-medium uppercase tracking-widest" style={{ color: "var(--ink-4)" }}>{k.role}</p>
        <StatusPill ok={k.available > 0} labels={["Active", "Exhausted"]} />
      </div>
      <div className="flex items-baseline gap-2 mb-3">
        <span className="text-3xl font-bold" style={{ color: "var(--ink-1)" }}>{k.available}</span>
        <span className="text-sm" style={{ color: "var(--ink-4)" }}>/ {k.count} keys</span>
      </div>
      <div className="h-1.5 rounded-full overflow-hidden" style={{ background: "var(--surface-3)" }}>
        <motion.div
          initial={{ width: 0 }}
          animate={{ width: `${pct}%` }}
          transition={{ delay: index * 0.06 + 0.2, duration: 0.6, ease: "easeOut" }}
          className="h-full rounded-full"
          style={{ background: color }}
        />
      </div>
    </motion.div>
  );
}

export default function Admin() {
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [tokenUsage, setTokenUsage] = useState<TokenUsage[]>([]);
  const [keys, setKeys] = useState<KeyStatus[]>([]);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [tab, setTab] = useState<Tab>("health");
  const [loading, setLoading] = useState(true);
  const [overriding, setOverriding] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);

  const load = async () => {
    setLoading(true);
    try {
      const [h, t, k] = await Promise.all([
        client.get("/admin/system-health"),
        client.get("/admin/token-usage?limit=20"),
        client.get("/admin/keys"),
      ]);
      setHealth(h.data);
      setTokenUsage(t.data);
      setKeys(k.data);
    } catch {
      // admin panel might not be accessible
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  useEffect(() => {
    if (tab !== "logs") return;
    const evtSource = new EventSource("/api/admin/log-stream");
    evtSource.onmessage = (e) => {
      try {
        const entry = JSON.parse(e.data) as LogEntry;
        setLogs(prev => [...prev.slice(-199), entry]);
      } catch {}
    };
    return () => evtSource.close();
  }, [tab]);

  useEffect(() => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
  }, [logs]);

  const overrideCooldown = async () => {
    setOverriding(true);
    try {
      await client.post("/admin/scan/override-cooldown");
      alert("Cooldown cleared.");
    } catch (e: any) {
      alert(e?.response?.data?.detail || "Failed");
    } finally {
      setOverriding(false);
    }
  };

  const totalCost = tokenUsage.reduce((s, r) => s + (r.cost_usd_actual || 0), 0);
  const totalTokens = tokenUsage.reduce((s, r) => s + (r.tokens_actual || 0), 0);

  const fmtUptime = (s?: number) => {
    if (!s) return "—";
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return `${h}h ${m}m`;
  };

  const tabs = [
    { id: "health" as Tab, label: "System Health" },
    { id: "tokens" as Tab, label: "Token Usage" },
    { id: "keys" as Tab, label: "API Keys" },
    { id: "logs" as Tab, label: "Log Stream" },
  ];

  return (
    <div style={{ maxWidth: 980, margin: "0 auto", width: "100%" }}>
      <div style={{ textAlign: "center", marginBottom: 40 }}>
        <h1 style={{ fontSize: 40, fontWeight: 800, color: "var(--ink-1)", letterSpacing: "-1px", marginBottom: 10 }}>Admin</h1>
        <p style={{ fontSize: 15, color: "var(--ink-3)" }}>System health, costs, keys and live logs</p>
      </div>

      <SegControl<Tab> tabs={tabs} active={tab} onChange={setTab} />

      <div className="mt-6">
        <AnimatePresence mode="wait">
          {tab === "health" && (
            <motion.div
              key="health"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.18 }}
            >
              {loading ? (
                <div className="space-y-4">
                  {[1, 2].map(i => (
                    <div key={i} className="card p-6 animate-pulse" style={{ height: 80 }} />
                  ))}
                </div>
              ) : health ? (
                <div className="space-y-5">
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                    <HealthMetric label="Status" value={health.status.toUpperCase()} ok={health.status === "ok"} />
                    <HealthMetric label="Database" value={health.db_ok ? "OK" : "DOWN"} ok={health.db_ok} />
                    <HealthMetric label="Key Vault" value={health.key_vault_ok ? "OK" : "No keys"} ok={health.key_vault_ok} />
                    <HealthMetric label="Active Scans" value={String(health.active_scans)} ok />
                  </div>
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                    {[
                      { label: "Total Scans", value: health.total_scans },
                      { label: "Total Jobs", value: health.total_jobs },
                      { label: "Resumes", value: health.total_resumes },
                      { label: "Uptime", value: fmtUptime(health.uptime_seconds) },
                    ].map((m, i) => (
                      <motion.div
                        key={m.label}
                        initial={{ opacity: 0, y: 10 }}
                        animate={{ opacity: 1, y: 0 }}
                        transition={{ delay: i * 0.07 }}
                        className="card p-5"
                      >
                        <p className="text-xs font-medium mb-1 uppercase tracking-widest" style={{ color: "var(--ink-4)" }}>
                          {m.label}
                        </p>
                        <p className="text-2xl font-bold font-mono" style={{ color: "var(--ink-1)" }}>
                          {typeof m.value === "number" ? (
                            <NumberTicker value={m.value} />
                          ) : m.value}
                        </p>
                      </motion.div>
                    ))}
                  </div>
                  <div className="flex gap-3">
                    <button
                      onClick={load}
                      className="px-4 py-2 rounded-xl text-sm transition-colors"
                      style={{ background: "var(--surface-2)", color: "var(--ink-2)", border: "1px solid var(--border)" }}
                      onMouseEnter={e => (e.currentTarget.style.background = "var(--surface-3)")}
                      onMouseLeave={e => (e.currentTarget.style.background = "var(--surface-2)")}
                    >
                      Refresh
                    </button>
                    <button
                      onClick={overrideCooldown}
                      disabled={overriding}
                      className="px-4 py-2 rounded-xl text-sm transition-colors disabled:opacity-50"
                      style={{ background: "var(--ap-orange)15", color: "var(--ap-orange)", border: "1px solid var(--ap-orange)40" }}
                      onMouseEnter={e => !overriding && (e.currentTarget.style.background = "var(--ap-orange)25")}
                      onMouseLeave={e => (e.currentTarget.style.background = "var(--ap-orange)15")}
                    >
                      {overriding ? "Clearing…" : "Override Cooldown"}
                    </button>
                  </div>
                </div>
              ) : (
                <EmptyState icon="⚠️" title="Health data unavailable" body="Could not connect to admin endpoints." />
              )}
            </motion.div>
          )}

          {tab === "tokens" && (
            <motion.div
              key="tokens"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.18 }}
            >
              <div className="grid grid-cols-2 gap-4 mb-6">
                <div className="card p-5">
                  <p className="text-xs font-medium uppercase tracking-widest mb-2" style={{ color: "var(--ink-4)" }}>
                    Total Tokens Used
                  </p>
                  <p className="text-3xl font-bold font-mono" style={{ color: "var(--ink-1)" }}>
                    <NumberTicker value={totalTokens} />
                  </p>
                </div>
                <div className="card p-5">
                  <p className="text-xs font-medium uppercase tracking-widest mb-2" style={{ color: "var(--ink-4)" }}>
                    Total Cost
                  </p>
                  <p className="text-3xl font-bold font-mono" style={{ color: "var(--ap-blue)" }}>
                    ${totalCost.toFixed(4)}
                  </p>
                </div>
              </div>
              <div className="card overflow-hidden">
                <table className="w-full text-sm">
                  <thead>
                    <tr style={{ borderBottom: "1px solid var(--border)" }}>
                      {["Scan", "Tokens", "Cost", "Date"].map((h, i) => (
                        <th
                          key={h}
                          className={`py-3 px-4 text-xs font-medium uppercase tracking-widest ${i > 0 ? "text-right" : "text-left"}`}
                          style={{ color: "var(--ink-4)" }}
                        >
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {tokenUsage.map((r, i) => (
                      <motion.tr
                        key={r.scan_id}
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        transition={{ delay: i * 0.03 }}
                        className="transition-colors"
                        style={{ borderBottom: "1px solid var(--border)" }}
                        onMouseEnter={e => (e.currentTarget.style.background = "var(--surface-2)")}
                        onMouseLeave={e => (e.currentTarget.style.background = "transparent")}
                      >
                        <td className="py-3 px-4" style={{ color: "var(--ink-1)" }}>#{r.scan_id}</td>
                        <td className="py-3 px-4 text-right font-mono" style={{ color: "var(--ink-2)" }}>
                          {r.tokens_actual?.toLocaleString() ?? "—"}
                        </td>
                        <td className="py-3 px-4 text-right font-mono" style={{ color: "var(--ink-2)" }}>
                          {r.cost_usd_actual != null ? `$${r.cost_usd_actual.toFixed(4)}` : "—"}
                        </td>
                        <td className="py-3 px-4 text-right text-xs" style={{ color: "var(--ink-4)" }}>
                          {r.triggered_at ? new Date(r.triggered_at).toLocaleDateString() : "—"}
                        </td>
                      </motion.tr>
                    ))}
                    {tokenUsage.length === 0 && (
                      <tr>
                        <td colSpan={4} className="py-12 text-center text-sm" style={{ color: "var(--ink-4)" }}>
                          No completed scans yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </motion.div>
          )}

          {tab === "keys" && (
            <motion.div
              key="keys"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.18 }}
            >
              {keys.length > 0 ? (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {keys.map((k, i) => <KeyCard key={k.role} k={k} index={i} />)}
                </div>
              ) : (
                <EmptyState
                  icon="🔑"
                  title="No API keys configured"
                  body="Add keys via OPENROUTER_API_KEYS in your .env file."
                />
              )}
            </motion.div>
          )}

          {tab === "logs" && (
            <motion.div
              key="logs"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.18 }}
            >
              <div className="flex items-center justify-between mb-3">
                <p className="text-xs" style={{ color: "var(--ink-4)" }}>
                  Live structured log stream (SSE) · last 200 entries
                </p>
                <button
                  onClick={() => setLogs([])}
                  className="px-3 py-1 rounded-lg text-xs transition-colors"
                  style={{ background: "var(--surface-2)", color: "var(--ink-3)", border: "1px solid var(--border)" }}
                  onMouseEnter={e => (e.currentTarget.style.background = "var(--surface-3)")}
                  onMouseLeave={e => (e.currentTarget.style.background = "var(--surface-2)")}
                >
                  Clear
                </button>
              </div>
              <div
                ref={logRef}
                className="rounded-2xl p-4 font-mono text-xs space-y-1 overflow-y-auto"
                style={{
                  height: 400,
                  background: "var(--canvas)",
                  border: "1px solid var(--border)",
                }}
              >
                {logs.length === 0 && (
                  <p style={{ color: "var(--ink-4)" }}>Waiting for log entries…</p>
                )}
                {logs.map((entry, i) => {
                  const level = entry.level || "info";
                  const color = level === "error" ? "var(--ap-red)"
                    : level === "warning" ? "var(--ap-orange)"
                    : "var(--ink-4)";
                  return (
                    <div key={i} className="flex gap-3" style={{ color }}>
                      <span className="flex-shrink-0" style={{ color: "var(--ink-4)" }}>
                        {entry.timestamp ? new Date(entry.timestamp).toLocaleTimeString() : ""}
                      </span>
                      <span className="uppercase w-10 flex-shrink-0" style={{ color }}>
                        {level.slice(0, 4)}
                      </span>
                      <span className="flex-shrink-0" style={{ color: "var(--ink-2)" }}>
                        {entry.event || ""}
                      </span>
                      <span className="truncate" style={{ color: "var(--ink-4)" }}>
                        {Object.entries(entry)
                          .filter(([k]) => !["event", "level", "timestamp"].includes(k))
                          .map(([k, v]) => `${k}=${JSON.stringify(v)}`)
                          .join(" ")}
                      </span>
                    </div>
                  );
                })}
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
