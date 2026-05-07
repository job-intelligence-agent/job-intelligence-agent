import { useEffect, useRef, useState, useCallback, memo } from "react"
import { useSearchParams } from "react-router-dom"
import axios from "axios"
import { motion, AnimatePresence } from "framer-motion"
import {
  LineChart, Line, XAxis, YAxis, Tooltip, ReferenceLine,
  ResponsiveContainer,
} from "recharts"
import * as d3 from "d3"

// ─── Types ────────────────────────────────────────────────────────────────────

interface SkillDisplacement {
  canonical_name: string
  frequency_pct: number
  hard_req_pct: number
  ai_risk_score: number
  ai_risk_trajectory: string
  quadrant: string
  irreplaceability_score: number
  urgency_score: number
  half_life_months: number | null
  bridge_recommendation: string
  co_occurrences: Array<{ skill: string; pct: number }>
  user_has_skill: boolean
  cluster_id: string
  ai_tasks_pct: number
  confidence_low: number
  confidence_high: number
  history: Array<{ recorded_at: string; frequency_pct: number }>
  displacement_scored_at: string | null
}

interface ClusterUrgency {
  cluster_id: string
  cluster_name: string
  skills: string[]
  urgency_now: number
  urgency_6m: number
  urgency_12m: number
  urgency_24m: number
}

interface TimelineEvent {
  event_type: string
  skill_name: string | null
  zone: string | null
  description: string
  timestamp: string
  is_projected: boolean
  urgency: number
}

interface DisplacementPageData {
  scan_id: number
  role_target: string
  total_skills: number
  skills: SkillDisplacement[]
  clusters: ClusterUrgency[]
  timeline_events: TimelineEvent[]
  resume_drift_score: number | null
  scan_count: number
  career_resilience_score: number | null
  one_move_recommendation: string | null
}

// ─── Constants ────────────────────────────────────────────────────────────────

const ZONE_COLOR: Record<string, string> = {
  future_proof: "#22c55e",
  leverage: "#3b82f6",
  endangered: "#f59e0b",
  commoditized: "#6b7280",
}

const ZONE_BG: Record<string, string> = {
  future_proof: "rgba(34,197,94,0.06)",
  leverage: "rgba(59,130,246,0.06)",
  endangered: "rgba(245,158,11,0.08)",
  commoditized: "rgba(107,114,128,0.06)",
}

const ZONE_LABEL: Record<string, string> = {
  future_proof: "AI Makes You More Valuable",
  leverage: "High Demand — Evolving Fast",
  endangered: "AI Is Eating This Skill",
  commoditized: "Table Stakes — Not a Differentiator",
}

const TRAJ_COLOR: Record<string, string> = {
  accelerating: "#ef4444",
  declining: "#f97316",
  stable: "#6b7280",
  plateauing: "#f59e0b",
  improving: "#22c55e",
}

const LINE_PALETTE = [
  "#3b82f6","#22c55e","#f59e0b","#ef4444","#a855f7",
  "#06b6d4","#f97316","#ec4899","#84cc16","#14b8a6",
  "#8b5cf6","#fb923c",
]

const URGENCY_BG: Record<number, string> = {
  1: "#0f2010", 2: "#0f2010", 3: "#1a3a0a", 4: "#1a3a0a",
  5: "#3d2a00", 6: "#3d2a00", 7: "#3d1500", 8: "#3d1500",
  9: "#2d0000", 10: "#2d0000",
}

const URGENCY_BORDER: Record<number, string> = {
  1: "#22c55e", 2: "#22c55e", 3: "#4ade80", 4: "#4ade80",
  5: "#f59e0b", 6: "#f59e0b", 7: "#f97316", 8: "#f97316",
  9: "#ef4444", 10: "#ef4444",
}

// ─── Urgency Gauge ─────────────────────────────────────────────────────────────

function UrgencyGauge({ score }: { score: number }) {
  const color = score <= 3 ? "#22c55e" : score <= 6 ? "#f59e0b" : "#ef4444"
  const r = 34, cx = 40, cy = 40
  const circ = 2 * Math.PI * r
  const dash = circ * (score / 10)
  return (
    <div className="flex flex-col items-center">
      <svg width={80} height={80}>
        <circle cx={cx} cy={cy} r={r} fill="none" stroke="#1e1e2e" strokeWidth={6} />
        <circle cx={cx} cy={cy} r={r} fill="none" stroke={color} strokeWidth={6}
          strokeDasharray={`${dash} ${circ}`} strokeLinecap="round"
          transform={`rotate(-90 ${cx} ${cy})`} />
        <text x={cx} y={cy + 1} textAnchor="middle" dominantBaseline="middle"
          fill="white" fontSize={18} fontWeight={700}>{score.toFixed(1)}</text>
      </svg>
      <span className="text-[11px] text-gray-400 uppercase tracking-wide mt-0.5">Urgency</span>
    </div>
  )
}

// ─── Half-life bar ─────────────────────────────────────────────────────────────

