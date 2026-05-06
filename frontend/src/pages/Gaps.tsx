import { useState, useEffect } from "react";
import client from "../api/client";

interface StrengthItem {
  canonical_name: string;
  frequency_pct: number;
  hard_req_pct: number;
  quadrant?: string;
  irreplaceability_score?: number;
}

interface GapItem {
  canonical_name: string;
  frequency_pct: number;
  hard_req_pct: number;
  irreplaceability_score?: number;
  quadrant?: string;
  bridge_recommendation: string;
  learning_time_weeks?: number;
  priority?: string;
}

interface GapAnalysis {
  scan_id: number;
  resume_alignment_pct: number;
  strengths: StrengthItem[];
  gaps: GapItem[];
  priority_learning_path: string[];
}

const PRIORITY_COLORS: Record<string, string> = {
  critical: "border-red-800 bg-red-950/30",
  high: "border-orange-800 bg-orange-950/30",
  medium: "border-gray-700 bg-gray-900",
};

const PRIORITY_BADGE: Record<string, string> = {
  critical: "bg-red-900/50 text-red-400",
  high: "bg-orange-900/50 text-orange-400",
  medium: "bg-gray-800 text-gray-400",
};

export default function Gaps() {
  const [analysis, setAnalysis] = useState<GapAnalysis | null>(null);
  const [loading, setLoading] = useState(false);
  const [tab, setTab] = useState<"gaps" | "strengths" | "path">("gaps");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const id = parseInt(params.get("scan") || "1");
    setLoading(true);
    client.get(`/results/${id}/gaps`)
      .then(r => setAnalysis(r.data))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="text-gray-400 animate-pulse">Loading gap analysis…</div>;

  const alignmentPct = analysis?.resume_alignment_pct ?? 0;

  return (
    <div className="max-w-4xl">
      <h1 className="text-2xl font-bold mb-2">Gap Analysis</h1>
      <p className="text-gray-400 text-sm mb-6">Your skills vs what the market demands right now.</p>

      {/* Alignment gauge */}
      <div className="mb-6 p-5 bg-gray-900 border border-gray-800 rounded-xl">
        <div className="flex items-center justify-between mb-2">
          <span className="text-sm text-gray-400">Resume market alignment</span>
          <span className={`text-2xl font-bold font-mono ${
            alignmentPct >= 70 ? "text-green-400" : alignmentPct >= 40 ? "text-yellow-400" : "text-red-400"
          }`}>
            {alignmentPct.toFixed(1)}%
          </span>
        </div>
        <div className="w-full bg-gray-800 rounded-full h-2">
          <div
            className={`h-2 rounded-full transition-all ${
              alignmentPct >= 70 ? "bg-green-500" : alignmentPct >= 40 ? "bg-yellow-500" : "bg-red-500"
            }`}
            style={{ width: `${alignmentPct}%` }}
          />
        </div>
        <div className="flex justify-between text-xs text-gray-600 mt-1">
          <span>0%</span>
          <span>50%</span>
          <span>100%</span>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex gap-2 mb-6 border-b border-gray-800 pb-2">
        {(["gaps", "strengths", "path"] as const).map(t => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-4 py-1.5 text-sm font-medium transition-colors ${
              tab === t ? "text-white border-b-2 border-blue-500" : "text-gray-500 hover:text-gray-300"
            }`}
          >
            {t === "gaps" ? `Gaps (${analysis?.gaps.length ?? 0})`
             : t === "strengths" ? `Strengths (${analysis?.strengths.length ?? 0})`
             : "Learning Path"}
          </button>
        ))}
      </div>

      {tab === "gaps" && (
        <div className="space-y-3">
          {(analysis?.gaps ?? []).map(g => (
            <div key={g.canonical_name} className={`p-4 border rounded-xl ${PRIORITY_COLORS[g.priority || "medium"]}`}>
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="font-medium text-gray-100">{g.canonical_name}</h3>
                  <div className="flex gap-3 mt-1 text-xs text-gray-500">
                    <span>In {g.frequency_pct.toFixed(1)}% of jobs</span>
                    {g.hard_req_pct > 0 && <span>Hard req: {g.hard_req_pct.toFixed(1)}%</span>}
                    {g.irreplaceability_score != null && <span>Irrepl: {g.irreplaceability_score}/100</span>}
                  </div>
                </div>
                <div className="flex flex-col items-end gap-1">
                  {g.priority && (
                    <span className={`text-xs px-2 py-0.5 rounded-full ${PRIORITY_BADGE[g.priority] || PRIORITY_BADGE.medium}`}>
                      {g.priority}
                    </span>
                  )}
                  {g.learning_time_weeks && (
                    <span className="text-xs text-gray-600">{g.learning_time_weeks}w to learn</span>
                  )}
                </div>
              </div>

              {g.bridge_recommendation && (
                <p className="mt-3 text-sm text-gray-400 border-t border-gray-800/50 pt-3">
                  {g.bridge_recommendation}
                </p>
              )}
            </div>
          ))}
          {(!analysis?.gaps || analysis.gaps.length === 0) && (
            <p className="text-gray-500 text-sm py-8 text-center">No gap data — run a scan first.</p>
          )}
        </div>
      )}

      {tab === "strengths" && (
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
          {(analysis?.strengths ?? []).map(s => (
            <div key={s.canonical_name} className="p-4 bg-gray-900 border border-gray-800 rounded-xl">
              <h3 className="font-medium text-gray-100 text-sm">{s.canonical_name}</h3>
              <div className="mt-2 flex items-center gap-2">
                <div className="flex-1 bg-gray-800 rounded-full h-1">
                  <div className="bg-green-500 h-1 rounded-full" style={{ width: `${s.frequency_pct}%` }} />
                </div>
                <span className="text-xs text-gray-400 font-mono">{s.frequency_pct.toFixed(0)}%</span>
              </div>
              {s.quadrant && (
                <span className="text-xs text-gray-600 mt-1 block">{s.quadrant.replace("_", " ")}</span>
              )}
            </div>
          ))}
          {(!analysis?.strengths || analysis.strengths.length === 0) && (
            <p className="col-span-3 text-gray-500 text-sm py-8 text-center">No strength data yet.</p>
          )}
        </div>
      )}

      {tab === "path" && (
        <div>
          <p className="text-sm text-gray-400 mb-4">Ordered by impact × demand. Start at the top.</p>
          <ol className="space-y-2">
            {(analysis?.priority_learning_path ?? []).map((skill, i) => (
              <li key={skill} className="flex items-center gap-4 p-4 bg-gray-900 border border-gray-800 rounded-xl">
                <span className="text-2xl font-bold text-gray-700 font-mono w-8">{i + 1}</span>
                <span className="font-medium text-gray-100">{skill}</span>
              </li>
            ))}
            {(!analysis?.priority_learning_path || analysis.priority_learning_path.length === 0) && (
              <p className="text-gray-500 text-sm py-8 text-center">No learning path generated yet.</p>
            )}
          </ol>
        </div>
      )}
    </div>
  );
}
