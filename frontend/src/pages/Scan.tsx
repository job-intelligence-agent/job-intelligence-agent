import { useState, useEffect, useCallback } from "react";
import client from "../api/client";

interface Estimate {
  tokens_estimated: number;
  cost_usd_estimated: number;
  time_minutes_estimated: number;
}

interface RateStatus {
  active_scans: number;
  cooldown_remaining_seconds: number;
  can_start_scan: boolean;
}

const TIERS = [
  { tier: 20, label: "Quick", time: "~5 min", desc: "20 jobs across key sources" },
  { tier: 50, label: "Standard", time: "~15 min", desc: "50 jobs, full source sweep" },
  { tier: 100, label: "Deep", time: "~30 min", desc: "100 jobs, maximum coverage" },
];

const SOURCES = ["greenhouse", "lever", "indeed", "naukri", "workday"];

export default function Scan() {
  const [tier, setTier] = useState(50);
  const [role, setRole] = useState("");
  const [sources, setSources] = useState<string[]>(SOURCES);
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [rateStatus, setRateStatus] = useState<RateStatus | null>(null);
  const [scanId, setScanId] = useState<number | null>(null);
  const [scanStatus, setScanStatus] = useState<string | null>(null);
  const [progress, setProgress] = useState<number>(0);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);

  // Load estimate when tier changes
  useEffect(() => {
    client.get(`/scan/estimate?tier=${tier}`)
      .then(r => setEstimate(r.data))
      .catch(() => setEstimate(null));
  }, [tier]);

  // Poll rate-limit status
  useEffect(() => {
    const load = () => client.get("/scan/status").then(r => setRateStatus(r.data)).catch(() => {});
    load();
    const iv = setInterval(load, 5000);
    return () => clearInterval(iv);
  }, []);

  // Poll scan status when running
  useEffect(() => {
    if (!scanId || scanStatus === "completed" || scanStatus === "failed" || scanStatus === "cancelled") return;
    const iv = setInterval(async () => {
      try {
        const r = await client.get(`/scan/${scanId}/status`);
        setScanStatus(r.data.status);
        setProgress(r.data.total_jobs_processed || 0);
      } catch {
        // ignore
      }
    }, 2000);
    return () => clearInterval(iv);
  }, [scanId, scanStatus]);

  const toggleSource = (s: string) => {
    setSources(prev => prev.includes(s) ? prev.filter(x => x !== s) : [...prev, s]);
  };

  const startScan = async () => {
    setError(null);
    setStarting(true);
    try {
      const r = await client.post("/scan/start", { tier, role_target: role || null, sources });
      setScanId(r.data.scan_id);
      setScanStatus("started");
      setProgress(0);
    } catch (e: any) {
      setError(e?.response?.data?.detail || e?.message || "Failed to start scan");
    } finally {
      setStarting(false);
    }
  };

  const canStart = rateStatus?.can_start_scan && sources.length > 0 && !starting;

  return (
    <div className="max-w-3xl mx-auto">
      <h1 className="text-2xl font-bold mb-6">Configure Scan</h1>

      {/* Tier selection */}
      <div className="grid grid-cols-3 gap-4 mb-6">
        {TIERS.map(t => (
          <div
            key={t.tier}
            onClick={() => setTier(t.tier)}
            className={`border rounded-xl p-6 cursor-pointer transition-colors ${
              tier === t.tier ? "border-blue-500 bg-blue-950/20" : "border-gray-700 hover:border-gray-500"
            }`}
          >
            <h2 className="text-lg font-semibold">{t.label}</h2>
            <p className="text-gray-400 text-sm mt-1">{t.tier} jobs · {t.time}</p>
            <p className="text-gray-500 text-xs mt-2">{t.desc}</p>
          </div>
        ))}
      </div>

      {/* Role target */}
      <div className="mb-4">
        <label className="block text-sm text-gray-400 mb-1">Role target (optional)</label>
        <input
          type="text"
          value={role}
          onChange={e => setRole(e.target.value)}
          placeholder="e.g. Security Engineer, ML Engineer"
          className="w-full bg-gray-900 border border-gray-700 rounded-lg px-4 py-2 text-sm text-gray-100 focus:border-blue-500 focus:outline-none"
        />
      </div>

      {/* Sources */}
      <div className="mb-6">
        <label className="block text-sm text-gray-400 mb-2">Sources</label>
        <div className="flex flex-wrap gap-2">
          {SOURCES.map(s => (
            <button
              key={s}
              onClick={() => toggleSource(s)}
              className={`px-3 py-1 rounded-full text-xs border transition-colors ${
                sources.includes(s)
                  ? "bg-blue-900/50 border-blue-700 text-blue-300"
                  : "bg-gray-900 border-gray-700 text-gray-500"
              }`}
            >
              {s}
            </button>
          ))}
        </div>
      </div>

      {/* Cost estimate */}
      {estimate && (
        <div className="mb-6 p-4 bg-gray-900 border border-gray-800 rounded-lg text-sm">
          <div className="flex gap-8">
            <div>
              <span className="text-gray-500">Est. tokens</span>
              <p className="text-gray-100 font-mono">{estimate.tokens_estimated.toLocaleString()}</p>
            </div>
            <div>
              <span className="text-gray-500">Est. cost</span>
              <p className="text-gray-100 font-mono">${estimate.cost_usd_estimated.toFixed(3)}</p>
            </div>
            <div>
              <span className="text-gray-500">Est. time</span>
              <p className="text-gray-100 font-mono">{estimate.time_minutes_estimated} min</p>
            </div>
          </div>
        </div>
      )}

      {/* Rate limit warning */}
      {rateStatus && !rateStatus.can_start_scan && (
        <div className="mb-4 p-3 bg-yellow-950/50 border border-yellow-800 rounded-lg text-yellow-300 text-sm">
          {rateStatus.active_scans > 0
            ? "A scan is already running."
            : `Cooldown active — ${rateStatus.cooldown_remaining_seconds}s remaining.`}
        </div>
      )}

      {/* Start button */}
      <button
        onClick={startScan}
        disabled={!canStart}
        className={`px-6 py-3 rounded-lg font-medium transition-colors ${
          canStart
            ? "bg-blue-600 hover:bg-blue-700 text-white"
            : "bg-gray-800 text-gray-600 cursor-not-allowed"
        }`}
      >
        {starting ? "Starting…" : "Start Scan"}
      </button>

      {error && (
        <div className="mt-4 p-4 bg-red-950/50 border border-red-800 rounded-lg text-red-300 text-sm">
          {error}
        </div>
      )}

      {/* Live status */}
      {scanId && (
        <div className="mt-6 p-6 bg-gray-900 border border-gray-800 rounded-xl">
          <div className="flex items-center justify-between mb-3">
            <span className="text-sm text-gray-400">Scan #{scanId}</span>
            <span className={`text-xs px-2 py-1 rounded-full font-medium ${
              scanStatus === "completed" ? "bg-green-900/50 text-green-400" :
              scanStatus === "failed" ? "bg-red-900/50 text-red-400" :
              "bg-blue-900/50 text-blue-400"
            }`}>
              {scanStatus}
            </span>
          </div>
          <p className="text-sm text-gray-400">Jobs processed: <span className="text-gray-100">{progress}</span></p>

          {scanStatus === "completed" && (
            <a href="/results" className="mt-4 inline-block px-4 py-2 bg-green-700 hover:bg-green-600 rounded-lg text-sm transition-colors">
              View Results →
            </a>
          )}
        </div>
      )}
    </div>
  );
}