function HalfLifeBar({ months }: { months: number | null }) {
  if (months === null) {
    return (
      <div>
        <div className="text-[11px] text-gray-400 uppercase tracking-wider mb-1">Estimated Viability</div>
        <div className="text-green-400 text-sm flex items-center gap-1.5">∞ No expiry projected</div>
      </div>
    )
  }
  const pct = Math.min(1, months / 120)
  const color = pct > 0.6 ? "#22c55e" : pct > 0.3 ? "#f59e0b" : "#ef4444"
  return (
    <div>
      <div className="text-[11px] text-gray-400 uppercase tracking-wider mb-1">Estimated Viability</div>
      <div className="flex items-center gap-2">
        <div className="flex-1 h-1.5 rounded-full bg-[#1e1e2e] overflow-hidden">
          <motion.div className="h-full rounded-full" style={{ backgroundColor: color }}
            initial={{ width: 0 }} animate={{ width: `${pct * 100}%` }}
            transition={{ duration: 0.8, ease: "easeOut" }} />
        </div>
        <span className="text-white text-sm font-medium whitespace-nowrap">~{months}mo</span>
      </div>
    </div>
  )
}

// ─── Score bar ─────────────────────────────────────────────────────────────────

function ScoreBar({ value, invert = false }: { value: number; invert?: boolean }) {
  const color = invert
    ? (value > 65 ? "#ef4444" : value > 40 ? "#f59e0b" : "#22c55e")
    : (value > 65 ? "#22c55e" : value > 40 ? "#f59e0b" : "#ef4444")
  return (
    <div className="w-full h-1 bg-[#1e1e2e] rounded-full mt-1 overflow-hidden">
      <motion.div className="h-full rounded-full" style={{ backgroundColor: color }}
        initial={{ width: 0 }} animate={{ width: `${value}%` }}
        transition={{ duration: 0.6, ease: "easeOut" }} />
    </div>
  )
}

// ─── Side Intelligence Panel ───────────────────────────────────────────────────

