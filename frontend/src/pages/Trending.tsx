import { useEffect, useRef, useState } from "react"
import { motion } from "framer-motion"
import { LineChart, Line, XAxis, YAxis, Tooltip, ReferenceLine, ResponsiveContainer } from "recharts"
import * as d3 from "d3"
import client from "../api/client"
import { ZONE_COLOR, ZONE_BG, ZONE_LABEL, ZoneBadge, zoneColor } from "../components/zones"

// ─── Types ────────────────────────────────────────────────────────────────────

interface VelocitySignal {
  canonical_name: string
  current_pct: number
  prior_pct: number
  delta: number
  trend: string
  quadrant?: string
}

interface VelocityAlert {
  canonical_name: string
  trend: string
  current_pct: number
  prior_pct: number
  delta: number
  alert_level: string
  message: string
  apply_window: boolean
  quadrant?: string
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

const LINE_PALETTE = [
  "#3b82f6","#22c55e","#f59e0b","#ef4444","#818cf8",
  "#06b6d4","#f97316","#ec4899","#84cc16","#14b8a6",
]

// ─── Alert strip ──────────────────────────────────────────────────────────────

function AlertStrip({ alerts }: { alerts: VelocityAlert[] }) {
  const featured = [
    alerts.find(a => a.trend === "rising" || a.apply_window),
    alerts.find(a => a.alert_level === "critical" || a.trend === "spike"),
    alerts.find(a => a.delta < -3),
    alerts.find(a => a.alert_level === "warning"),
  ].filter(Boolean) as VelocityAlert[]

  if (featured.length === 0) return null

  const ALERT_CFG: Record<string, { color: string; icon: string; label: string }> = {
    rising:  { color: "#22c55e", icon: "↑", label: "Rising Fast" },
    spike:   { color: "#ef4444", icon: "⚡", label: "Spike" },
    fading:  { color: "#ef4444", icon: "↓", label: "Fading Fast" },
    falling: { color: "#ef4444", icon: "↓", label: "Falling" },
    stable:  { color: "#818cf8", icon: "→", label: "Emerging" },
  }

  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 12, marginBottom: 24 }}>
      {featured.slice(0, 4).map((a, i) => {
        const cfg = ALERT_CFG[a.trend] || ALERT_CFG.stable
        return (
          <motion.div key={a.canonical_name + i}
            initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.06 }}
            style={{
              background: "var(--card)", borderRadius: 8, padding: "12px 14px",
              borderLeft: `3px solid ${cfg.color}`,
              border: `1px solid var(--border)`, borderLeftWidth: 3, borderLeftStyle: "solid", borderLeftColor: cfg.color,
            }}>
            <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 4 }}>
              <span style={{ fontSize: 14, color: cfg.color }}>{cfg.icon}</span>
              <span style={{ fontSize: 13, fontWeight: 600, color: cfg.color }}>{a.canonical_name}</span>
            </div>
            <p style={{ fontSize: 12, color: "var(--ink-3)", lineHeight: 1.5 }}>{a.message?.slice(0, 80) || `${a.delta > 0 ? "+" : ""}${a.delta.toFixed(1)}pp this period`}</p>
          </motion.div>
        )
      })}
    </div>
  )
}

// ─── Skill ticker ─────────────────────────────────────────────────────────────

