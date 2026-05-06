import { useState, useEffect } from "react";
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, ReferenceLine,
} from "recharts";
import client from "../api/client";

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

const STATUS_COLORS: Record<string, string> = {
  completed: "text-green-400 bg-green-900/30",
  running: "text-blue-400 bg-blue-900/30",
  failed: "text-red-400 bg-red-900/30",
  cancelled: "text-gray-400 bg-gray-800",
  pending: "text-yellow-400 bg-yellow-900/30",
};

export default function History() {
  const [scans, setScans] = useState<ScanSummary[]>([]);
  const [velocity, setVelocity] = useState<VelocitySignal[]>([]);
  const [drift, setDrift] = useState<DriftRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<"scans" | "velocity" | "drift">("scans");

  useEffect(() => {
    setLoading(true);
    Promise.all([
      client.get("/history/scans?limit=20"),
      client.get("/history/velocity?limit=20"),
      client.get("/history/drift?limit=10"),
    ])
      .then(([s, v, d]) => {
        setScans(s.data);
        setVelocity(v.data);
        setDrift(d.data);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="text-gray-400 animate-pulse">Loading history…</div>;

  const driftChartData = [...drift].reverse().map(d => ({
    scan: `#${d.scan_id}`,
    drift: d.drift_score,
  }));

  return (
    <div className="max-w-4xl">
      <h1 className="text-2xl font-bold mb-6">Market Pulse & History</h1>

      <div className="flex gap-2 mb-6 border-b border-gray-800 pb-2">
        {(["scans", "velocity", "drift"] as const).map(t => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-4 py-1.5 text-sm font-medium transition-colors ${
              tab === t ? "text-white border-b-2 border-blue-500" : "text-gray-500 hover:text-gray-300"
            }`}
          >
            {t === "scans" ? `Scans (${scans.length})`
             : t === "velocity" ? "Velocity"
             : "Drift Score"}
          </button>
        ))}
      </div>

      {tab === "scans" && (
        <div className="space-y-3">
          {scans.map(s => (
            <div key={s.id} className="p-4 bg-gray-900 border border-gray-800 rounded-xl">
              <div className="flex items-start justify-between">
                <div>
                  <div className="flex items-center gap-3">
                    <span className="font-medium text-gray-100">Scan #{s.id}</span>
                    <span className={`text-xs px-2 py-0.5 rounded-full ${STATUS_COLORS[s.status] || STATUS_COLORS.pending}`}>
                      {s.status}
                    </span>
                  </div>
                  <p className="text-sm text-gray-500 mt-1">
                    Tier {s.tier} · {s.total_jobs_processed} jobs
                    {s.role_target ? ` · ${s.role_target}` : ""}
                  </p>
                </div>
                <div className="text-right text-xs text-gray-600">
                  {s.triggered_at && (
                    <p>{new Date(s.triggered_at).toLocaleDateString()}</p>
                  )}
                  {s.cost_usd_actual != null && (
                    <p>${s.cost_usd_actual.toFixed(3)}</p>
                  )}
                </div>
              </div>

              {s.status === "completed" && (
                <div className="flex gap-2 mt-3">
                  <a href={`/results?scan=${s.id}`} className="text-xs text-blue-400 hover:text-blue-300">
                    Results
                  </a>
                  <span className="text-gray-700">·</span>
                  <a href={`/displacement?scan=${s.id}`} className="text-xs text-blue-400 hover:text-blue-300">
                    Displacement
                  </a>
                  <span className="text-gray-700">·</span>
                  <a href={`/gaps?scan=${s.id}`} className="text-xs text-blue-400 hover:text-blue-300">
                    Gaps
                  </a>
                </div>
              )}
            </div>
          ))}
          {scans.length === 0 && (
            <p className="text-gray-500 text-sm py-8 text-center">No scans yet. Start your first scan.</p>
          )}
        </div>
      )}

      {tab === "velocity" && (
        <div>
          <p className="text-sm text-gray-400 mb-4">Skill demand shift between the two most recent completed scans.</p>
          {velocity.length > 0 ? (
            <div className="space-y-2">
              {velocity.map(v => (
                <div key={v.canonical_name} className="flex items-center gap-4 p-3 bg-gray-900 border border-gray-800 rounded-lg">
                  <span className="w-40 text-sm text-gray-100 truncate">{v.canonical_name}</span>
                  <div className="flex-1 flex items-center gap-3">
                    <span className="text-xs text-gray-500 font-mono w-12 text-right">{v.prior_pct.toFixed(1)}%</span>
                    <div className="flex-1 relative h-4 flex items-center">
                      <div className="w-full bg-gray-800 rounded-full h-1" />
                      <div
                        className={`absolute h-3 rounded-full ${
                          v.delta > 0 ? "bg-green-500" : "bg-red-500"
                        }`}
                        style={{
                          left: v.delta > 0 ? "50%" : `calc(50% + ${Math.max(-50, v.delta / 2)}%)`,
                          width: `${Math.min(50, Math.abs(v.delta / 2))}%`,
                        }}
                      />
                    </div>
                    <span className="text-xs text-gray-500 font-mono w-12">{v.current_pct.toFixed(1)}%</span>
                  </div>
                  <span className={`text-sm font-mono w-16 text-right ${
                    v.trend === "rising" ? "text-green-400" :
                    v.trend === "falling" ? "text-red-400" : "text-gray-500"
                  }`}>
                    {v.delta > 0 ? "+" : ""}{v.delta.toFixed(1)}%
                  </span>
                  <span className={`text-xs w-16 ${
                    v.trend === "rising" ? "text-green-400" :
                    v.trend === "falling" ? "text-red-400" : "text-gray-600"
                  }`}>
                    {v.trend}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-gray-500 text-sm py-8 text-center">
              Need 2+ completed scans to show velocity. Run another scan after this one completes.
            </p>
          )}
        </div>
      )}

      {tab === "drift" && (
        <div>
          <p className="text-sm text-gray-400 mb-4">
            Resume drift score over time (100 = fully misaligned with market).
          </p>
          {driftChartData.length > 0 ? (
            <div className="p-4 bg-gray-900 border border-gray-800 rounded-xl">
              <ResponsiveContainer width="100%" height={240}>
                <LineChart data={driftChartData} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                  <XAxis dataKey="scan" stroke="#6b7280" tick={{ fontSize: 11 }} />
                  <YAxis domain={[0, 100]} stroke="#6b7280" tick={{ fontSize: 11 }} />
                  <Tooltip
                    contentStyle={{ background: "#111827", border: "1px solid #374151", borderRadius: 8 }}
                    labelStyle={{ color: "#d1d5db" }}
                    itemStyle={{ color: "#60a5fa" }}
                  />
                  <ReferenceLine y={50} stroke="#374151" strokeDasharray="4 4" />
                  <Line
                    type="monotone"
                    dataKey="drift"
                    stroke="#60a5fa"
                    strokeWidth={2}
                    dot={{ r: 4, fill: "#60a5fa" }}
                    activeDot={{ r: 6 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="text-gray-500 text-sm py-8 text-center">
              No drift records yet. Drift score is recorded after each completed scan with gap analysis.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