function SidePanel({ skill, onClose }: { skill: SkillDisplacement | null; onClose: () => void }) {
  const zoneColor = skill ? ZONE_COLOR[skill.quadrant] : "#6b7280"

  return (
    <div className="w-[370px] shrink-0">
      <AnimatePresence mode="wait">
        {skill ? (
          <motion.div key={skill.canonical_name}
            initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 20 }}
            transition={{ duration: 0.2 }}
            className="bg-[#0d0d15] border border-[#1e1e2e] rounded-2xl p-5 flex flex-col gap-4 overflow-y-auto"
            style={{ maxHeight: 560 }}>

            {/* Header */}
            <div className="flex items-start justify-between gap-2">
              <div className="flex-1 min-w-0">
                <h3 className="text-xl font-bold text-white capitalize leading-tight">{skill.canonical_name}</h3>
                <span className="inline-block mt-1 px-2 py-0.5 rounded-full text-[11px] font-semibold uppercase"
                  style={{ backgroundColor: zoneColor + "22", border: `1px solid ${zoneColor}60`, color: zoneColor }}>
                  {skill.quadrant.replace("_", " ")}
                </span>
                <p className="text-[11px] text-gray-500 mt-1 leading-tight">{ZONE_LABEL[skill.quadrant]}</p>
              </div>
              <div className="flex items-center gap-2">
                <UrgencyGauge score={skill.urgency_score} />
                <button onClick={onClose} className="text-gray-500 hover:text-white text-lg leading-none">✕</button>
              </div>
            </div>

            {/* Metrics */}
            <div className="grid grid-cols-3 gap-2">
              {[
                { label: "Irreplaceability", value: skill.irreplaceability_score, invert: false },
                { label: "AI Risk", value: skill.ai_risk_score, invert: true },
                { label: "Demand", value: skill.frequency_pct, invert: false },
              ].map(m => (
                <div key={m.label} className="bg-[#12121a] rounded-xl p-2.5">
                  <div className="text-[9px] text-gray-400 uppercase tracking-wider leading-tight">{m.label}</div>
                  <div className="text-lg font-bold text-white mt-0.5">{m.value.toFixed(0)}<span className="text-[10px] text-gray-500">/100</span></div>
                  <ScoreBar value={m.value} invert={m.invert} />
                </div>
              ))}
            </div>

            {/* Confidence + AI tasks */}
            <div className="flex items-center justify-between text-sm gap-3">
              <span className="text-gray-400 text-[12px]">Risk confidence band</span>
              <span className="text-white font-medium text-[12px]">{skill.confidence_low.toFixed(0)}–{skill.confidence_high.toFixed(0)}</span>
            </div>
            <div className="flex items-center justify-between text-sm gap-3">
              <span className="text-gray-400 text-[12px]">AI handles today</span>
              <span className="text-white font-medium text-[12px]">{skill.ai_tasks_pct.toFixed(0)}% of tasks</span>
            </div>

            {/* Half-life */}
            <HalfLifeBar months={skill.half_life_months} />

            {/* Trajectory */}
            <div>
              <div className="text-[11px] text-gray-400 uppercase tracking-wider mb-1">Trajectory</div>
              <div className="flex items-center gap-2">
                <span className="text-xl">
                  {skill.ai_risk_trajectory === "improving" ? "↗" : skill.ai_risk_trajectory === "stable" || skill.ai_risk_trajectory === "plateauing" ? "→" : "↘"}
                </span>
                <span className="text-sm font-medium capitalize" style={{ color: TRAJ_COLOR[skill.ai_risk_trajectory] || "#6b7280" }}>
                  {skill.ai_risk_trajectory === "accelerating" ? "Accelerating toward risk" :
                   skill.ai_risk_trajectory === "declining" ? "Declining — act within window" :
                   skill.ai_risk_trajectory === "improving" ? "Moving away from risk" :
                   skill.ai_risk_trajectory === "plateauing" ? "Plateauing — monitor closely" : "Holding steady"}
                </span>
              </div>
            </div>

            {/* Bridge strategy */}
            <div className="border-t border-[#1e1e2e] pt-3">
              <div className="text-[10px] text-gray-400 uppercase tracking-widest mb-2">Bridge Strategy</div>
              <div className="bg-[#12121a] rounded-xl p-3 text-[13px] text-white leading-relaxed">
                {skill.bridge_recommendation || "No bridge recommendation available."}
              </div>
            </div>

            {/* Co-occurrences */}
            {skill.co_occurrences.length > 0 && (
              <div>
                <div className="text-[11px] text-gray-400 uppercase tracking-wider mb-2">Often appears with</div>
                <div className="flex flex-wrap gap-1.5">
                  {skill.co_occurrences.slice(0, 6).map(co => (
                    <span key={co.skill} className="px-2 py-0.5 rounded-full bg-[#1e1e2e] text-[11px] text-white">
                      {co.skill} · {co.pct || "–"}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* Resume possession */}
            <div className={`text-[12px] px-3 py-2 rounded-lg ${skill.user_has_skill ? "bg-green-900/20 text-green-400 border border-green-900/40" : "bg-amber-900/20 text-amber-400 border border-amber-900/40"}`}>
              {skill.user_has_skill ? "✓ In your resume" : "✗ Not in your resume — market gap"}
            </div>
          </motion.div>
        ) : (
          <div className="bg-[#0d0d15] border border-[#1e1e2e] rounded-2xl flex items-center justify-center text-gray-500 text-sm" style={{ height: 200 }}>
            Click any skill to see its full intelligence profile
          </div>
        )}
      </AnimatePresence>
    </div>
  )
}

// ─── Skill Bubble ──────────────────────────────────────────────────────────────

const SkillBubble = memo(function SkillBubble({
  skill, x, y, isSelected, dimmed, onClick,
}: {
  skill: SkillDisplacement; x: number; y: number
  isSelected: boolean; dimmed: boolean; onClick: () => void
}) {
  const diameter = 20 + (skill.frequency_pct / 100) * 36
  const r = diameter / 2
  const color = ZONE_COLOR[skill.quadrant]
  const isEndangered = skill.quadrant === "endangered"

  return (
    <motion.g initial={{ opacity: 0 }} animate={{ opacity: dimmed ? 0.18 : 1, x, y }}
      transition={{ type: "spring", stiffness: 100, damping: 18, delay: Math.random() * 0.35 }}
      onClick={onClick} style={{ cursor: "pointer" }}>

      {isEndangered && (
        <motion.circle r={r + 5} fill="none" stroke={color} strokeWidth={1.5}
          animate={{ r: [r + 5, r + 16], opacity: [0.5, 0] }}
          transition={{ duration: 2.5, repeat: Infinity, ease: "easeOut" }} />
      )}

      <motion.circle r={r}
        fill={skill.user_has_skill ? color : "transparent"}
        stroke={color} strokeWidth={2}
        strokeDasharray={skill.user_has_skill ? undefined : "4 3"}
        opacity={skill.user_has_skill ? 0.85 : 0.65}
        whileHover={{ scale: 1.18 }} />

      {isSelected && <circle r={r + 6} fill="none" stroke="white" strokeWidth={2} opacity={0.9} />}

      {diameter >= 32 && (
        <text textAnchor="middle" dominantBaseline="middle" fill="white" fontSize={8} fontWeight={600}
          style={{ pointerEvents: "none", userSelect: "none" }}>
          {skill.canonical_name.length > 9 ? skill.canonical_name.slice(0, 8) + "…" : skill.canonical_name}
        </text>
      )}

      <text x={r + 1} y={-(r + 1)} fontSize={9} fontWeight={700}
        fill={TRAJ_COLOR[skill.ai_risk_trajectory] || "#6b7280"} style={{ pointerEvents: "none" }}>
        {skill.ai_risk_trajectory === "improving" ? "↗" : skill.ai_risk_trajectory === "stable" || skill.ai_risk_trajectory === "plateauing" ? "→" : "↘"}
      </text>
    </motion.g>
  )
})

// ─── Section 1: Living Quadrant Matrix ────────────────────────────────────────

function QuadrantMatrix({ skills, activeFilter, searchQuery, onSkillClick, selectedSkill }: {
  skills: SkillDisplacement[]; activeFilter: string; searchQuery: string
  onSkillClick: (s: SkillDisplacement) => void; selectedSkill: SkillDisplacement | null
}) {
  const W = 680, H = 520, PAD = 44

  function pos(s: SkillDisplacement) {
    return {
      x: PAD + (s.ai_risk_score / 100) * (W - PAD * 2),
      y: PAD + ((100 - s.irreplaceability_score) / 100) * (H - PAD * 2),
    }
  }

  function isDimmed(s: SkillDisplacement) {
    if (searchQuery && !s.canonical_name.toLowerCase().includes(searchQuery.toLowerCase())) return true
    if (activeFilter === "my_skills" && !s.user_has_skill) return true
    if (activeFilter === "my_gaps" && s.user_has_skill) return true
    if (activeFilter === "avoid" && !(s.quadrant === "commoditized" && s.ai_risk_trajectory === "declining")) return true
    return false
  }

  const quadrantLabels = [
    { id: "future_proof", x: W * 0.05, y: 18 },
    { id: "leverage",     x: W * 0.55, y: 18 },
    { id: "commoditized", x: W * 0.05, y: H / 2 + 18 },
    { id: "endangered",   x: W * 0.55, y: H / 2 + 18 },
  ]

  return (
    <svg width="100%" height={H} viewBox={`0 0 ${W} ${H}`} className="overflow-visible">
      {/* Quadrant backgrounds */}
      <rect x={0} y={0} width={W/2} height={H/2} fill={ZONE_BG.future_proof} />
      <rect x={W/2} y={0} width={W/2} height={H/2} fill={ZONE_BG.leverage} />
      <rect x={0} y={H/2} width={W/2} height={H/2} fill={ZONE_BG.commoditized} />
      <rect x={W/2} y={H/2} width={W/2} height={H/2} fill={ZONE_BG.endangered} />

      {/* Grid */}
      {[25, 50, 75].map(v => (
        <g key={v}>
          <line x1={PAD + (v/100)*(W-PAD*2)} y1={0} x2={PAD + (v/100)*(W-PAD*2)} y2={H} stroke="#ffffff" strokeWidth={0.4} opacity={0.07} />
          <line x1={0} y1={PAD + ((100-v)/100)*(H-PAD*2)} x2={W} y2={PAD + ((100-v)/100)*(H-PAD*2)} stroke="#ffffff" strokeWidth={0.4} opacity={0.07} />
        </g>
      ))}

      {/* Dividers */}
      <line x1={W/2} y1={0} x2={W/2} y2={H} stroke="#2a2a3e" strokeWidth={1} strokeDasharray="6 4" />
      <line x1={0} y1={H/2} x2={W} y2={H/2} stroke="#2a2a3e" strokeWidth={1} strokeDasharray="6 4" />

      {/* Quadrant labels */}
      {quadrantLabels.map(q => (
        <text key={q.id} x={q.x} y={q.y} fill={ZONE_COLOR[q.id]} fontSize={10} fontWeight={700} letterSpacing="0.06em">
          {q.id.replace("_", " ").toUpperCase()}
        </text>
      ))}

      {/* Axis labels */}
      <text x={W/2} y={H - 6} textAnchor="middle" fill="#6b7280" fontSize={11}>AI Risk → (higher = more replaceable)</text>
      <text x={8} y={H/2} textAnchor="middle" fill="#6b7280" fontSize={11} transform={`rotate(-90 8 ${H/2})`}>Irreplaceability ↑</text>

      {/* Bubbles */}
      {skills.map(s => {
        const { x, y } = pos(s)
        return (
          <SkillBubble key={s.canonical_name} skill={s} x={x} y={y}
            isSelected={selectedSkill?.canonical_name === s.canonical_name}
            dimmed={isDimmed(s)}
            onClick={() => onSkillClick(s)} />
        )
      })}
    </svg>
  )
}

// ─── Section 2: Skill Timeline River ──────────────────────────────────────────

function TimelineRiver({ skills }: { skills: SkillDisplacement[] }) {
  const [filterMode, setFilterMode] = useState<"top8" | "endangered" | "all">("top8")
  const [highlighted, setHighlighted] = useState<string | null>(null)

  const visible = skills.filter(s =>
    filterMode === "top8" ? skills.indexOf(s) < 8 :
    filterMode === "endangered" ? s.quadrant === "endangered" || s.quadrant === "commoditized" : true
  )

  // Synthesize 5-point trend data from trajectory
  const chartData = [
    { label: "6mo ago" }, { label: "3mo ago" },
    { label: "Today" }, { label: "+3mo" }, { label: "+6mo (proj)" },
  ].map((d, i) => {
    const row: Record<string, unknown> = { label: d.label }
    visible.forEach(s => {
      const delta = s.ai_risk_trajectory === "accelerating" ? 6 : s.ai_risk_trajectory === "declining" ? -4 : s.ai_risk_trajectory === "plateauing" ? 1 : 0
      row[s.canonical_name] = Math.max(0, Math.min(100, s.ai_risk_score + (i - 2) * delta * 0.6))
    })
    return row
  })

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-3 flex-wrap">
        {([["top8","Top 8"],["endangered","At-Risk Only"],["all","All"]] as const).map(([m, lbl]) => (
          <button key={m} onClick={() => setFilterMode(m)}
            className={`px-3 py-1 rounded-lg text-sm transition-all ${filterMode === m ? "bg-blue-600 text-white" : "bg-[#1e1e2e] text-gray-400 hover:text-white"}`}>{lbl}</button>
        ))}
        <span className="text-gray-500 text-sm">{visible.length} skills</span>
      </div>

      <ResponsiveContainer width="100%" height={280}>
        <LineChart data={chartData} margin={{ top: 8, right: 70, bottom: 8, left: 0 }}>
          <XAxis dataKey="label" tick={{ fill: "#6b7280", fontSize: 11 }} axisLine={false} tickLine={false} />
          <YAxis domain={[0, 100]} tick={{ fill: "#6b7280", fontSize: 10 }} axisLine={false} tickLine={false} />
          <Tooltip contentStyle={{ background: "#1e1e2e", border: "1px solid #2a2a3e", borderRadius: 8 }}
            labelStyle={{ color: "#fff", fontWeight: 600 }} itemStyle={{ color: "#9ca3af" }} />
          <ReferenceLine y={65} stroke="#f59e0b" strokeDasharray="4 2" strokeWidth={1}
            label={{ value: "Risk Threshold", position: "insideRight", fill: "#f59e0b", fontSize: 10 }} />
          {visible.map((s, i) => (
            <Line key={s.canonical_name} type="monotone" dataKey={s.canonical_name}
              stroke={LINE_PALETTE[i % LINE_PALETTE.length]}
              strokeWidth={highlighted === s.canonical_name ? 3 : highlighted ? 1 : 2}
              opacity={highlighted && highlighted !== s.canonical_name ? 0.2 : 1}
              dot={false} activeDot={{ r: 4 }}
              onClick={() => setHighlighted(p => p === s.canonical_name ? null : s.canonical_name)} />
          ))}
        </LineChart>
      </ResponsiveContainer>

      <div className="flex flex-wrap gap-2">
        {visible.map((s, i) => (
          <button key={s.canonical_name}
            onClick={() => setHighlighted(p => p === s.canonical_name ? null : s.canonical_name)}
            className={`flex items-center gap-1.5 px-2 py-1 rounded text-xs transition-all ${highlighted === s.canonical_name ? "bg-white/10" : "opacity-60 hover:opacity-100"}`}>
            <span className="w-3 h-0.5 rounded-full inline-block" style={{ backgroundColor: LINE_PALETTE[i % LINE_PALETTE.length] }} />
            <span className="text-gray-300 capitalize">{s.canonical_name}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

// ─── Section 3: Cluster Risk Map ──────────────────────────────────────────────

function ClusterRiskMap({ skills, onSkillClick }: { skills: SkillDisplacement[]; onSkillClick: (s: SkillDisplacement) => void }) {
  const svgRef = useRef<SVGSVGElement>(null)
  const W = 860, H = 440

  useEffect(() => {
    if (!svgRef.current || skills.length === 0) return
    const svg = d3.select(svgRef.current)
    svg.selectAll("*").remove()

    type N = d3.SimulationNodeDatum & { skill: SkillDisplacement }
    const nodes: N[] = skills.map(s => ({ skill: s }))
    const idx = new Map(nodes.map((n, i) => [n.skill.canonical_name, i]))

    interface L { source: number; target: number; w: number }
    const links: L[] = []
    skills.forEach(s => {
      s.co_occurrences.slice(0, 3).forEach(co => {
        const ti = idx.get(co.skill), si = idx.get(s.canonical_name)
        if (ti !== undefined && si !== undefined && si < ti)
          links.push({ source: si, target: ti, w: 0.35 })
      })
    })

    const sim = d3.forceSimulation(nodes)
      .force("link", d3.forceLink(links).distance(75).strength(0.25))
      .force("charge", d3.forceManyBody().strength(-100))
      .force("center", d3.forceCenter(W / 2, H / 2))
      .force("col", d3.forceCollide<N>().radius(d => 8 + (d.skill.frequency_pct / 100) * 14 + 8))

    const g = svg.append("g")

    const linkSel = g.append("g").selectAll("line").data(links).join("line")
      .attr("stroke", "#2a2a3e").attr("stroke-opacity", 0.55)
      .attr("stroke-width", (d: L) => Math.max(0.5, d.w * 2.5))

    const dragBehavior = d3.drag<SVGGElement, N>()
      .on("start", (e, d) => { if (!e.active) sim.alphaTarget(0.3).restart(); d.fx = d.x; d.fy = d.y })
      .on("drag", (e, d) => { d.fx = e.x; d.fy = e.y })
      .on("end", (e, d) => { if (!e.active) sim.alphaTarget(0); d.fx = null; d.fy = null })

    const nodeG = g.append("g").selectAll<SVGGElement, N>("g").data(nodes).join("g")
      .style("cursor", "pointer")
      .on("click", (_: MouseEvent, d: N) => onSkillClick(d.skill))
      .call(dragBehavior)

    nodeG.append("circle")
      .attr("r", (d: N) => 8 + (d.skill.frequency_pct / 100) * 14)
      .attr("fill", (d: N) => d.skill.user_has_skill ? ZONE_COLOR[d.skill.quadrant] : "transparent")
      .attr("stroke", (d: N) => ZONE_COLOR[d.skill.quadrant])
      .attr("stroke-width", 2)
      .attr("stroke-dasharray", (d: N) => d.skill.user_has_skill ? null : "4 2")
      .attr("opacity", 0.85)

    nodeG.filter((d: N) => 8 + (d.skill.frequency_pct / 100) * 14 >= 12)
      .append("text").attr("text-anchor", "middle").attr("dy", "0.3em")
      .attr("font-size", 8).attr("fill", "white").attr("pointer-events", "none")
      .text((d: N) => d.skill.canonical_name.slice(0, 9))

    nodeG.on("mouseover", function (_: MouseEvent, d: N) {
      d3.select(this).select("circle").attr("opacity", 1)
      linkSel.attr("stroke-opacity", (l: L) => {
        const s = typeof l.source === "object" ? (l.source as N).skill?.canonical_name : null
        const t = typeof l.target === "object" ? (l.target as N).skill?.canonical_name : null
        return s === d.skill.canonical_name || t === d.skill.canonical_name ? 1 : 0.08
      })
    }).on("mouseout", function () {
      d3.select(this).select("circle").attr("opacity", 0.85)
      linkSel.attr("stroke-opacity", 0.55)
    })

    sim.on("tick", () => {
      linkSel
        .attr("x1", (d: L) => ((d.source as unknown) as N).x ?? 0)
        .attr("y1", (d: L) => ((d.source as unknown) as N).y ?? 0)
        .attr("x2", (d: L) => ((d.target as unknown) as N).x ?? 0)
        .attr("y2", (d: L) => ((d.target as unknown) as N).y ?? 0)
      nodeG.attr("transform", (d: N) => `translate(${d.x ?? 0},${d.y ?? 0})`)
    })

    svg.call(d3.zoom<SVGSVGElement, unknown>().scaleExtent([0.4, 3])
      .on("zoom", e => g.attr("transform", e.transform.toString())))

    return () => { sim.stop() }
  }, [skills, onSkillClick])

  return (
    <div className="relative">
      <svg ref={svgRef} width="100%" height={H} viewBox={`0 0 ${W} ${H}`} />
      <div className="absolute top-2 right-2 text-[11px] text-gray-600">Drag · Scroll to zoom</div>
    </div>
  )
}

// ─── Section 4: Urgency Heatmap ───────────────────────────────────────────────

function UrgencyHeatmap({ clusters }: { clusters: ClusterUrgency[] }) {
  const cols: Array<{ key: keyof ClusterUrgency; label: string }> = [
    { key: "urgency_now", label: "Now" },
    { key: "urgency_6m",  label: "6 Months" },
    { key: "urgency_12m", label: "12 Months" },
    { key: "urgency_24m", label: "24 Months" },
  ]
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr>
            <th className="text-left text-gray-400 text-xs uppercase tracking-wider pb-3 pr-8 font-medium">Domain</th>
            {cols.map(c => <th key={c.key} className="text-center text-gray-400 text-xs uppercase tracking-wider pb-3 px-4 font-medium">{c.label}</th>)}
            <th className="text-left text-gray-400 text-xs uppercase tracking-wider pb-3 pl-6 font-medium">Skills</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#1e1e2e]">
          {clusters.map(c => (
            <tr key={c.cluster_id} className="hover:bg-white/[0.015] transition-colors">
              <td className="py-3 pr-8 text-white font-medium capitalize">{c.cluster_name}</td>
              {cols.map(col => {
                const val = c[col.key] as number
                const ri = Math.round(Math.min(10, Math.max(1, val))) as keyof typeof URGENCY_BG
                const isHigh = val >= 8
                return (
                  <td key={col.key} className="py-2 px-4">
                    <motion.div
                      className="w-12 h-9 flex items-center justify-center rounded-lg text-white font-bold text-sm mx-auto"
                      style={{ backgroundColor: URGENCY_BG[ri], border: `1px solid ${URGENCY_BORDER[ri]}` }}
                      animate={isHigh ? { opacity: [1, 0.6, 1] } : {}}
                      transition={isHigh ? { duration: 1.5, repeat: Infinity } : {}}>
                      {val.toFixed(1)}
                    </motion.div>
                  </td>
                )
              })}
              <td className="py-3 pl-6">
                <div className="flex flex-wrap gap-1">
                  {c.skills.slice(0, 3).map(sk => (
                    <span key={sk} className="px-1.5 py-0.5 bg-[#1e1e2e] text-gray-300 text-[10px] rounded capitalize">{sk}</span>
                  ))}
                  {c.skills.length > 3 && <span className="text-gray-500 text-[10px]">+{c.skills.length - 3}</span>}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// ─── Section 5: Personal Displacement Timeline ────────────────────────────────

function DisplacementTimeline({ events, scanCount }: { events: TimelineEvent[]; scanCount: number }) {
  const [filter, setFilter] = useState<"all" | "projected" | "today">("all")

  if (scanCount < 2) return (
    <div className="flex flex-col items-center gap-3 py-10 text-center">
      <div className="text-4xl">🔮</div>
      <div className="text-white font-semibold">Run more scans to unlock projections</div>
      <div className="text-gray-400 text-sm max-w-md">You need at least 2 completed scans to see how your displacement profile shifts over time. Projections appear after your second scan.</div>
    </div>
  )

  const filtered = events.filter(e =>
    filter === "all" ? true :
    filter === "projected" ? e.is_projected :
    !e.is_projected
  )

  return (
    <div className="flex flex-col gap-4">
      <div className="flex gap-3">
        {([["all","All",events.length],["today","Today",events.filter(e=>!e.is_projected).length],["projected","Projected",events.filter(e=>e.is_projected).length]] as const).map(([k,lbl,cnt]) => (
          <button key={k} onClick={() => setFilter(k)}
            className={`flex items-center gap-2 px-3 py-1 rounded-lg text-sm transition-all ${filter === k ? "bg-blue-600 text-white" : "bg-[#1e1e2e] text-gray-400 hover:text-white"}`}>
            {lbl} <span className="text-[11px] bg-white/10 px-1.5 py-0.5 rounded-full">{cnt}</span>
          </button>
        ))}
      </div>

      <div className="relative overflow-y-auto pr-1" style={{ maxHeight: 420, scrollbarWidth: "thin", scrollbarColor: "#3b82f6 #2a2a3e" }}>
        <div className="absolute left-3 top-0 bottom-0 w-0.5 bg-[#1e1e2e]" />
        <div className="flex flex-col gap-3 pl-9">
          {filtered.map((ev, i) => {
            const zc = ev.zone ? ZONE_COLOR[ev.zone] : "#6b7280"
            return (
              <motion.div key={i} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.025 }} className="relative">
                <div className="absolute -left-[22px] top-4 w-2.5 h-2.5 rounded-full border-2"
                  style={{ borderColor: zc, backgroundColor: ev.is_projected ? "transparent" : zc }} />
                <div className="rounded-xl p-4" style={{
                  backgroundColor: ev.is_projected ? "#0a0a0f" : "#12121a",
                  borderLeft: `3px ${ev.is_projected ? "dashed" : "solid"} ${zc}`,
                }}>
                  <div className="flex items-center justify-between gap-2 mb-1.5">
                    <div className="flex items-center gap-2">
                      {ev.is_projected
                        ? <span className="text-[10px] font-bold uppercase tracking-widest text-gray-400 border border-gray-600 px-2 py-0.5 rounded">PROJECTED</span>
                        : <span className="text-[10px] font-bold uppercase tracking-widest text-white bg-blue-600 px-2 py-0.5 rounded">TODAY</span>}
                      {ev.skill_name && <span className="text-xs text-gray-400 capitalize">{ev.skill_name}</span>}
                    </div>
                    <span className="text-xs font-semibold px-2 py-0.5 rounded-full"
                      style={{ backgroundColor: zc + "22", color: zc }}>
                      U{ev.urgency.toFixed(0)}
                    </span>
                  </div>
                  <p className={`text-sm leading-relaxed ${ev.is_projected ? "text-gray-300" : "text-white"}`}>{ev.description}</p>
                </div>
              </motion.div>
            )
          })}
        </div>
      </div>
    </div>
  )
}

// ─── Career Resilience Badge ───────────────────────────────────────────────────

function ResilienceBadge({ score }: { score: number }) {
  const color = score >= 70 ? "#22c55e" : score >= 50 ? "#3b82f6" : score >= 35 ? "#f59e0b" : "#ef4444"
  const label = score >= 70 ? "Strong" : score >= 50 ? "Moderate" : score >= 35 ? "At Risk" : "Vulnerable"
  return (
    <div className="flex items-center gap-3 bg-[#12121a] border border-[#1e1e2e] rounded-xl px-4 py-2">
      <div>
        <div className="text-[10px] text-gray-400 uppercase tracking-wider">Career Resilience</div>
        <div className="text-2xl font-bold leading-none mt-0.5" style={{ color }}>{score.toFixed(0)}</div>
      </div>
      <div>
        <div className="text-sm font-semibold" style={{ color }}>{label}</div>
        <div className="text-[10px] text-gray-500">vs. AI displacement</div>
      </div>
    </div>
  )
}

// ─── Section Card ──────────────────────────────────────────────────────────────

function SectionCard({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  return (
    <div className="bg-[#12121a] border border-[#1e1e2e] rounded-2xl p-6">
      <div className="mb-5">
        <h2 className="text-lg font-semibold text-white">{title}</h2>
        <p className="text-[13px] text-gray-400 mt-0.5">{subtitle}</p>
      </div>
      {children}
    </div>
  )
}

// ─── Skeleton ─────────────────────────────────────────────────────────────────

function Skeleton({ h }: { h: string }) {
  return <div className="bg-[#12121a] border border-[#1e1e2e] rounded-2xl animate-pulse" style={{ height: h }} />
}

// ─── Main Page ─────────────────────────────────────────────────────────────────

export default function Displacement() {
  const [searchParams] = useSearchParams()
  const [scanId, setScanId] = useState<number | null>(null)
  const [data, setData] = useState<DisplacementPageData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedSkill, setSelectedSkill] = useState<SkillDisplacement | null>(null)
  const [activeFilter, setActiveFilter] = useState("all")
  const [searchQuery, setSearchQuery] = useState("")
  const [activeZone, setActiveZone] = useState<string | null>(null)

  useEffect(() => {
    const pid = searchParams.get("scan")
    if (pid) { setScanId(parseInt(pid)); return }
    axios.get("/api/history/scans?limit=5").then(r => {
      const done = (r.data as any[]).find(s => s.status === "completed")
      if (done) setScanId(done.id)
      else setError("No completed scans found. Run a scan first.")
    }).catch(() => setError("Failed to load scan history."))
  }, [searchParams])

  useEffect(() => {
    if (!scanId) return
    setLoading(true)
    axios.get(`/api/results/${scanId}/displacement`)
      .then(r => { setData(r.data); setLoading(false) })
      .catch(err => { setError(err.response?.data?.detail || "Failed to load data"); setLoading(false) })
  }, [scanId])

  const handleSkillClick = useCallback((s: SkillDisplacement) => {
    setSelectedSkill(prev => prev?.canonical_name === s.canonical_name ? null : s)
  }, [])

  const visibleSkills = data?.skills.filter(s => !activeZone || s.quadrant === activeZone) ?? []

  const qCounts = data ? {
    future_proof: data.skills.filter(s => s.quadrant === "future_proof").length,
    leverage: data.skills.filter(s => s.quadrant === "leverage").length,
    endangered: data.skills.filter(s => s.quadrant === "endangered").length,
    commoditized: data.skills.filter(s => s.quadrant === "commoditized").length,
  } : null

  if (loading) return (
    <div className="min-h-screen bg-[#0a0a0f] p-6 flex flex-col gap-6">
      {["56px","72px","580px","350px","460px","280px","420px"].map((h, i) => <Skeleton key={i} h={h} />)}
    </div>
  )

  if (error || !data) return (
    <div className="min-h-screen bg-[#0a0a0f] flex items-center justify-center">
      <div className="text-center text-red-400">
        <div className="text-5xl mb-4">⚠</div>
        <div className="text-lg font-semibold">{error || "No data"}</div>
      </div>
    </div>
  )

  return (
    <div className="min-h-screen bg-[#0a0a0f]">

      {/* Header */}
      <div className="sticky top-0 z-50 bg-[#0a0a0f] border-b border-[#1e1e2e]" style={{ height: 56 }}>
        <div className="max-w-screen-2xl mx-auto px-6 h-full flex items-center justify-between gap-4">
          <div>
            <h1 className="text-[17px] font-semibold text-white leading-none">AI Displacement Intelligence</h1>
            <p className="text-[12px] text-gray-500 mt-0.5">Click any skill for its full intelligence profile</p>
          </div>
          <div className="flex items-center gap-3 flex-wrap">
            {data.career_resilience_score !== null && <ResilienceBadge score={data.career_resilience_score} />}

            {qCounts && Object.entries(qCounts).map(([zone, count]) => (
              <button key={zone} onClick={() => setActiveZone(p => p === zone ? null : zone)}
                className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-full text-[12px] transition-all"
                style={{ border: `1px solid ${activeZone === zone ? ZONE_COLOR[zone] : "transparent"}`, backgroundColor: activeZone === zone ? ZONE_COLOR[zone] + "20" : "#12121a" }}>
                <span className="w-2 h-2 rounded-full" style={{ backgroundColor: ZONE_COLOR[zone] }} />
                <span className="text-gray-300 capitalize">{zone.replace("_", "-")}</span>
                <span className="text-gray-500">{count}</span>
              </button>
            ))}

            <input type="text" placeholder="Search skill…" value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              className="bg-[#12121a] border border-[#1e1e2e] text-white text-sm px-3 py-1.5 rounded-lg outline-none focus:border-blue-500 w-32" />

            <div className="flex bg-[#12121a] border border-[#1e1e2e] rounded-lg overflow-hidden text-xs">
              {(["all","my_skills","my_gaps","avoid"] as const).map(f => (
                <button key={f} onClick={() => setActiveFilter(f)}
                  className={`px-3 py-1.5 transition-all ${activeFilter === f ? "bg-blue-600 text-white" : "text-gray-400 hover:text-white"}`}>
                  {f === "all" ? "All" : f === "my_skills" ? "My Skills" : f === "my_gaps" ? "My Gaps" : "Avoid"}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="max-w-screen-2xl mx-auto px-6 py-8 flex flex-col gap-10">

        {/* One Move Banner */}
        {data.one_move_recommendation && (
          <motion.div initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }}
            className="bg-gradient-to-r from-blue-950/50 to-purple-950/50 border border-blue-800/40 rounded-2xl p-5 flex items-start gap-4">
            <span className="text-2xl">🎯</span>
            <div>
              <div className="text-[11px] text-blue-400 uppercase tracking-widest font-semibold mb-1">Your Highest-Impact Next Move</div>
              <p className="text-white text-sm leading-relaxed">{data.one_move_recommendation}</p>
            </div>
          </motion.div>
        )}

        {/* S1 — Quadrant Matrix */}
        <SectionCard title="Living Quadrant Matrix" subtitle="Where are your skills right now? Bubble size = market demand frequency. Dashed = skill you don't have yet.">
          <div className="flex gap-5">
            <div className="flex-1 min-w-0">
              <QuadrantMatrix skills={visibleSkills} activeFilter={activeFilter} searchQuery={searchQuery}
                onSkillClick={handleSkillClick} selectedSkill={selectedSkill} />
            </div>
            <SidePanel skill={selectedSkill} onClose={() => setSelectedSkill(null)} />
          </div>
        </SectionCard>

        {/* S2 — Timeline River */}
        <SectionCard title="Skill Risk Timeline" subtitle="AI risk trajectory over time. Lines crossing the amber threshold signal the danger zone.">
          <TimelineRiver skills={data.skills} />
        </SectionCard>

        {/* S3 — Cluster Map */}
        <SectionCard title="Cluster Risk Map" subtitle="Skills that co-occur cluster together by force physics. If a cluster turns amber/red, the whole domain is at risk.">
          <ClusterRiskMap skills={data.skills} onSkillClick={handleSkillClick} />
        </SectionCard>

        {/* S4 — Urgency Heatmap */}
        <SectionCard title="Urgency Heatmap" subtitle="Which skill domains need attention, and when? Projected 24 months based on current velocity.">
          {data.clusters.length > 0
            ? <UrgencyHeatmap clusters={data.clusters} />
            : <p className="text-gray-500 text-sm">No cluster data for this scan.</p>}
        </SectionCard>

        {/* S5 — Timeline */}
        <SectionCard title="Personal Displacement Timeline" subtitle="The story of your profile — past analysis, today's scan, and what's coming based on trajectory.">
          <DisplacementTimeline events={data.timeline_events} scanCount={data.scan_count} />
        </SectionCard>

      </div>
    </div>
  )
}