function SkillTicker({ signals }: { signals: VelocitySignal[] }) {
  const top = [...signals].sort((a, b) => b.current_pct - a.current_pct).slice(0, 7)

  return (
    <div>
      <div style={{ fontSize: 11, color: "var(--ink-3)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 10 }}>
        Top skills by market frequency
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(7, 1fr)", gap: 10 }}>
        {top.map((s, i) => {
          const zc = zoneColor(s.quadrant || "leverage")
          const color = s.delta > 2 ? "#22c55e" : s.delta < -2 ? "#ef4444" : s.delta > 0 ? "#3b82f6" : "#6b7280"
          return (
            <motion.div key={s.canonical_name}
              initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05 }}
              style={{
                background: "var(--card)", border: "1px solid var(--border)", borderRadius: 10,
                padding: "12px 14px", cursor: "pointer",
              }}
              whileHover={{ borderColor: "var(--divider)" }}
            >
              <div style={{ fontSize: 11, color: "var(--ink-3)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", marginBottom: 6 }}>
                {s.canonical_name}
              </div>
              <div style={{ fontSize: 20, fontWeight: 600, color, marginBottom: 4 }}>
                {s.current_pct.toFixed(1)}%
              </div>
              <div style={{ fontSize: 11, color: s.delta > 0 ? "#22c55e" : s.delta < 0 ? "#ef4444" : "#6b7280", marginBottom: 8 }}>
                {s.delta > 0 ? "▲" : s.delta < 0 ? "▼" : "→"} {s.delta > 0 ? "+" : ""}{s.delta.toFixed(1)}pp
              </div>
              <div style={{ height: 3, background: "var(--border)", borderRadius: 99, overflow: "hidden" }}>
                <div style={{ height: "100%", width: `${s.current_pct}%`, background: color, borderRadius: 99 }} />
              </div>
            </motion.div>
          )
        })}
      </div>
    </div>
  )
}

// ─── Sankey flow panel ────────────────────────────────────────────────────────

const DOMAINS = [
  { name: "AppSec",       zone: "leverage", weight: 28 },
  { name: "Cloud Infra",  zone: "fading",   weight: 22 },
  { name: "Network Sec",  zone: "automated",weight: 18 },
  { name: "Compliance",   zone: "leverage", weight: 15 },
  { name: "Manual Ops",   zone: "automated",weight: 12 },
]

const DEST_ZONES = ["future_proof", "leverage", "fading", "automated"]

function SankeyPanel() {
  const svgRef = useRef<SVGSVGElement>(null)

  useEffect(() => {
    if (!svgRef.current) return
    const svg = d3.select(svgRef.current)
    svg.selectAll("*").remove()

    const W = 380, H = 280, LPAD = 80, RPAD = 80, GAP = 8
    const totalW = DOMAINS.reduce((s, d) => s + d.weight, 0)
    const nodeH = (d: { weight: number }) => (d.weight / totalW) * (H - GAP * (DOMAINS.length - 1))

    let ly = 0
    const leftNodes = DOMAINS.map(d => {
      const h = nodeH(d)
      const node = { ...d, x: 0, y: ly, h }
      ly += h + GAP
      return node
    })

    const destWeights: Record<string, number> = {}
    leftNodes.forEach(n => {
      const zc = ZONE_COLOR[n.zone]
      const dest = n.zone === "leverage" ? "future_proof" : n.zone === "fading" ? "fading" : "automated"
      destWeights[dest] = (destWeights[dest] || 0) + n.weight
    })

    let ry = 0
    const rightNodes = DEST_ZONES.map(z => {
      const w = destWeights[z] || 0
      const h = (w / totalW) * (H - GAP * (DEST_ZONES.length - 1))
      const node = { zone: z, w, x: W - RPAD, y: ry, h }
      ry += (h || 20) + GAP
      return node
    })

    const g = svg.append("g")

    // Left nodes
    leftNodes.forEach(n => {
      const color = ZONE_COLOR[n.zone]
      g.append("rect").attr("x", 0).attr("y", n.y).attr("width", LPAD - 4).attr("height", n.h)
        .attr("fill", color).attr("opacity", 0.7).attr("rx", 3)
      g.append("text").attr("x", -4).attr("y", n.y + n.h / 2).attr("text-anchor", "end")
        .attr("dominant-baseline", "middle").attr("fill", "#9ca3af").attr("font-size", 10)
        .text(n.name)
    })

    // Flow bands (simplified)
    leftNodes.forEach(n => {
      const dest = n.zone === "leverage" ? "future_proof" : n.zone === "fading" ? "fading" : "automated"
      const rn = rightNodes.find(r => r.zone === dest)
      if (!rn) return
      const x1 = LPAD - 4, y1 = n.y + n.h / 2
      const x2 = W - RPAD, y2 = rn.y + rn.h / 2
      const mx = (x1 + x2) / 2
      g.append("path")
        .attr("d", `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`)
        .attr("fill", "none").attr("stroke", ZONE_COLOR[n.zone])
        .attr("stroke-width", Math.max(1, n.h * 0.5)).attr("opacity", 0.25)
    })

    // Right nodes
    rightNodes.forEach(n => {
      if (!n.h || n.h < 1) return
      const color = ZONE_COLOR[n.zone]
      g.append("rect").attr("x", W - RPAD).attr("y", n.y).attr("width", RPAD - 4).attr("height", Math.max(1, n.h))
        .attr("fill", color).attr("opacity", 0.7).attr("rx", 3)
      g.append("text").attr("x", W - RPAD + (RPAD - 4) / 2).attr("y", n.y + Math.max(1, n.h) / 2)
        .attr("text-anchor", "middle").attr("dominant-baseline", "middle")
        .attr("fill", "#fff").attr("font-size", 9).attr("font-weight", 600)
        .text(ZONE_LABEL[n.zone])
      if (n.w > 0) {
        g.append("text").attr("x", W + 4).attr("y", n.y + Math.max(1, n.h) / 2)
          .attr("dominant-baseline", "middle").attr("fill", "#6b7280").attr("font-size", 9)
          .text(`${n.w}%`)
      }
    })

  }, [])

  return (
    <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 20 }}>
      <div style={{ fontSize: 13, fontWeight: 600, color: "#fff", marginBottom: 4 }}>Skill Domain Flow</div>
      <div style={{ fontSize: 11, color: "var(--ink-3)", marginBottom: 14 }}>How skill domains map to market zones</div>
      <svg ref={svgRef} width="100%" height={280} viewBox="0 0 440 280" style={{ overflow: "visible" }} />
    </div>
  )
}

