import { useEffect, useRef, useState, useCallback, memo } from "react"
import { useSearchParams } from "react-router-dom"
import axios from "axios"
import { motion, AnimatePresence } from "framer-motion"
import { LineChart, Line, XAxis, YAxis, Tooltip, ReferenceLine, ResponsiveContainer } from "recharts"
import * as d3 from "d3"
import { ZONE_COLOR, ZONE_BG, ZONE_LABEL, ZoneBadge, CircularGauge, zoneColor } from "../components/zones"

// ─── Types ────────────────────────────────────────────────────────────────────

interface SkillForecast {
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
}

interface ClusterFuse {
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

interface PageData {
  scan_id: number
  role_target: string
  total_skills: number
  skills: SkillForecast[]
  clusters: ClusterFuse[]
  timeline_events: TimelineEvent[]
  resume_drift_score: number | null
  scan_count: number
  career_resilience_score: number | null
  one_move_recommendation: string | null
}

// ─── Constants ────────────────────────────────────────────────────────────────

const TRAJ_COLOR: Record<string, string> = {
  accelerating: "#ef4444",
  declining:    "#f97316",
  stable:       "#6b7280",
  plateauing:   "#f59e0b",
  improving:    "#22c55e",
}

const LINE_PALETTE = [
  "#3b82f6","#22c55e","#f59e0b","#ef4444","#818cf8",
  "#06b6d4","#f97316","#ec4899","#84cc16","#14b8a6",
]

// ─── Urgency gauge ────────────────────────────────────────────────────────────

function UrgencyGauge({ score }: { score: number }) {
  const color = score <= 3 ? "#22c55e" : score <= 6 ? "#f59e0b" : "#ef4444"
  const r = 30, cx = 38, cy = 38, circ = 2 * Math.PI * r
  return (
    <div style={{ textAlign: "center" }}>
      <svg width={76} height={76}>
        <circle cx={cx} cy={cy} r={r} fill="none" stroke="#1e1e2e" strokeWidth={6} />
        <circle cx={cx} cy={cy} r={r} fill="none" stroke={color} strokeWidth={6}
          strokeDasharray={`${circ * (score / 10)} ${circ}`} strokeLinecap="round"
          transform={`rotate(-90 ${cx} ${cy})`} />
        <text x={cx} y={cy+1} textAnchor="middle" dominantBaseline="middle"
          fill={color} fontSize={18} fontWeight={700}>{score.toFixed(1)}</text>
      </svg>
      <div style={{ fontSize: 10, color: "var(--ink-3)", marginTop: -4 }}>Urgency</div>
    </div>
  )
}

// ─── Half-life bar ────────────────────────────────────────────────────────────

function HalfLifeBar({ months }: { months: number | null }) {
  if (months === null) return (
    <div>
      <div style={{ fontSize: 10, color: "var(--ink-3)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 6 }}>Estimated Viability</div>
      <div style={{ color: "#22c55e", fontSize: 13, display: "flex", alignItems: "center", gap: 6 }}>∞ No expiry projected</div>
    </div>
  )
  const pct = Math.min(1, months / 120)
  const color = pct > 0.6 ? "#22c55e" : pct > 0.3 ? "#f59e0b" : "#ef4444"
  return (
    <div>
      <div style={{ fontSize: 10, color: "var(--ink-3)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 6 }}>Estimated Viability</div>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <div style={{ flex: 1, height: 6, borderRadius: 3, background: "#1e1e2e", overflow: "hidden" }}>
          <motion.div style={{ height: "100%", borderRadius: 3, background: color }}
            initial={{ width: 0 }} animate={{ width: `${pct * 100}%` }}
            transition={{ duration: 0.8, ease: "easeOut" }} />
        </div>
        <span style={{ fontSize: 12, color: "#fff", fontWeight: 500, whiteSpace: "nowrap" }}>~{months}mo</span>
      </div>
    </div>
  )
}

// ─── Score mini-bar ───────────────────────────────────────────────────────────

function ScoreBar({ value, invert = false }: { value: number; invert?: boolean }) {
  const color = invert
    ? (value > 65 ? "#ef4444" : value > 40 ? "#f59e0b" : "#22c55e")
    : (value > 65 ? "#22c55e" : value > 40 ? "#f59e0b" : "#ef4444")
  return (
    <div style={{ width: "100%", height: 3, background: "#1e1e2e", borderRadius: 99, marginTop: 4, overflow: "hidden" }}>
      <motion.div style={{ height: "100%", borderRadius: 99, background: color }}
        initial={{ width: 0 }} animate={{ width: `${value}%` }}
        transition={{ duration: 0.6, ease: "easeOut" }} />
    </div>
  )
}

// ─── Side Intelligence Panel ──────────────────────────────────────────────────

function SidePanel({ skill, onClose }: { skill: SkillForecast | null; onClose: () => void }) {
  const zc = skill ? zoneColor(skill.quadrant) : "#6b7280"
  return (
    <div style={{ width: 380, flexShrink: 0 }}>
      <AnimatePresence mode="wait">
        {skill ? (
          <motion.div key={skill.canonical_name}
            initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 20 }}
            transition={{ duration: 0.18 }}
            style={{
              background: "var(--card)", border: "1px solid var(--divider)", borderRadius: 12,
              padding: 20, display: "flex", flexDirection: "column", gap: 16,
              maxHeight: 560, overflowY: "auto",
            }}>
            {/* Header */}
            <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12 }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <h3 style={{ fontSize: 20, fontWeight: 700, color: "#fff", marginBottom: 6 }}>{skill.canonical_name}</h3>
                <ZoneBadge zone={skill.quadrant} />
                <p style={{ fontSize: 11, color: "var(--ink-3)", marginTop: 5 }}>{ZONE_LABEL[skill.quadrant]}</p>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <UrgencyGauge score={skill.urgency_score} />
                <button onClick={onClose} style={{ color: "var(--ink-3)", background: "none", border: "none", cursor: "pointer", fontSize: 18 }}>✕</button>
              </div>
            </div>

            {/* Metrics */}
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 8 }}>
              {[
                { label: "Irreplaceability", value: skill.irreplaceability_score, invert: false },
                { label: "AI Risk",          value: skill.ai_risk_score,          invert: true },
                { label: "Demand",           value: skill.frequency_pct,          invert: false },
              ].map(m => (
                <div key={m.label} style={{ background: "#0a0a0f", borderRadius: 8, padding: "10px 10px 8px" }}>
                  <div style={{ fontSize: 9, color: "var(--ink-3)", textTransform: "uppercase", letterSpacing: "0.08em" }}>{m.label}</div>
                  <div style={{ fontSize: 18, fontWeight: 700, color: "#fff", marginTop: 2 }}>
                    {m.value.toFixed(0)}<span style={{ fontSize: 10, color: "var(--ink-3)" }}>/100</span>
                  </div>
                  <ScoreBar value={m.value} invert={m.invert} />
                </div>
              ))}
            </div>

            {/* Confidence + AI tasks */}
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
                <span style={{ color: "var(--ink-3)" }}>Risk confidence band</span>
                <span style={{ color: "#fff" }}>{skill.confidence_low?.toFixed(0) ?? "?"}–{skill.confidence_high?.toFixed(0) ?? "?"}%</span>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
                <span style={{ color: "var(--ink-3)" }}>AI handles today</span>
                <span style={{ color: "#fff" }}>{skill.ai_tasks_pct?.toFixed(0) ?? "?"}% of tasks</span>
              </div>
            </div>

            {/* Half-life */}
            <HalfLifeBar months={skill.half_life_months} />

            {/* Trajectory */}
            <div>
              <div style={{ fontSize: 10, color: "var(--ink-3)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 6 }}>Trajectory</div>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <span style={{ fontSize: 20 }}>
                  {skill.ai_risk_trajectory === "improving" ? "↗" : skill.ai_risk_trajectory === "stable" || skill.ai_risk_trajectory === "plateauing" ? "→" : "↘"}
                </span>
                <span style={{ fontSize: 13, fontWeight: 500, color: TRAJ_COLOR[skill.ai_risk_trajectory] || "#6b7280" }}>
                  {skill.ai_risk_trajectory === "accelerating" ? "Accelerating toward risk"
                    : skill.ai_risk_trajectory === "declining" ? "Declining — act within window"
                    : skill.ai_risk_trajectory === "improving" ? "Moving away from risk"
                    : skill.ai_risk_trajectory === "plateauing" ? "Plateauing — monitor closely"
                    : "Holding steady"}
                </span>
              </div>
            </div>

            {/* Bridge strategy */}
            <div style={{ borderTop: "1px solid var(--border)", paddingTop: 14 }}>
              <div style={{ fontSize: 9, color: "var(--ink-3)", textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>Bridge Strategy</div>
              <div style={{ background: "#0a0a0f", borderRadius: 8, padding: 12, fontSize: 13, color: "#fff", lineHeight: 1.6 }}>
                {skill.bridge_recommendation || "No bridge recommendation available."}
              </div>
            </div>

            {/* Co-occurrences */}
            {skill.co_occurrences.length > 0 && (
              <div>
                <div style={{ fontSize: 10, color: "var(--ink-3)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 8 }}>Often appears with</div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                  {skill.co_occurrences.slice(0, 6).map(co => (
                    <span key={co.skill} style={{ padding: "3px 8px", borderRadius: 20, background: "#1e1e2e", fontSize: 11, color: "#fff" }}>
                      {co.skill}{co.pct ? ` · ${co.pct}%` : ""}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* Resume status */}
            <div style={{
              fontSize: 12, padding: "8px 12px", borderRadius: 8,
              background: skill.user_has_skill ? "rgba(34,197,94,0.08)" : "rgba(245,158,11,0.08)",
              color: skill.user_has_skill ? "#22c55e" : "#f59e0b",
              border: `1px solid ${skill.user_has_skill ? "rgba(34,197,94,0.2)" : "rgba(245,158,11,0.2)"}`,
            }}>
              {skill.user_has_skill ? "✓ In your resume" : "✗ Not in your resume — market gap"}
            </div>
          </motion.div>
        ) : (
          <div style={{
            background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12,
            height: 200, display: "flex", alignItems: "center", justifyContent: "center",
            color: "var(--ink-3)", fontSize: 13, textAlign: "center", padding: 20,
          }}>
            Click any skill to see its full forecast profile
          </div>
        )}
      </AnimatePresence>
    </div>
  )
}

// ─── Skill Bubble ─────────────────────────────────────────────────────────────

const SkillBubble = memo(function SkillBubble({
  skill, x, y, isSelected, dimmed, onClick, animate: doAnim,
}: {
  skill: SkillForecast; x: number; y: number
  isSelected: boolean; dimmed: boolean; onClick: () => void; animate: boolean
}) {
  const diameter = 20 + (skill.frequency_pct / 100) * 36
  const r = diameter / 2
  const color = zoneColor(skill.quadrant)
  const isFading = skill.quadrant === "fading" || skill.quadrant === "endangered"
  const [hovered, setHovered] = useState(false)

  return (
    <motion.g
      initial={doAnim ? { opacity: 0, x: 340, y: 260 } : { opacity: 1, x, y }}
      animate={{ opacity: dimmed ? 0.15 : 1, x, y }}
      transition={{ type: "spring", stiffness: 80, damping: 18, delay: Math.random() * 0.4 }}
      onClick={onClick}
      onHoverStart={() => setHovered(true)}
      onHoverEnd={() => setHovered(false)}
      style={{ cursor: "pointer" }}
    >
      {/* Fading pulse ring */}
      {isFading && (
        <>
          <circle r={r + 8} fill="none" stroke={color} strokeWidth={1}>
            <animate attributeName="r" values={`${r+4};${r+22};${r+4}`} dur="2.5s" repeatCount="indefinite" />
            <animate attributeName="opacity" values="0.5;0;0.5" dur="2.5s" repeatCount="indefinite" />
          </circle>
        </>
      )}

      {/* Main bubble */}
      <motion.circle
        r={r}
        fill={skill.user_has_skill ? color : "transparent"}
        stroke={color} strokeWidth={2}
        strokeDasharray={skill.user_has_skill ? undefined : "4 3"}
        opacity={skill.user_has_skill ? 0.85 : 0.6}
        whileHover={{ scale: 1.15 }}
      />

      {isSelected && <circle r={r + 7} fill="none" stroke="white" strokeWidth={2} opacity={0.9} />}

      {/* Label inside */}
      {diameter >= 32 && (
        <text textAnchor="middle" dominantBaseline="middle" fill="white" fontSize={8} fontWeight={600}
          style={{ pointerEvents: "none", userSelect: "none" }}>
          {skill.canonical_name.length > 10 ? skill.canonical_name.slice(0, 9) + "…" : skill.canonical_name}
        </text>
      )}

      {/* Trajectory arrow */}
      <text x={r + 2} y={-(r + 2)} fontSize={9} fontWeight={700}
        fill={TRAJ_COLOR[skill.ai_risk_trajectory] || "#6b7280"}
        style={{ pointerEvents: "none" }}>
        {skill.ai_risk_trajectory === "improving" ? "↗" : skill.ai_risk_trajectory === "stable" || skill.ai_risk_trajectory === "plateauing" ? "→" : "↘"}
      </text>

      {/* Hover tooltip */}
      {hovered && (
        <foreignObject x={r + 4} y={-(r + 30)} width={140} height={56} style={{ pointerEvents: "none" }}>
          <div style={{
            background: "#12121a", border: "1px solid #2a2a3e", borderRadius: 8,
            padding: "6px 10px", fontSize: 11, color: "#fff",
          }}>
            <div style={{ fontWeight: 600 }}>{skill.canonical_name}</div>
            <div style={{ color: "#9ca3af", marginTop: 2 }}>{skill.frequency_pct.toFixed(1)}% demand · {ZONE_LABEL[skill.quadrant]}</div>
          </div>
        </foreignObject>
      )}
    </motion.g>
  )
})

// ─── Section 1 — Quadrant Matrix ──────────────────────────────────────────────

const ZONES_INFO = [
  { id: "future_proof", label: "Future-Proof", icon: "🛡", pos: { x: 0.05, y: 0.03 } },
  { id: "leverage",     label: "Leverage",     icon: "📈", pos: { x: 0.55, y: 0.03 } },
  { id: "automated",   label: "Automated",    icon: "⊖", pos: { x: 0.05, y: 0.53 } },
  { id: "fading",      label: "Fading",       icon: "⚠", pos: { x: 0.55, y: 0.53 } },
]

function QuadrantMatrix({ skills, activeZone, searchQuery, filterMode, onSkillClick, selectedSkill }: {
  skills: SkillForecast[]; activeZone: string | null; searchQuery: string
  filterMode: "all" | "my_skills" | "gaps"
  onSkillClick: (s: SkillForecast) => void; selectedSkill: SkillForecast | null
}) {
  const W = 640, H = 500, PAD = 40

  function pos(s: SkillForecast) {
    return {
      x: PAD + (s.ai_risk_score / 100) * (W - PAD * 2),
      y: PAD + ((100 - s.irreplaceability_score) / 100) * (H - PAD * 2),
    }
  }

  function isDimmed(s: SkillForecast) {
    if (activeZone && s.quadrant !== activeZone && !(activeZone === "fading" && s.quadrant === "endangered") && !(activeZone === "automated" && s.quadrant === "commoditized")) return true
    if (searchQuery && !s.canonical_name.toLowerCase().includes(searchQuery.toLowerCase())) return true
    if (filterMode === "my_skills" && !s.user_has_skill) return true
    if (filterMode === "gaps" && s.user_has_skill) return true
    return false
  }

  return (
    <svg width="100%" height={H} viewBox={`0 0 ${W} ${H}`} style={{ overflow: "visible" }}>
      {/* Zone backgrounds */}
      <rect x={0} y={0} width={W/2} height={H/2} fill={ZONE_BG.future_proof} />
      <rect x={W/2} y={0} width={W/2} height={H/2} fill={ZONE_BG.leverage} />
      <rect x={0} y={H/2} width={W/2} height={H/2} fill={ZONE_BG.automated} />
      <rect x={W/2} y={H/2} width={W/2} height={H/2} fill={ZONE_BG.fading} />

      {/* Grid */}
      {[25, 50, 75].map(v => (
        <g key={v}>
          <line x1={PAD+(v/100)*(W-PAD*2)} y1={0} x2={PAD+(v/100)*(W-PAD*2)} y2={H} stroke="#1e1e2e" strokeWidth={0.8} opacity={0.5} />
          <line x1={0} y1={PAD+((100-v)/100)*(H-PAD*2)} x2={W} y2={PAD+((100-v)/100)*(H-PAD*2)} stroke="#1e1e2e" strokeWidth={0.8} opacity={0.5} />
        </g>
      ))}

      {/* Dividers */}
      <line x1={W/2} y1={0} x2={W/2} y2={H} stroke="#2a2a3e" strokeWidth={1} strokeDasharray="6 4" />
      <line x1={0} y1={H/2} x2={W} y2={H/2} stroke="#2a2a3e" strokeWidth={1} strokeDasharray="6 4" />

      {/* Zone labels */}
      {ZONES_INFO.map(z => (
        <text key={z.id} x={W * z.pos.x + 6} y={H * z.pos.y + 14}
          fill={ZONE_COLOR[z.id]} fontSize={10} fontWeight={700} letterSpacing="0.08em">
          {z.icon} {z.label.toUpperCase()}
        </text>
      ))}

      {/* Axis labels */}
      <text x={W/2} y={H-4} textAnchor="middle" fill="#4b5563" fontSize={11}>
        AI Risk Score → (higher = more replaceable by AI)
      </text>
      <text x={10} y={H/2} textAnchor="middle" fill="#4b5563" fontSize={11} transform={`rotate(-90 10 ${H/2})`}>
        Irreplaceability ↑
      </text>

      {/* Bubbles */}
      {skills.map((s, i) => {
        const { x, y } = pos(s)
        return (
          <SkillBubble key={s.canonical_name} skill={s} x={x} y={y}
            isSelected={selectedSkill?.canonical_name === s.canonical_name}
            dimmed={isDimmed(s)} onClick={() => onSkillClick(s)} animate={i < 60} />
        )
      })}
    </svg>
  )
}

// ─── Section 2 — Timeline River ───────────────────────────────────────────────

function TimelineRiver({ skills }: { skills: SkillForecast[] }) {
  const [filterMode, setFilterMode] = useState<"top8" | "fading" | "all">("top8")
  const [highlighted, setHighlighted] = useState<string | null>(null)

  const visible = skills.filter(s =>
    filterMode === "top8" ? skills.indexOf(s) < 8 :
    filterMode === "fading" ? (s.quadrant === "fading" || s.quadrant === "endangered" || s.quadrant === "automated" || s.quadrant === "commoditized") : true
  )

  const chartData = ["6mo ago", "3mo ago", "Today", "+3mo", "+6mo (proj)"].map((label, i) => {
    const row: Record<string, unknown> = { label }
    visible.forEach(s => {
      const delta = s.ai_risk_trajectory === "accelerating" ? 7
        : s.ai_risk_trajectory === "declining" ? -4
        : s.ai_risk_trajectory === "plateauing" ? 1 : 0
      row[s.canonical_name] = Math.max(0, Math.min(100, s.ai_risk_score + (i - 2) * delta * 0.6))
    })
    return row
  })

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 16 }}>
        {([["top8", "Top 8"], ["fading", "At-Risk Only"], ["all", "All"]] as const).map(([m, lbl]) => (
          <button key={m} onClick={() => setFilterMode(m)}
            className={`seg-btn ${filterMode === m ? "active" : ""}`}
            style={{ background: filterMode === m ? "var(--divider)" : "transparent", border: "1px solid var(--border)", borderRadius: 6 }}>
            {lbl}
          </button>
        ))}
        <span style={{ fontSize: 12, color: "var(--ink-3)" }}>{visible.length} skills</span>
      </div>

      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={chartData} margin={{ top: 8, right: 80, bottom: 8, left: 0 }}>
          <XAxis dataKey="label" tick={{ fill: "#4b5563", fontSize: 11 }} axisLine={false} tickLine={false} />
          <YAxis domain={[0, 100]} tick={{ fill: "#4b5563", fontSize: 10 }} axisLine={false} tickLine={false} />
          <Tooltip contentStyle={{ background: "#12121a", border: "1px solid #1e1e2e", borderRadius: 8 }}
            labelStyle={{ color: "#fff" }} itemStyle={{ color: "#9ca3af" }} />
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

      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 12 }}>
        {visible.map((s, i) => (
          <button key={s.canonical_name}
            onClick={() => setHighlighted(p => p === s.canonical_name ? null : s.canonical_name)}
            style={{
              display: "flex", alignItems: "center", gap: 6, padding: "4px 8px",
              borderRadius: 6, background: highlighted === s.canonical_name ? "#1e1e2e" : "transparent",
              border: "none", cursor: "pointer", opacity: highlighted && highlighted !== s.canonical_name ? 0.4 : 1,
            }}>
            <span style={{ width: 12, height: 2, borderRadius: 1, background: LINE_PALETTE[i % LINE_PALETTE.length], display: "inline-block" }} />
            <span style={{ fontSize: 11, color: "#9ca3af" }}>{s.canonical_name}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

// ─── Section 3 — Radial Skill Constellation ────────────────────────────────────

function RadialConstellation({ skills, onSkillClick, selectedSkill }: {
  skills: SkillForecast[]
  onSkillClick: (s: SkillForecast) => void
  selectedSkill: SkillForecast | null
}) {
  const svgRef = useRef<SVGSVGElement>(null)
  const W = 820, H = 480, CX = W / 2, CY = H / 2

  useEffect(() => {
    if (!svgRef.current || skills.length === 0) return
    const svg = d3.select(svgRef.current)
    svg.selectAll("*").remove()

    const g = svg.append("g")

    // Zoom
    svg.call(
      d3.zoom<SVGSVGElement, unknown>()
        .scaleExtent([0.5, 3])
        .on("zoom", e => g.attr("transform", e.transform.toString()))
    )

    // Sort: user skills in inner ring, gaps in outer
    const userSkills = skills.filter(s => s.user_has_skill)
    const gapSkills  = skills.filter(s => !s.user_has_skill)

    function placeRing(items: SkillForecast[], ring: number) {
      const baseR = 80 + ring * 90
      items.forEach((s, i) => {
        const angle = (2 * Math.PI * i / items.length) - Math.PI / 2
        const jitter = (Math.random() - 0.5) * 20
        const r = baseR + jitter
        ;(s as any)._rx = CX + r * Math.cos(angle)
        ;(s as any)._ry = CY + r * Math.sin(angle)
        ;(s as any)._r = 8 + (s.frequency_pct / 100) * 16
      })
    }

    placeRing(userSkills, 0)
    placeRing(gapSkills, 1)

    const allPlaced = [...userSkills, ...gapSkills]

    // Connection arcs between co-occurring pairs
    const drawn = new Set<string>()
    allPlaced.forEach(s => {
      s.co_occurrences.slice(0, 3).forEach(co => {
        const target = allPlaced.find(t => t.canonical_name === co.skill)
        if (!target) return
        const key = [s.canonical_name, co.skill].sort().join("|")
        if (drawn.has(key)) return
        drawn.add(key)
        g.append("path")
          .attr("d", `M${(s as any)._rx},${(s as any)._ry} Q${CX},${CY} ${(target as any)._rx},${(target as any)._ry}`)
          .attr("fill", "none")
          .attr("stroke", "#2a2a3e")
          .attr("stroke-width", 1)
          .attr("opacity", 0.5)
          .attr("class", `arc-${s.canonical_name.replace(/\s/g, "_")}`)
      })
    })

    // Nodes
    const nodeG = g.selectAll<SVGGElement, SkillForecast>("g.node")
      .data(allPlaced).join("g").attr("class", "node")
      .attr("transform", (d: any) => `translate(${d._rx},${d._ry})`)
      .style("cursor", "pointer")
      .on("click", (_, d) => onSkillClick(d))

    nodeG.append("circle")
      .attr("r", (d: any) => d._r)
      .attr("fill", d => d.user_has_skill ? zoneColor(d.quadrant) : "transparent")
      .attr("stroke", d => zoneColor(d.quadrant))
      .attr("stroke-width", 2)
      .attr("stroke-dasharray", d => d.user_has_skill ? null : "4 2")
      .attr("opacity", 0.85)

    nodeG.filter((d: any) => d._r >= 14)
      .append("text")
      .attr("text-anchor", "middle").attr("dy", "0.3em")
      .attr("font-size", 8).attr("fill", "white").attr("pointer-events", "none")
      .text(d => d.canonical_name.slice(0, 9))

    // Labels below for larger nodes
    nodeG.filter((d: any) => d._r >= 14)
      .append("text")
      .attr("text-anchor", "middle").attr("dy", (d: any) => d._r + 14)
      .attr("font-size", 9).attr("fill", "#9ca3af").attr("pointer-events", "none")
      .text(d => d.canonical_name.slice(0, 11))

    // Hover effects
    nodeG.on("mouseover", function(_, d) {
      d3.select(this).select("circle").attr("opacity", 1)
    }).on("mouseout", function() {
      d3.select(this).select("circle").attr("opacity", 0.85)
    })

    // Center dot
    g.append("circle").attr("cx", CX).attr("cy", CY).attr("r", 6).attr("fill", "#fff")
    g.append("circle").attr("cx", CX).attr("cy", CY).attr("r", 3).attr("fill", "#0a0a0f")

  }, [skills, onSkillClick])

  return (
    <div style={{ position: "relative" }}>
      <svg ref={svgRef} width="100%" height={H} viewBox={`0 0 ${W} ${H}`} />
      <div style={{ position: "absolute", top: 8, right: 8, fontSize: 10, color: "var(--ink-3)" }}>
        Scroll to zoom · Drag to pan
      </div>
    </div>
  )
}

// ─── Section 4 — Burning Fuse ─────────────────────────────────────────────────

function FuseRow({ cluster }: { cluster: ClusterFuse }) {
  const [showTip, setShowTip] = useState(false)
  const urgency = cluster.urgency_now
  const zc = "#f59e0b" // fuse clusters are generally orange/red zone
  const flickerDur = urgency >= 9 ? "0.1s" : urgency >= 7 ? "0.2s" : urgency >= 4 ? "0.35s" : "0.6s"
  const pct = Math.min(95, (urgency / 10) * 75) // position on time axis

  const detonatorIcon = urgency <= 3 ? "✓" : urgency <= 6 ? "◉" : urgency <= 8 ? "!" : "⚠"
  const detonatorColor = urgency <= 3 ? "#22c55e" : urgency <= 6 ? "#f59e0b" : urgency <= 8 ? "#f97316" : "#ef4444"

  return (
    <div
      style={{ display: "flex", alignItems: "center", gap: 12, padding: "10px 0", position: "relative" }}
      onMouseEnter={() => setShowTip(true)}
      onMouseLeave={() => setShowTip(false)}
    >
      {/* Label */}
      <div style={{ width: 130, flexShrink: 0 }}>
        <div style={{ fontSize: 13, color: "#fff", fontWeight: 500, textTransform: "capitalize" }}>{cluster.cluster_name}</div>
        <div style={{ fontSize: 11, color: "var(--ink-3)", marginTop: 2 }}>
          {urgency.toFixed(1)} urgency
        </div>
      </div>

      {/* Fuse track */}
      <div style={{ flex: 1, position: "relative", height: 24, display: "flex", alignItems: "center" }}>
        {/* Rope */}
        <div style={{ width: "100%", height: 6, borderRadius: 3, background: "#2a2a3e" }} />
        {/* Burnt portion */}
        <div style={{
          position: "absolute", left: 0, height: 6, borderRadius: 3,
          width: `${pct}%`,
          background: `linear-gradient(to right, ${detonatorColor}66, ${detonatorColor})`,
        }} />
        {/* Flame */}
        <div style={{ position: "absolute", left: `${pct}%`, transform: "translate(-50%, -50%)", top: "50%" }}>
          <svg width={16} height={24} viewBox="0 0 16 24" style={{ animation: `flicker2 ${flickerDur} ease-in-out infinite` }}>
            {/* Outer glow */}
            <ellipse cx={8} cy={18} rx={7} ry={6} fill={detonatorColor} opacity={0.2} />
            {/* Body */}
            <ellipse cx={8} cy={15} rx={5} ry={9} fill="#f97316" />
            {/* Core */}
            <ellipse cx={8} cy={16} rx={3} ry={6} fill="#fbbf24" />
            {/* Tip */}
            <ellipse cx={8} cy={13} rx={1.5} ry={3} fill="#fef9c3" />
          </svg>
        </div>

        {/* Time labels */}
        {[{ label: "Now", x: 0 }, { label: "6mo", x: 25 }, { label: "12mo", x: 50 }, { label: "24mo", x: 75 }].map(t => (
          <div key={t.label} style={{
            position: "absolute", left: `${t.x}%`,
            top: -18, fontSize: 9, color: "var(--ink-3)", transform: "translateX(-50%)",
          }}>{t.label}</div>
        ))}
      </div>

      {/* Detonator */}
      <div style={{
        width: 28, height: 28, borderRadius: "50%", flexShrink: 0,
        border: `2px solid ${detonatorColor}`, display: "flex", alignItems: "center", justifyContent: "center",
        fontSize: 13, color: detonatorColor, fontWeight: 700,
        animation: urgency >= 9 ? `detonator-pulse 0.7s ease infinite` : undefined,
      }}>
        {detonatorIcon}
      </div>

      {/* Tooltip */}
      {showTip && (
        <div style={{
          position: "absolute", bottom: "calc(100% + 8px)", left: "50%", transform: "translateX(-50%)",
          background: "#12121a", border: "1px solid #2a2a3e", borderRadius: 8, padding: "10px 14px",
          fontSize: 12, color: "#fff", whiteSpace: "nowrap", zIndex: 50,
          boxShadow: "0 8px 24px rgba(0,0,0,0.7)",
        }}>
          <div style={{ fontWeight: 600, marginBottom: 6 }}>{cluster.cluster_name}</div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr 1fr", gap: "4px 16px", color: "#9ca3af" }}>
            <div>Now<br /><span style={{ color: "#fff" }}>{cluster.urgency_now.toFixed(1)}</span></div>
            <div>6mo<br /><span style={{ color: "#fff" }}>{cluster.urgency_6m.toFixed(1)}</span></div>
            <div>12mo<br /><span style={{ color: "#fff" }}>{cluster.urgency_12m.toFixed(1)}</span></div>
            <div>24mo<br /><span style={{ color: "#fff" }}>{cluster.urgency_24m.toFixed(1)}</span></div>
          </div>
          <div style={{ marginTop: 6, color: "#4b5563" }}>{cluster.skills.slice(0, 4).join(", ")}</div>
        </div>
      )}
    </div>
  )
}

function BurningFuse({ clusters }: { clusters: ClusterFuse[] }) {
  const sorted = [...clusters].sort((a, b) => a.urgency_now - b.urgency_now)
  return (
    <div>
      {/* Time horizon header */}
      <div style={{ display: "flex", paddingLeft: 142, marginBottom: 20 }}>
        {["Now", "6 mo", "12 mo", "24 mo", "Critical →"].map(l => (
          <div key={l} style={{ flex: 1, fontSize: 9, color: "var(--ink-4)", textTransform: "uppercase", letterSpacing: "0.08em" }}>{l}</div>
        ))}
      </div>

      <div style={{ borderTop: "1px solid var(--border)" }}>
        {sorted.map(c => (
          <div key={c.cluster_id} style={{ borderBottom: "1px solid var(--border)" }}>
            <FuseRow cluster={c} />
          </div>
        ))}
      </div>

      {/* Legend */}
      <div style={{ display: "flex", gap: 20, marginTop: 16, fontSize: 11, color: "var(--ink-3)" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <div style={{ width: 20, height: 4, borderRadius: 2, background: "#2a2a3e" }} />
          Time remaining
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <div style={{ width: 20, height: 4, borderRadius: 2, background: "linear-gradient(to right, #f59e0b66, #f59e0b)" }} />
          Time consumed
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <span>🔥</span> Current urgency point
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <span style={{ color: "#ef4444" }}>⚠</span> Critical threshold
        </div>
      </div>
    </div>
  )
}

// ─── Section 5 — Personal Displacement Timeline ────────────────────────────────

function DisplacementTimeline({ events, scanCount }: { events: TimelineEvent[]; scanCount: number }) {
  const [filter, setFilter] = useState<"all" | "projected" | "today">("all")

  if (scanCount < 2) return (
    <div style={{ textAlign: "center", padding: "48px 24px" }}>
      <div style={{ fontSize: 40, marginBottom: 12 }}>🔮</div>
      <div style={{ fontSize: 16, color: "#fff", fontWeight: 600, marginBottom: 8 }}>Run more scans to unlock projections</div>
      <div style={{ fontSize: 13, color: "var(--ink-3)", maxWidth: 420, margin: "0 auto 20px" }}>
        You need at least 2 completed scans to see how your displacement profile shifts. Projections appear after your second scan.
      </div>
      <a href="/scan" className="btn-primary" style={{ textDecoration: "none" }}>Start New Scan</a>
    </div>
  )

  const filtered = events.filter(e =>
    filter === "all" ? true : filter === "projected" ? e.is_projected : !e.is_projected
  )

  const sorted = [...filtered].reverse()

  return (
    <div>
      <div style={{ display: "flex", gap: 8, marginBottom: 16 }}>
        {([
          ["all", "All", events.length],
          ["today", "Today", events.filter(e => !e.is_projected).length],
          ["projected", "Projected", events.filter(e => e.is_projected).length],
        ] as const).map(([k, lbl, cnt]) => (
          <button key={k} onClick={() => setFilter(k)}
            className={`seg-btn ${filter === k ? "active" : ""}`}
            style={{ border: "1px solid var(--border)", borderRadius: 6, display: "flex", alignItems: "center", gap: 6 }}>
            {lbl}
            <span style={{ background: "#2a2a3e", borderRadius: 10, padding: "1px 6px", fontSize: 10 }}>{cnt}</span>
          </button>
        ))}
      </div>

      <div style={{ position: "relative", maxHeight: 380, overflowY: "auto", paddingLeft: 28 }}>
        <div style={{ position: "absolute", left: 7, top: 0, bottom: 0, width: 2, background: "var(--border)" }} />
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {sorted.map((ev, i) => {
            const zc = ev.zone ? zoneColor(ev.zone) : "#6b7280"
            return (
              <motion.div key={i} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.02 }}>
                <div style={{ position: "absolute", left: 2, marginTop: 16 }}>
                  <div style={{
                    width: 10, height: 10, borderRadius: "50%",
                    background: ev.is_projected ? "transparent" : zc,
                    border: `2px solid ${zc}`,
                  }} />
                </div>
                <div style={{
                  borderRadius: 8, padding: "12px 14px",
                  background: ev.is_projected ? "#0a0a0f" : "var(--card)",
                  borderLeft: `3px ${ev.is_projected ? "dashed" : "solid"} ${zc}`,
                  border: `1px solid var(--border)`,
                }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      {ev.is_projected
                        ? <span style={{ fontSize: 9, fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.1em", color: "var(--ink-3)", border: "1px solid var(--border)", padding: "2px 6px", borderRadius: 4 }}>PROJECTED</span>
                        : <span style={{ fontSize: 9, fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.1em", color: "#fff", background: "#3b82f6", padding: "2px 6px", borderRadius: 4 }}>TODAY</span>
                      }
                      {ev.skill_name && <span style={{ fontSize: 11, color: "var(--ink-3)" }}>{ev.skill_name}</span>}
                    </div>
                    <span style={{ fontSize: 11, padding: "2px 8px", borderRadius: 10, background: zc + "20", color: zc }}>
                      U{ev.urgency.toFixed(0)}
                    </span>
                  </div>
                  <p style={{ fontSize: 13, color: ev.is_projected ? "#d1d5db" : "#fff", lineHeight: 1.5 }}>{ev.description}</p>
                </div>
              </motion.div>
            )
          })}
        </div>
      </div>
    </div>
  )
}

// ─── Section card wrapper ─────────────────────────────────────────────────────

function SectionCard({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  return (
    <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 24 }}>
      <div style={{ marginBottom: 20 }}>
        <h2 style={{ fontSize: 17, fontWeight: 600, color: "#fff" }}>{title}</h2>
        <p style={{ fontSize: 12, color: "var(--ink-3)", marginTop: 3 }}>{subtitle}</p>
      </div>
      {children}
    </div>
  )
}

function Skel({ h }: { h: number }) {
  return <div className="shimmer" style={{ height: h, borderRadius: 12 }} />
}

// ─── Main page ────────────────────────────────────────────────────────────────

export default function SkillForecast() {
  const [searchParams] = useSearchParams()
  const [data, setData] = useState<PageData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedSkill, setSelectedSkill] = useState<SkillForecast | null>(null)
  const [activeZone, setActiveZone] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState("")
  const [filterMode, setFilterMode] = useState<"all" | "my_skills" | "gaps">("all")

  useEffect(() => {
    const pid = searchParams.get("scan")
    const load = async () => {
      setLoading(true)
      try {
        let scanId: number
        if (pid) {
          scanId = parseInt(pid)
        } else {
          const r = await axios.get("/api/history/scans?limit=5")
          const done = (r.data as any[]).find(s => s.status === "completed")
          if (!done) { setError("No completed scans found. Run a scan first."); setLoading(false); return }
          scanId = done.id
        }
        const r = await axios.get(`/api/results/${scanId}/displacement`)
        setData(r.data)
      } catch (e: any) {
        setError(e.response?.data?.detail || "Failed to load data")
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [searchParams])

  const handleSkillClick = useCallback((s: SkillForecast) => {
    setSelectedSkill(prev => prev?.canonical_name === s.canonical_name ? null : s)
  }, [])

  const qCounts = data ? {
    future_proof: data.skills.filter(s => s.quadrant === "future_proof").length,
    leverage:     data.skills.filter(s => s.quadrant === "leverage").length,
    fading:       data.skills.filter(s => s.quadrant === "fading" || s.quadrant === "endangered").length,
    automated:    data.skills.filter(s => s.quadrant === "automated" || s.quadrant === "commoditized").length,
  } : null

  if (loading) return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      <Skel h={56} /><Skel h={580} /><Skel h={400} /><Skel h={500} />
    </div>
  )

  if (error || !data) return (
    <div style={{ textAlign: "center", padding: "80px 24px", color: "#ef4444" }}>
      <div style={{ fontSize: 48, marginBottom: 12 }}>⚠</div>
      <div style={{ fontSize: 16 }}>{error || "No data"}</div>
    </div>
  )

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>

      {/* Page header */}
      <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 16, flexWrap: "wrap" }}>
        <div>
          <h1 style={{ fontSize: 24, fontWeight: 700, color: "#fff", marginBottom: 4 }}>Skill Forecast</h1>
          <p style={{ fontSize: 13, color: "var(--ink-3)" }}>How long will your skills stay relevant in an AI-driven market</p>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          {/* Zone filter pills */}
          {qCounts && Object.entries(qCounts).map(([zone, count]) => (
            <button key={zone} onClick={() => setActiveZone(p => p === zone ? null : zone)}
              style={{
                display: "flex", alignItems: "center", gap: 6, padding: "5px 12px",
                borderRadius: 20, cursor: "pointer", fontSize: 12, fontWeight: 500,
                background: activeZone === zone ? ZONE_COLOR[zone] + "20" : "transparent",
                border: `1px solid ${activeZone === zone ? ZONE_COLOR[zone] : "var(--border)"}`,
                color: activeZone === zone ? ZONE_COLOR[zone] : "var(--ink-3)",
                transition: "all 0.12s",
              }}>
              <span style={{ width: 7, height: 7, borderRadius: "50%", background: ZONE_COLOR[zone], display: "inline-block" }} />
              {ZONE_LABEL[zone]} {count}
            </button>
          ))}

          {/* Search */}
          <input type="text" placeholder="Search skill…" value={searchQuery}
            onChange={e => setSearchQuery(e.target.value)}
            className="inp" style={{ width: 130, padding: "6px 12px" }} />

          {/* Filter toggle */}
          <div className="seg-control">
            {(["all", "my_skills", "gaps"] as const).map(m => (
              <button key={m} className={`seg-btn ${filterMode === m ? "active" : ""}`}
                onClick={() => setFilterMode(m)}>
                {m === "all" ? "All" : m === "my_skills" ? "My Skills" : "Gaps"}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* One-move banner */}
      {data.one_move_recommendation && (
        <div style={{
          background: "linear-gradient(135deg, rgba(59,130,246,0.1), rgba(129,140,248,0.08))",
          border: "1px solid rgba(59,130,246,0.3)", borderRadius: 12, padding: "14px 20px",
          display: "flex", alignItems: "flex-start", gap: 12,
        }}>
          <span style={{ fontSize: 20, flexShrink: 0 }}>🎯</span>
          <div>
            <div style={{ fontSize: 10, color: "#3b82f6", textTransform: "uppercase", letterSpacing: "0.1em", fontWeight: 600, marginBottom: 4 }}>Your Highest-Impact Next Move</div>
            <p style={{ fontSize: 13, color: "#fff", lineHeight: 1.6 }}>{data.one_move_recommendation}</p>
          </div>
        </div>
      )}

      {/* Section 1 — Quadrant Matrix */}
      <SectionCard title="Living Quadrant Matrix"
        subtitle="Bubble size = market demand. Solid fill = in your resume. Dashed = skills you lack.">
        <div style={{ display: "flex", gap: 20, alignItems: "flex-start" }}>
          <div style={{ flex: 1, minWidth: 0 }}>
            <QuadrantMatrix skills={data.skills} activeZone={activeZone} searchQuery={searchQuery}
              filterMode={filterMode} onSkillClick={handleSkillClick} selectedSkill={selectedSkill} />
          </div>
          <SidePanel skill={selectedSkill} onClose={() => setSelectedSkill(null)} />
        </div>
      </SectionCard>

      {/* Section 2 — Timeline River */}
      <SectionCard title="Skill Risk Timeline"
        subtitle="AI risk trajectory over time. Lines crossing amber = danger zone.">
        <TimelineRiver skills={data.skills} />
      </SectionCard>

      {/* Section 3 — Radial Constellation */}
      <SectionCard title="Radial Skill Constellation"
        subtitle="Your resume skills anchor the center. Market-demanded skills orbit outward by co-occurrence strength.">
        <RadialConstellation skills={data.skills} onSkillClick={handleSkillClick} selectedSkill={selectedSkill} />
      </SectionCard>

      {/* Section 4 — Burning Fuse */}
      <SectionCard title="Urgency Fuse — Skill Cluster Time Horizon"
        subtitle="Each fuse burns toward detonation. Flame position = current urgency. Flickering speed = risk acceleration rate.">
        {data.clusters.length > 0
          ? <BurningFuse clusters={data.clusters} />
          : <p style={{ color: "var(--ink-3)", fontSize: 13 }}>No cluster data for this scan.</p>}
      </SectionCard>

      {/* Section 5 — Personal Timeline */}
      <SectionCard title="Personal Displacement Timeline"
        subtitle="Your profile story — past analysis, today's scan, and projected future based on trajectory.">
        <DisplacementTimeline events={data.timeline_events} scanCount={data.scan_count} />
      </SectionCard>

    </div>
  )
}
