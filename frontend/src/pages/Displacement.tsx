import { useState, useEffect } from "react";
import client from "../api/client";

interface SkillPoint {
  canonical_name: string;
  irreplaceability_score: number;
  ai_risk_score: number;
  quadrant: string;
  half_life_months?: number;
  trajectory?: string;
  bridge_recommendation?: string;
}

const QUADRANT_LABELS: Record<string, { label: string; color: string; bg: string }> = {
  future_proof: { label: "Future-Proof", color: "text-green-400", bg: "bg-green-500" },
  leverage: { label: "Leverage", color: "text-blue-400", bg: "bg-blue-500" },
  endangered: { label: "Endangered", color: "text-red-400", bg: "bg-red-500" },
  commoditized: { label: "Commoditized", color: "text-gray-400", bg: "bg-gray-500" },
};

export default function Displacement() {
  const [skills, setSkills] = useState<SkillPoint[]>([]);
  const [selected, setSelected] = useState<SkillPoint | null>(null);
  const [loading, setLoading] = useState(false);
  const [scanId, setScanId] = useState<number>(1);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const id = parseInt(params.get("scan") || "1");
    setScanId(id);
    setLoading(true);
    client.get(`/results/${id}/displacement`)
      .then(r => setSkills(r.data.filter((s: SkillPoint) => s.irreplaceability_score != null)))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  // Matrix dimensions: x=AI Risk (0-100), y=Irreplaceability (0-100)
  const MATRIX_W = 480;
  const MATRIX_H = 360;
  const toX = (ai_risk: number) => (ai_risk / 100) * MATRIX_W;
  const toY = (irrepl: number) => MATRIX_H - (irrepl / 100) * MATRIX_H;

  const grouped: Record<string, SkillPoint[]> = {};
  for (const s of skills) {
    grouped[s.quadrant] = [...(grouped[s.quadrant] || []), s];
  }

  if (loading) return <div className="text-gray-400 animate-pulse">Loading displacement data…</div>;

  return (
    <div>
      <h1 className="text-2xl font-bold mb-2">AI Displacement Intelligence</h1>
      <p className="text-gray-400 text-sm mb-6">Hover a skill to see its displacement profile.</p>

      <div className="flex gap-8 flex-wrap">
        {/* Quadrant matrix */}
        <div className="relative">
          <svg width={MATRIX_W + 80} height={MATRIX_H + 60} className="overflow-visible">
            {/* Axis labels */}
            <text x={MATRIX_W / 2 + 40} y={MATRIX_H + 50} textAnchor="middle" fill="#6b7280" fontSize={12}>
              AI Risk Score →
            </text>
            <text
              x={10}
              y={MATRIX_H / 2 + 40}
              textAnchor="middle"
              fill="#6b7280"
              fontSize={12}
              transform={`rotate(-90, 10, ${MATRIX_H / 2 + 40})`}
            >
              ↑ Irreplaceability
            </text>

            <g transform="translate(40, 10)">
              {/* Quadrant backgrounds */}
              <rect x={0} y={0} width={MATRIX_W / 2} height={MATRIX_H / 2} fill="#052e16" opacity={0.4} />
              <rect x={MATRIX_W / 2} y={0} width={MATRIX_W / 2} height={MATRIX_H / 2} fill="#1e3a5f" opacity={0.4} />
              <rect x={0} y={MATRIX_H / 2} width={MATRIX_W / 2} height={MATRIX_H / 2} fill="#1c1917" opacity={0.4} />
              <rect x={MATRIX_W / 2} y={MATRIX_H / 2} width={MATRIX_W / 2} height={MATRIX_H / 2} fill="#450a0a" opacity={0.4} />

              {/* Quadrant labels */}
              <text x={MATRIX_W / 4} y={18} textAnchor="middle" fill="#22c55e" fontSize={11} opacity={0.7}>Future-Proof</text>
              <text x={(3 * MATRIX_W) / 4} y={18} textAnchor="middle" fill="#60a5fa" fontSize={11} opacity={0.7}>Leverage</text>
              <text x={MATRIX_W / 4} y={MATRIX_H - 8} textAnchor="middle" fill="#9ca3af" fontSize={11} opacity={0.7}>Commoditized</text>
              <text x={(3 * MATRIX_W) / 4} y={MATRIX_H - 8} textAnchor="middle" fill="#f87171" fontSize={11} opacity={0.7}>Endangered</text>

              {/* Center lines */}
              <line x1={MATRIX_W / 2} y1={0} x2={MATRIX_W / 2} y2={MATRIX_H} stroke="#374151" strokeWidth={1} strokeDasharray="4,4" />
              <line x1={0} y1={MATRIX_H / 2} x2={MATRIX_W} y2={MATRIX_H / 2} stroke="#374151" strokeWidth={1} strokeDasharray="4,4" />

              {/* Skill dots */}
              {skills.map(s => {
                const x = toX(s.ai_risk_score ?? 50);
                const y = toY(s.irreplaceability_score ?? 50);
                const q = QUADRANT_LABELS[s.quadrant] || QUADRANT_LABELS.commoditized;
                return (
                  <g key={s.canonical_name} onClick={() => setSelected(s)} className="cursor-pointer">
                    <circle
                      cx={x}
                      cy={y}
                      r={selected?.canonical_name === s.canonical_name ? 8 : 5}
                      className={q.bg}
                      fill="currentColor"
                      opacity={0.85}
                    />
                    {skills.length <= 20 && (
                      <text x={x + 7} y={y + 4} fill="#d1d5db" fontSize={9}>{s.canonical_name}</text>
                    )}
                  </g>
                );
              })}
            </g>
          </svg>
        </div>

        {/* Skill detail panel */}
        {selected ? (
          <div className="flex-1 min-w-64 p-5 bg-gray-900 border border-gray-800 rounded-xl">
            <h3 className="font-semibold text-gray-100 mb-1">{selected.canonical_name}</h3>
            <span className={`text-xs ${QUADRANT_LABELS[selected.quadrant]?.color || "text-gray-400"}`}>
              {QUADRANT_LABELS[selected.quadrant]?.label || selected.quadrant}
            </span>

            <div className="mt-4 space-y-3 text-sm">
              <div className="flex justify-between">
                <span className="text-gray-500">Irreplaceability</span>
                <span className="font-mono text-gray-100">{selected.irreplaceability_score}/100</span>
              </div>
              <div className="flex justify-between">
                <span className="text-gray-500">AI Risk</span>
                <span className="font-mono text-gray-100">{selected.ai_risk_score}/100</span>
              </div>
              {selected.half_life_months != null && (
                <div className="flex justify-between">
                  <span className="text-gray-500">Half-life</span>
                  <span className="font-mono text-gray-100">{selected.half_life_months} months</span>
                </div>
              )}
              {selected.trajectory && (
                <div className="flex justify-between">
                  <span className="text-gray-500">Trajectory</span>
                  <span className={`text-xs font-medium ${
                    selected.trajectory === "accelerating" ? "text-red-400" :
                    selected.trajectory === "plateauing" ? "text-yellow-400" : "text-green-400"
                  }`}>
                    {selected.trajectory}
                  </span>
                </div>
              )}
            </div>

            {selected.bridge_recommendation && (
              <div className="mt-4 pt-4 border-t border-gray-800">
                <p className="text-xs text-gray-500 uppercase tracking-wide mb-2">Bridge strategy</p>
                <p className="text-sm text-gray-300">{selected.bridge_recommendation}</p>
              </div>
            )}
          </div>
        ) : (
          <div className="flex-1 min-w-64 p-5 bg-gray-900/50 border border-dashed border-gray-800 rounded-xl flex items-center justify-center">
            <p className="text-gray-600 text-sm">Click a skill to see its displacement profile</p>
          </div>
        )}
      </div>

      {/* Quadrant summary cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mt-8">
        {Object.entries(QUADRANT_LABELS).map(([q, meta]) => (
          <div key={q} className="p-4 bg-gray-900 border border-gray-800 rounded-xl">
            <p className={`text-sm font-medium ${meta.color}`}>{meta.label}</p>
            <p className="text-2xl font-bold mt-1">{(grouped[q] || []).length}</p>
            <p className="text-xs text-gray-500 mt-1">skills</p>
          </div>
        ))}
      </div>

      {skills.length === 0 && (
        <p className="text-gray-500 text-sm mt-8 text-center">No displacement data — run a scan with displacement step enabled.</p>
      )}
    </div>
  );
}