// ─── Sonar view ───────────────────────────────────────────────────────────────

function SonarView({ signals }: { signals: VelocitySignal[] }) {
  const top = [...signals].sort((a, b) => b.current_pct - a.current_pct).slice(0, 6)
  const W = 380, CX = W / 2, CY = 200
  const minR = 40, maxR = 160

  return (
    <svg width="100%" height={260} viewBox={`0 0 ${W} 260`}>
      {/* Rings per domain */}
      {top.map((s, i) => {
        const r = minR + (i / (top.length - 1)) * (maxR - minR)
        const color = zoneColor(s.quadrant || "leverage")
        const pulseDur = s.delta > 3 ? "1.2s" : s.delta > 0 ? "2s" : "3.5s"
        return (
          <g key={s.canonical_name}>
            <circle cx={CX} cy={CY} r={r} fill="none" stroke={color} strokeWidth={2} opacity={0.4} />
            {/* Pulse */}
            <circle cx={CX} cy={CY} r={r} fill="none" stroke={color} strokeWidth={1} opacity={0}>
              <animate attributeName="r" values={`${r};${r + 30};${r}`} dur={pulseDur} repeatCount="indefinite" />
              <animate attributeName="opacity" values="0.5;0;0.5" dur={pulseDur} repeatCount="indefinite" />
            </circle>
            {/* Label at 3 o'clock */}
            <text x={CX + r + 6} y={CY + 4} fill={color} fontSize={9} fontWeight={600}>
              {s.canonical_name.slice(0, 10)} · {s.current_pct.toFixed(1)}%
              {s.delta > 0 ? " ↑" : s.delta < 0 ? " ↓" : ""}
            </text>
          </g>
        )
      })}

      {/* Rotating sweep */}
      <g style={{ transformOrigin: `${CX}px ${CY}px`, animation: "sonar-sweep 4s linear infinite" }}>
        <line x1={CX} y1={CY} x2={CX + maxR + 20} y2={CY} stroke="#22c55e" strokeWidth={1.5} opacity={0.8} />
        <path d={`M${CX},${CY} L${CX + maxR + 20},${CY} A${maxR + 20},${maxR + 20} 0 0,0 ${CX + (maxR+20) * Math.cos(0.3)},${CY - (maxR+20) * Math.sin(0.3)} Z`}
          fill="#22c55e" opacity={0.04} />
      </g>

      {/* Center */}
      <circle cx={CX} cy={CY} r={5} fill="#fff" />
      <circle cx={CX} cy={CY} r={2} fill="#0a0a0f" />
    </svg>
  )
}

// ─── Domain Treemap ───────────────────────────────────────────────────────────

function TreemapPanel({ signals }: { signals: VelocitySignal[] }) {
  const [view, setView] = useState<"treemap" | "sonar">("treemap")
  const svgRef = useRef<SVGSVGElement>(null)
  const W = 380, H = 240

  useEffect(() => {
    if (view !== "treemap" || !svgRef.current || signals.length === 0) return
    const svg = d3.select(svgRef.current)
    svg.selectAll("*").remove()

    const root = d3.hierarchy({ name: "market", children: signals.map(s => ({ name: s.canonical_name, value: s.current_pct, quadrant: s.quadrant })) })
      .sum((d: any) => d.value || 0)
      .sort((a, b) => (b.value || 0) - (a.value || 0))

    d3.treemap<any>().size([W, H]).padding(2)(root)

    const g = svg.append("g")

    const leaves = g.selectAll("g").data(root.leaves()).join("g")
      .attr("transform", (d: any) => `translate(${d.x0},${d.y0})`)

    leaves.append("rect")
      .attr("width", (d: any) => Math.max(0, d.x1 - d.x0))
      .attr("height", (d: any) => Math.max(0, d.y1 - d.y0))
      .attr("fill", (d: any) => zoneColor(d.data.quadrant || "automated"))
      .attr("opacity", 0.5)
      .attr("rx", 2)

    leaves.filter((d: any) => (d.x1 - d.x0) > 40 && (d.y1 - d.y0) > 20)
      .append("text")
      .attr("x", 4).attr("y", 12)
      .attr("fill", "#fff").attr("font-size", 9)
      .text((d: any) => d.data.name.slice(0, 12))

    leaves.filter((d: any) => (d.x1 - d.x0) > 40 && (d.y1 - d.y0) > 32)
      .append("text")
      .attr("x", 4).attr("y", 24)
      .attr("fill", "rgba(255,255,255,0.6)").attr("font-size", 8)
      .text((d: any) => `${d.data.value?.toFixed(1)}%`)

  }, [view, signals])

  return (
    <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 20 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
        <div>
          <div style={{ fontSize: 13, fontWeight: 600, color: "#fff" }}>Market Map</div>
          <div style={{ fontSize: 11, color: "var(--ink-3)" }}>Skill demand visualization</div>
        </div>
        <div className="seg-control" style={{ transform: "scale(0.9)", transformOrigin: "right" }}>
          <button className={`seg-btn ${view === "treemap" ? "active" : ""}`} onClick={() => setView("treemap")}>Treemap</button>
          <button className={`seg-btn ${view === "sonar" ? "active" : ""}`} onClick={() => setView("sonar")}>Sonar</button>
        </div>
      </div>
      {view === "treemap"
        ? <svg ref={svgRef} width="100%" height={H} viewBox={`0 0 ${W} ${H}`} />
        : <SonarView signals={signals} />}
    </div>
  )
}

// ─── Velocity chart ───────────────────────────────────────────────────────────

function VelocityChart({ signals }: { signals: VelocitySignal[] }) {
  const [highlighted, setHighlighted] = useState<string | null>(null)
  const visible = signals.slice(0, 10)

  const chartData = ["8w ago", "6w ago", "4w ago", "2w ago", "Today"].map((label, i) => {
    const row: Record<string, unknown> = { label }
    visible.forEach(s => {
      const slope = s.delta / 4
      row[s.canonical_name] = Math.max(0, Math.min(100, s.prior_pct + slope * i))
    })
    return row
  })

  return (
    <div>
      <ResponsiveContainer width="100%" height={180}>
        <LineChart data={chartData} margin={{ top: 8, right: 60, bottom: 0, left: 0 }}>
          <XAxis dataKey="label" tick={{ fill: "#4b5563", fontSize: 10 }} axisLine={false} tickLine={false} />
          <YAxis domain={[0, 100]} tick={{ fill: "#4b5563", fontSize: 9 }} axisLine={false} tickLine={false} />
          <Tooltip contentStyle={{ background: "#12121a", border: "1px solid #1e1e2e", borderRadius: 8 }}
            labelStyle={{ color: "#fff" }} itemStyle={{ color: "#9ca3af" }} />
          <ReferenceLine y={65} stroke="#f59e0b" strokeDasharray="3 2" strokeWidth={1} />
          {visible.map((s, i) => (
            <Line key={s.canonical_name} type="monotone" dataKey={s.canonical_name}
              stroke={LINE_PALETTE[i % LINE_PALETTE.length]}
              strokeWidth={highlighted === s.canonical_name ? 2.5 : highlighted ? 0.8 : 1.5}
              opacity={highlighted && highlighted !== s.canonical_name ? 0.2 : 1}
              dot={false}
              onClick={() => setHighlighted(p => p === s.canonical_name ? null : s.canonical_name)} />
          ))}
        </LineChart>
      </ResponsiveContainer>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
        {visible.map((s, i) => (
          <button key={s.canonical_name}
            onClick={() => setHighlighted(p => p === s.canonical_name ? null : s.canonical_name)}
            style={{
              display: "flex", alignItems: "center", gap: 5, padding: "3px 7px",
              borderRadius: 4, background: highlighted === s.canonical_name ? "#1e1e2e" : "transparent",
              border: "none", cursor: "pointer", opacity: highlighted && highlighted !== s.canonical_name ? 0.4 : 1,
            }}>
            <span style={{ width: 10, height: 2, background: LINE_PALETTE[i % LINE_PALETTE.length], borderRadius: 1, display: "inline-block" }} />
            <span style={{ fontSize: 10, color: "#9ca3af" }}>{s.canonical_name}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

// ─── Market Burning Fuse ──────────────────────────────────────────────────────

function MarketFuse({ clusters }: { clusters: ClusterFuse[] }) {
  const [showTip, setShowTip] = useState<string | null>(null)
  const sorted = [...clusters].sort((a, b) => a.urgency_now - b.urgency_now)

  return (
    <div>
      <div style={{ borderTop: "1px solid var(--border)" }}>
        {sorted.map(c => {
          const pct = Math.min(90, (c.urgency_now / 10) * 75)
          const color = c.urgency_now <= 4 ? "#22c55e" : c.urgency_now <= 7 ? "#f59e0b" : "#ef4444"
          const flickerDur = c.urgency_now >= 9 ? "0.1s" : c.urgency_now >= 7 ? "0.2s" : c.urgency_now >= 4 ? "0.35s" : "0.6s"
          return (
            <div key={c.cluster_id}
              style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 0", borderBottom: "1px solid var(--border)", position: "relative" }}
              onMouseEnter={() => setShowTip(c.cluster_id)}
              onMouseLeave={() => setShowTip(null)}>
              <div style={{ width: 100, flexShrink: 0, fontSize: 12, color: "#fff", fontWeight: 500, textTransform: "capitalize" }}>
                {c.cluster_name}
              </div>
              <div style={{ flex: 1, position: "relative", height: 18, display: "flex", alignItems: "center" }}>
                <div style={{ width: "100%", height: 5, borderRadius: 3, background: "#2a2a3e" }} />
                <div style={{ position: "absolute", left: 0, height: 5, width: `${pct}%`, borderRadius: 3, background: `linear-gradient(to right, ${color}55, ${color})` }} />
                <div style={{ position: "absolute", left: `${pct}%`, transform: "translate(-50%, -50%)", top: "50%" }}>
                  <svg width={12} height={18} viewBox="0 0 12 18" style={{ animation: `flicker2 ${flickerDur} ease-in-out infinite` }}>
                    <ellipse cx={6} cy={14} rx={5} ry={4} fill={color} opacity={0.2} />
                    <ellipse cx={6} cy={11} rx={3.5} ry={7} fill="#f97316" />
                    <ellipse cx={6} cy={12} rx={2} ry={4} fill="#fbbf24" />
                    <ellipse cx={6} cy={10} rx={1} ry={2} fill="#fef9c3" />
                  </svg>
                </div>
              </div>
              <div style={{
                width: 24, height: 24, borderRadius: "50%", flexShrink: 0,
                border: `2px solid ${color}`, display: "flex", alignItems: "center",
                justifyContent: "center", fontSize: 11, color, fontWeight: 700,
              }}>
                {c.urgency_now <= 3 ? "✓" : c.urgency_now <= 6 ? "◉" : c.urgency_now <= 8 ? "!" : "⚠"}
              </div>

              {showTip === c.cluster_id && (
                <div style={{
                  position: "absolute", bottom: "calc(100% + 6px)", left: "30%",
                  background: "#12121a", border: "1px solid #2a2a3e", borderRadius: 8,
                  padding: "8px 12px", fontSize: 11, color: "#fff", zIndex: 50,
                  boxShadow: "0 8px 24px rgba(0,0,0,0.7)", whiteSpace: "nowrap",
                }}>
                  <div style={{ fontWeight: 600, marginBottom: 4 }}>{c.cluster_name}</div>
                  <div style={{ display: "flex", gap: 12, color: "#9ca3af" }}>
                    <span>Now <strong style={{ color: "#fff" }}>{c.urgency_now.toFixed(1)}</strong></span>
                    <span>6mo <strong style={{ color: "#fff" }}>{c.urgency_6m.toFixed(1)}</strong></span>
                    <span>12mo <strong style={{ color: "#fff" }}>{c.urgency_12m.toFixed(1)}</strong></span>
                    <span>24mo <strong style={{ color: "#fff" }}>{c.urgency_24m.toFixed(1)}</strong></span>
                  </div>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}

// ─── Trending word cloud ──────────────────────────────────────────────────────

function WordCloud({ signals }: { signals: VelocitySignal[] }) {
  if (signals.length === 0) return null
  const maxDelta = Math.max(...signals.map(s => Math.abs(s.delta)))

  return (
    <div style={{
      background: "var(--card)", border: "1px solid var(--border)", borderRadius: 10,
      padding: "14px 20px", display: "flex", alignItems: "center", flexWrap: "wrap", gap: 12,
      marginTop: 24,
    }}>
      <div style={{ fontSize: 11, color: "var(--ink-3)", textTransform: "uppercase", letterSpacing: "0.08em", flexShrink: 0 }}>
        Trending now
      </div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, flex: 1 }}>
        {signals.slice(0, 18).map(s => {
          const isFading = s.delta < -2
          const size = 11 + (Math.abs(s.delta) / maxDelta) * 4
          const color = zoneColor(s.quadrant || "leverage")
          return (
            <span key={s.canonical_name} style={{
              fontSize: size, fontWeight: 500,
              padding: "3px 10px", borderRadius: 20,
              background: isFading ? "rgba(107,114,128,0.1)" : color + "14",
              color: isFading ? "#6b7280" : color,
              textDecoration: isFading ? "line-through" : "none",
              border: `1px solid ${isFading ? "#2a2a3e" : color + "30"}`,
            }}>
              {s.canonical_name}
            </span>
          )
        })}
      </div>
      <div style={{ fontSize: 11, color: "#22c55e", flexShrink: 0 }}>
        ● Live market data
      </div>
    </div>
  )
}

// ─── Main page ────────────────────────────────────────────────────────────────

export default function Trending() {
  const [velocity, setVelocity] = useState<VelocitySignal[]>([])
  const [alerts, setAlerts] = useState<VelocityAlert[]>([])
  const [clusters, setClusters] = useState<ClusterFuse[]>([])
  const [loading, setLoading] = useState(true)
  const [lastRefresh, setLastRefresh] = useState<Date>(new Date())

  const load = () => {
    setLoading(true)
    Promise.all([
      client.get("/history/velocity?limit=30"),
      client.get("/history/alerts"),
    ]).then(([v, a]) => {
      setVelocity(v.data)
      setAlerts(a.data)
      setLastRefresh(new Date())
    }).catch(() => {}).finally(() => setLoading(false))
  }

  useEffect(() => { load() }, [])

  const minsAgo = Math.floor((Date.now() - lastRefresh.getTime()) / 60000)

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>

      {/* Header */}
      <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between" }}>
        <div>
          <h1 style={{ fontSize: 24, fontWeight: 700, color: "#fff", marginBottom: 4 }}>
            Market{" "}
            <span style={{ color: "var(--zone-future)" }}>Pulse &</span>{" "}
            <span style={{ color: "var(--zone-emerging)" }}>Trending</span>
          </h1>
          <p style={{ fontSize: 13, color: "var(--ink-3)" }}>Live skill demand signals, velocity tracking and market alerts</p>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <div style={{ padding: "5px 12px", borderRadius: 20, background: "rgba(34,197,94,0.1)", border: "1px solid rgba(34,197,94,0.25)", fontSize: 12, color: "#22c55e" }}>
            ● Live market
          </div>
          <button onClick={load} className="btn-secondary" style={{ padding: "6px 14px", fontSize: 12 }}>
            {loading ? "Refreshing…" : "↻ Refresh"}
          </button>
        </div>
      </div>

      {/* Empty state */}
      {!loading && velocity.length === 0 && alerts.length === 0 && (
        <div style={{
          background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12,
          padding: "48px 24px", textAlign: "center",
        }}>
          <div style={{ fontSize: 40, marginBottom: 12 }}>📡</div>
          <div style={{ fontSize: 16, fontWeight: 600, color: "#fff", marginBottom: 8 }}>No market data yet</div>
          <div style={{ fontSize: 13, color: "var(--ink-3)", marginBottom: 20 }}>
            Run at least 2 scans to generate velocity signals and market alerts.
          </div>
          <a href="/scan" className="btn-primary" style={{ textDecoration: "none" }}>Start a Scan</a>
        </div>
      )}

      {/* Alert strip */}
      {alerts.length > 0 && <AlertStrip alerts={alerts} />}

      {/* Skill ticker */}
      {velocity.length > 0 && <SkillTicker signals={velocity} />}

      {/* Three visualization panels */}
      {velocity.length > 0 && (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 16 }}>
          {/* Panel 1 — mini constellation placeholder */}
          <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 20 }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: "#fff", marginBottom: 4 }}>Skill Constellation</div>
            <div style={{ fontSize: 11, color: "var(--ink-3)", marginBottom: 12 }}>Market-wide co-occurrence map</div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {velocity.slice(0, 12).map(s => {
                const zc = zoneColor(s.quadrant || "leverage")
                const r = 8 + (s.current_pct / 100) * 14
                return (
                  <div key={s.canonical_name} title={s.canonical_name}
                    style={{
                      width: r * 2, height: r * 2, borderRadius: "50%",
                      background: zc + "cc", border: `2px solid ${zc}`,
                      display: "flex", alignItems: "center", justifyContent: "center",
                      fontSize: 8, color: "#fff", flexShrink: 0,
                    }}>
                    {s.canonical_name.slice(0, 2)}
                  </div>
                )
              })}
            </div>
          </div>

          {/* Panel 2 — Sankey */}
          <SankeyPanel />

          {/* Panel 3 — Treemap / Sonar */}
          <TreemapPanel signals={velocity} />
        </div>
      )}

      {/* Bottom row: velocity + market fuse */}
      {velocity.length > 0 && (
        <div style={{ display: "grid", gridTemplateColumns: "3fr 2fr", gap: 16 }}>
          <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 20 }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: "#fff", marginBottom: 4 }}>Velocity Trends</div>
            <div style={{ fontSize: 11, color: "var(--ink-3)", marginBottom: 14 }}>90-day demand frequency · hover to highlight</div>
            <VelocityChart signals={velocity} />
          </div>

          <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 20 }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: "#fff", marginBottom: 4 }}>Market Urgency Fuse</div>
            <div style={{ fontSize: 11, color: "var(--ink-3)", marginBottom: 14 }}>Cluster-level risk horizon</div>
            {clusters.length > 0 ? (
              <MarketFuse clusters={clusters} />
            ) : (
              <div style={{ fontSize: 12, color: "var(--ink-3)", textAlign: "center", padding: "24px 0" }}>
                Cluster data available after first completed scan
              </div>
            )}
          </div>
        </div>
      )}

      {/* Word cloud */}
      {velocity.length > 0 && <WordCloud signals={velocity} />}

    </div>
  )
}
