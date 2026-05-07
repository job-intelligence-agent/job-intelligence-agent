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
  // Future-horizon projections are null until enough historical scans
  // accumulate (≥3) to fit a real trend. The previous behaviour multiplied
  // urgency_now by hardcoded growth factors — that wasn't a forecast, it
  // was invented data. Frontend renders these as "—" when null.
  urgency_6m: number | null
  urgency_12m: number | null
  urgency_24m: number | null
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

// ─── Skill Constellation ──────────────────────────────────────────────────────

/**
 * Wrap a label into up to `maxLines` lines, each ≤ `maxChars` chars.
 * Splits on whitespace; falls back to character truncation only on the
 * final line when a single word exceeds the line width. Used to render
 * full skill names beneath constellation bubbles without mid-word chops
 * like the previous "reve engi" / "mach lear" implementation.
 */
function wrapLabel(text: string, maxChars: number, maxLines: number): string[] {
  if (text.length <= maxChars) return [text]
  const words = text.split(/\s+/)
  const lines: string[] = []
  let current = ""
  for (const w of words) {
    if (lines.length >= maxLines) break
    const candidate = current ? `${current} ${w}` : w
    if (candidate.length <= maxChars) {
      current = candidate
    } else {
      if (current) lines.push(current)
      current = w
    }
  }
  if (current && lines.length < maxLines) lines.push(current)
  // If the last line is still too long (single long word), ellipsify it.
  if (lines.length > 0) {
    const last = lines[lines.length - 1]
    if (last.length > maxChars) {
      lines[lines.length - 1] = last.slice(0, maxChars - 1) + "…"
    }
  }
  // If we couldn't fit everything, mark truncation on the final line.
  const usedWords = lines.join(" ").split(/\s+/).length
  if (usedWords < words.length && lines.length > 0) {
    const last = lines[lines.length - 1]
    if (!last.endsWith("…") && last.length + 1 <= maxChars) {
      lines[lines.length - 1] = last + "…"
    }
  }
  return lines
}

function ConstellationPanel({ signals }: { signals: VelocitySignal[] }) {
  const top = [...signals].sort((a, b) => b.current_pct - a.current_pct).slice(0, 10)
  // Single-ring layout: the largest skill anchors the center, every other
  // skill goes on ONE outer ring evenly spaced 360°/(N-1) apart. This gives
  // much more angular separation than the previous two-ring spiral, so
  // bubbles can be bigger AND have visible breathing room. Panel grows
  // ~10px taller than Market Map (H=300 vs ~260) — a small price for the
  // visual breathing the user asked for.
  const W = 400, H = 320
  const CX = 200, CY = 160
  const RING_DIST = 112

  const outerCount = Math.max(1, top.length - 1)
  const placed = top.map((s, i) => {
    if (i === 0) return { s, x: CX, y: CY }
    const angle = ((i - 1) / outerCount) * Math.PI * 2 - Math.PI / 2
    return {
      s,
      x: CX + RING_DIST * Math.cos(angle),
      y: CY + RING_DIST * Math.sin(angle),
    }
  })

  const maxPct = Math.max(...top.map(s => s.current_pct), 1)

  return (
    <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 20 }}>
      <div style={{ fontSize: 13, fontWeight: 600, color: "#fff", marginBottom: 4 }}>Skill Constellation</div>
      <div style={{ fontSize: 11, color: "var(--ink-3)", marginBottom: 12 }}>Market-wide demand map</div>
      {top.length === 0 ? (
        <div style={{ height: H, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--ink-4)", fontSize: 13 }}>No data</div>
      ) : (
        // Fixed-aspect viewBox; SVG renders at its natural size, panel is
        // sized to its content (no grid stretching).
        <svg width="100%" height={H} viewBox={`0 0 ${W} ${H}`} style={{ overflow: "hidden" }}>
          {/* Connection lines between rising skills */}
          {placed.filter(p => p.s.delta > 0).map((p, i) =>
            placed.filter(q => q.s.delta > 0 && q !== p).slice(0, 2).map((q, j) => (
              <line key={`${i}-${j}`} x1={p.x} y1={p.y} x2={q.x} y2={q.y}
                stroke="#22c55e" strokeWidth={0.5} opacity={0.12} />
            ))
          )}
          {/* Skill bubbles */}
          {placed.map(({ s, x, y }) => {
            // Bubble radius 18–32. Single-ring layout (RING_DIST=112, 9
            // positions = 40° each) gives adjacent center distance ~76px,
            // so gap between two max-radius adjacent bubbles is still ~12px.
            // Center-to-ring clearance: 112 - 32 - 30 = 50 — still breathing.
            const r = 18 + (s.current_pct / maxPct) * 14
            const color = zoneColor(s.quadrant || (s.delta > 2 ? "future_proof" : s.delta < -2 ? "endangered" : "leverage"))
            const fullName = s.canonical_name
            // Wrap to 2 lines, ~12 chars per line — full names like
            // "machine learning" / "reverse engineering" still fit.
            const lines = wrapLabel(fullName, 12, 2)
            return (
              <g key={s.canonical_name}>
                <title>{`${fullName} — ${s.current_pct.toFixed(1)}%`}</title>
                <circle cx={x} cy={y} r={r} fill={color} opacity={0.18} />
                <circle cx={x} cy={y} r={r} fill="none" stroke={color} strokeWidth={1.5} opacity={0.7} />
                {/* Percentage INSIDE the bubble. Bubbles min r=16 so always shows. */}
                <text x={x} y={y} textAnchor="middle" dominantBaseline="middle"
                  fill="#fff" fontSize={r >= 22 ? 11 : 9.5} fontWeight={700}>
                  {s.current_pct.toFixed(0)}%
                </text>
                {/* Full skill name BELOW the bubble, wrapped to 2 lines */}
                {lines.map((line, idx) => (
                  <text key={idx}
                    x={x} y={y + r + 9 + idx * 8}
                    textAnchor="middle" dominantBaseline="middle"
                    fill="rgba(255,255,255,0.85)" fontSize={7.5} fontWeight={500}>
                    {line}
                  </text>
                ))}
              </g>
            )
          })}
        </svg>
      )}
    </div>
  )
}

// ─── Sankey flow panel ────────────────────────────────────────────────────────

function SankeyPanel({ signals }: { signals: VelocitySignal[] }) {
  const svgRef = useRef<SVGSVGElement>(null)

  useEffect(() => {
    if (!svgRef.current || signals.length === 0) return
    const svg = d3.select(svgRef.current)
    svg.selectAll("*").remove()

    const W = 380, H = 280, LPAD = 110, RPAD = 100, GAP = 3
    const innerW = W - LPAD - RPAD

    // Each SKILL is its own left node (previously they were collapsed into
    // one "representative" skill per zone, which made the diagram a single
    // rectangle when all skills landed in one quadrant). Show every skill
    // ranked by its market frequency so the flow has real fan-out.
    const skillNodes = [...signals]
      .filter(s => s.current_pct > 0)
      .sort((a, b) => b.current_pct - a.current_pct)
      .slice(0, 12)
      .map(s => ({
        name: s.canonical_name,
        zone: s.quadrant || "leverage",
        weight: s.current_pct,
      }))

    if (skillNodes.length === 0) return
    const totalW = skillNodes.reduce((sum, d) => sum + d.weight, 0)

    let ly = 0
    const leftPlaced = skillNodes.map(d => {
      const h = Math.max(10, (d.weight / totalW) * (H - GAP * skillNodes.length))
      const node = { ...d, y: ly, h }
      ly += h + GAP
      return node
    })

    // Right side: one node per active zone, sized by total skill weight
    const destWeights: Record<string, number> = {}
    leftPlaced.forEach(n => { destWeights[n.zone] = (destWeights[n.zone] || 0) + n.weight })
    const ZONE_ORDER = ["future_proof", "leverage", "endangered", "fading", "commoditized", "automated"]
    const activeZones = ZONE_ORDER.filter(z => (destWeights[z] || 0) > 0)

    let ry = 0
    const rightNodes = activeZones.map(z => {
      const w = destWeights[z] || 0
      const h = Math.max(20, (w / totalW) * (H - GAP * activeZones.length))
      const node = { zone: z, w, y: ry, h }
      ry += h + GAP
      return node
    })

    const g = svg.append("g").attr("transform", `translate(${LPAD},0)`)

    // Left nodes — one per skill, full skill name (no mid-word chopping)
    leftPlaced.forEach(n => {
      const color = ZONE_COLOR[n.zone] || "#6b7280"
      const labelMax = 14
      const displayName = n.name.length > labelMax ? n.name.slice(0, labelMax - 1) + "…" : n.name
      g.append("rect").attr("x", 0).attr("y", n.y).attr("width", 6).attr("height", n.h)
        .attr("fill", color).attr("opacity", 0.85).attr("rx", 2)
      const txt = g.append("text").attr("x", -6).attr("y", n.y + n.h / 2)
        .attr("text-anchor", "end").attr("dominant-baseline", "middle")
        .attr("fill", "#9ca3af").attr("font-size", 9)
        .text(displayName)
      // Full name on hover
      txt.append("title").text(`${n.name} — ${n.weight.toFixed(1)}%`)
    })

    // Flow bands — one curve per skill → its destination quadrant
    leftPlaced.forEach(n => {
      const rn = rightNodes.find(r => r.zone === n.zone)
      if (!rn) return
      const color = ZONE_COLOR[n.zone] || "#6b7280"
      const x1 = 6, y1 = n.y + n.h / 2
      const x2 = innerW, y2 = rn.y + rn.h / 2
      const mx = (x1 + x2) / 2
      const bw = Math.max(1.5, (n.weight / totalW) * 80)
      g.append("path")
        .attr("d", `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`)
        .attr("fill", "none").attr("stroke", color)
        .attr("stroke-width", bw).attr("opacity", 0.25)
    })

    // Right nodes — quadrant labels with skill counts
    rightNodes.forEach(n => {
      const color = ZONE_COLOR[n.zone] || "#6b7280"
      const skillCount = leftPlaced.filter(s => s.zone === n.zone).length
      g.append("rect").attr("x", innerW).attr("y", n.y).attr("width", 8).attr("height", n.h)
        .attr("fill", color).attr("opacity", 0.85).attr("rx", 2)
      g.append("text").attr("x", innerW + 14).attr("y", n.y + n.h / 2 - 5)
        .attr("dominant-baseline", "middle").attr("fill", "#fff")
        .attr("font-size", 9).attr("font-weight", 600)
        .text(ZONE_LABEL[n.zone] || n.zone)
      g.append("text").attr("x", innerW + 14).attr("y", n.y + n.h / 2 + 7)
        .attr("dominant-baseline", "middle").attr("fill", "#6b7280").attr("font-size", 9)
        .text(`${skillCount} skill${skillCount === 1 ? "" : "s"}`)
    })

  }, [signals])

  if (signals.length === 0) return (
    <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 20 }}>
      <div style={{ fontSize: 13, fontWeight: 600, color: "#fff", marginBottom: 4 }}>Skill Domain Flow</div>
      <div style={{ fontSize: 11, color: "var(--ink-3)", marginBottom: 14 }}>How skill domains map to market zones</div>
      <div style={{ height: 280, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--ink-4)", fontSize: 13 }}>No data</div>
    </div>
  )

  return (
    <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 20 }}>
      <div style={{ fontSize: 13, fontWeight: 600, color: "#fff", marginBottom: 4 }}>Skill Domain Flow</div>
      <div style={{ fontSize: 11, color: "var(--ink-3)", marginBottom: 14 }}>How skill domains map to market zones</div>
      {(() => {
        const zones = new Set(signals.map(s => s.quadrant || "leverage"))
        if (zones.size <= 1 && signals.length > 0) {
          return (
            <div style={{ fontSize: 11, color: "var(--zone-emerging)", background: "rgba(99,102,241,0.06)", border: "1px dashed rgba(99,102,241,0.3)", borderRadius: 6, padding: "6px 10px", marginBottom: 8 }}>
              All scanned skills currently land in one quadrant. Run a broader scan or add more sources to see real fan-out.
            </div>
          )
        }
        return null
      })()}
      <svg ref={svgRef} width="100%" height={280} viewBox="0 0 380 280" style={{ overflow: "visible" }} />
    </div>
  )
}

// ─── Sonar view ───────────────────────────────────────────────────────────────

function SonarView({ signals }: { signals: VelocitySignal[] }) {
  const top = [...signals].sort((a, b) => b.current_pct - a.current_pct).slice(0, 5)
  const W = 400, H = 300
  const CX = W / 2, CY = H / 2
  const step = top.length > 1 ? (CY - 30) / top.length : CY - 30

  if (top.length === 0) return (
    <div style={{ height: H, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--ink-4)", fontSize: 13 }}>
      No signal data
    </div>
  )

  return (
    <svg width="100%" height={H} viewBox={`0 0 ${W} ${H}`} style={{ overflow: "hidden" }}>
      {/* Background grid rings */}
      {[1, 2, 3, 4].map(n => (
        <circle key={n} cx={CX} cy={CY} r={n * step * 0.9} fill="none"
          stroke="rgba(255,255,255,0.05)" strokeWidth={1} />
      ))}

      {/* Signal rings */}
      {top.map((s, i) => {
        const r = (i + 1) * step * 0.85
        const color = zoneColor(s.quadrant || "leverage")
        const pulseDur = s.delta > 3 ? "1.4s" : s.delta > 0 ? "2.2s" : "3.5s"
        // Label angle: spread around the top half
        const angle = -90 + (i * 50) - ((top.length - 1) * 25)
        const rad = (angle * Math.PI) / 180
        const lx = CX + (r + 12) * Math.cos(rad)
        const ly = CY + (r + 12) * Math.sin(rad)
        return (
          <g key={s.canonical_name}>
            <circle cx={CX} cy={CY} r={r} fill="none" stroke={color} strokeWidth={1.5} opacity={0.35} />
            <circle cx={CX} cy={CY} r={r} fill="none" stroke={color} strokeWidth={1} opacity={0}>
              <animate attributeName="r" values={`${r};${r + 18};${r}`} dur={pulseDur} repeatCount="indefinite" />
              <animate attributeName="opacity" values="0.6;0;0.6" dur={pulseDur} repeatCount="indefinite" />
            </circle>
            {/* Dot on ring at label angle */}
            <circle cx={CX + r * Math.cos(rad)} cy={CY + r * Math.sin(rad)} r={3} fill={color} />
            {/* Label */}
            <text x={lx} y={ly - 6} fill={color} fontSize={9.5} fontWeight={600} textAnchor="middle">
              {s.canonical_name.slice(0, 14)}
            </text>
            <text x={lx} y={ly + 6} fill={color} fontSize={8.5} textAnchor="middle" opacity={0.7}>
              {s.current_pct.toFixed(1)}%{s.delta > 0 ? " ↑" : s.delta < 0 ? " ↓" : ""}
            </text>
          </g>
        )
      })}

      {/* Rotating sweep */}
      <g style={{ transformOrigin: `${CX}px ${CY}px`, animation: "sonar-sweep 5s linear infinite" }}>
        <line x1={CX} y1={CY} x2={CX} y2={CY - top.length * step * 0.9} stroke="#22c55e" strokeWidth={1.5} opacity={0.7} />
        <path d={`M${CX},${CY} L${CX},${CY - top.length * step * 0.9} A${top.length * step * 0.9},${top.length * step * 0.9} 0 0,1 ${CX + (top.length * step * 0.9) * Math.sin(0.4)},${CY - (top.length * step * 0.9) * Math.cos(0.4)} Z`}
          fill="#22c55e" opacity={0.06} />
      </g>

      {/* Center dot */}
      <circle cx={CX} cy={CY} r={6} fill="#111827" stroke="#22c55e" strokeWidth={1.5} />
      <circle cx={CX} cy={CY} r={2.5} fill="#22c55e" />
    </svg>
  )
}

// ─── Domain Treemap ───────────────────────────────────────────────────────────

function TreemapPanel({ signals }: { signals: VelocitySignal[] }) {
  const [view, setView] = useState<"treemap" | "sonar">("treemap")
  const containerRef = useRef<HTMLDivElement>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const H = 260

  useEffect(() => {
    if (view !== "treemap" || !svgRef.current || !containerRef.current || signals.length === 0) return
    const W = containerRef.current.clientWidth || 380
    const svg = d3.select(svgRef.current)
    svg.selectAll("*").remove()
    svg.attr("viewBox", `0 0 ${W} ${H}`)

    const root = d3.hierarchy({
      name: "market",
      children: signals.map(s => ({ name: s.canonical_name, value: Math.max(s.current_pct, 1), quadrant: s.quadrant, pct: s.current_pct }))
    })
      .sum((d: any) => d.value || 0)
      .sort((a, b) => (b.value || 0) - (a.value || 0))

    d3.treemap<any>().size([W, H]).padding(3).round(true)(root)

    const leaves = svg.selectAll("g").data(root.leaves()).join("g")
      .attr("transform", (d: any) => `translate(${d.x0},${d.y0})`)

    leaves.append("rect")
      .attr("width", (d: any) => Math.max(0, d.x1 - d.x0))
      .attr("height", (d: any) => Math.max(0, d.y1 - d.y0))
      .attr("fill", (d: any) => zoneColor(d.data.quadrant || "automated"))
      .attr("opacity", 0.75)
      .attr("rx", 4)

    // Stroke border
    leaves.append("rect")
      .attr("width", (d: any) => Math.max(0, d.x1 - d.x0))
      .attr("height", (d: any) => Math.max(0, d.y1 - d.y0))
      .attr("fill", "none")
      .attr("stroke", (d: any) => zoneColor(d.data.quadrant || "automated"))
      .attr("stroke-width", 1)
      .attr("opacity", 0.4)
      .attr("rx", 4)

    leaves.filter((d: any) => (d.x1 - d.x0) > 36 && (d.y1 - d.y0) > 18)
      .append("text")
      .attr("x", 6).attr("y", 15)
      .attr("fill", "#fff").attr("font-size", 10).attr("font-weight", 600)
      .text((d: any) => {
        const w = d.x1 - d.x0
        const maxChars = Math.floor(w / 6.5)
        return d.data.name.slice(0, Math.max(4, maxChars))
      })

    leaves.filter((d: any) => (d.x1 - d.x0) > 36 && (d.y1 - d.y0) > 34)
      .append("text")
      .attr("x", 6).attr("y", 28)
      .attr("fill", "rgba(255,255,255,0.75)").attr("font-size", 9)
      .text((d: any) => `${d.data.pct?.toFixed(1)}%`)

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
      <div ref={containerRef} style={{ width: "100%" }}>
        {view === "treemap"
          ? <svg ref={svgRef} width="100%" height={H} />
          : <SonarView signals={signals} />}
      </div>
    </div>
  )
}

// ─── Velocity chart ───────────────────────────────────────────────────────────

interface HiringTimelinePoint {
  week: string
  canonical_name: string
  job_count: number
  frequency_pct: number
}

interface HiringTimeline {
  weeks: string[]
  skills: string[]
  points: HiringTimelinePoint[]
  total_observations: number
  note: string | null
}

interface InterestSignal {
  skill: string
  source: string
  weeks: string[]
  counts: number[]
  total: number
  extras?: Record<string, unknown> | null
}

interface InterestVsHiring {
  skills: string[]
  hiring_timeline: { skill: string; week: string; job_count: number }[]
  interest_signals: InterestSignal[]
  sources_enabled: string[]
  note: string | null
}

const SOURCE_LABEL: Record<string, string> = {
  hackernews: "Hacker News",
  github: "GitHub",
  stackoverflow: "Stack Overflow",
  arxiv: "arXiv",
  reddit: "Reddit",
  packages: "Pkg Registries",
  google_trends: "Google Trends",
  medium: "Medium",
  hacker9: "Hacker9",
}

const SOURCE_ICON: Record<string, string> = {
  hackernews: "🔶", github: "⬣", stackoverflow: "⬢",
  arxiv: "📄", reddit: "↑", packages: "📦", google_trends: "📈",
  medium: "✎", hacker9: "🛡",
}

/**
 * Per-skill divergence story.
 * Compares percentile-rank of interest sources against percentile-rank of
 * hiring observations to determine where attention leads/lags the market.
 */
type DivergenceCategory =
  | "rising_before_market"   // interest high, hiring low → buy the dip
  | "aligned"                // both signals strong → mainstream
  | "cooling"                // hiring high, interest fading
  | "developer_fascination"  // interest only, no hiring yet
  | "market_only"            // hiring only, no buzz
  | "thin"                   // not enough data

interface DivergenceStory {
  skill: string
  category: DivergenceCategory
  interestPct: number          // 0-100, averaged percentile across enabled sources
  hiringCount: number          // raw count from observations (or 0)
  topSources: { source: string; count: number }[]  // strongest interest sources
}

function _percentileRank(value: number, values: number[]): number {
  // 0-100 percentile of `value` within `values`. Returns 0 when set is empty
  // or `value` is the lone zero.
  if (values.length === 0 || value <= 0) return 0
  const sorted = [...values].sort((a, b) => a - b)
  let below = 0
  for (const v of sorted) {
    if (v < value) below++
    else break
  }
  return Math.round((below / Math.max(1, sorted.length - 1)) * 100)
}

function buildDivergenceStories(data: InterestVsHiring): DivergenceStory[] {
  // Per-source totals across all skills (for percentile ranking)
  const sourceTotalsBySkill: Record<string, Record<string, number>> = {}
  for (const sig of data.interest_signals) {
    const m = (sourceTotalsBySkill[sig.source] ||= {})
    m[sig.skill] = (m[sig.skill] || 0) + sig.total
  }

  const hiringBySkill: Record<string, number> = {}
  for (const h of data.hiring_timeline) {
    hiringBySkill[h.skill] = (hiringBySkill[h.skill] || 0) + h.job_count
  }
  const allHiring = data.skills.map(s => hiringBySkill[s] ?? 0)

  return data.skills.map(skill => {
    // Average percentile across non-empty interest sources
    const sourcePercentiles: { source: string; pct: number; count: number }[] = []
    for (const source of data.sources_enabled) {
      const totals = sourceTotalsBySkill[source] || {}
      const value = totals[skill] || 0
      const allValues = data.skills.map(s => totals[s] || 0)
      const pct = _percentileRank(value, allValues)
      sourcePercentiles.push({ source, pct, count: value })
    }
    const activeSources = sourcePercentiles.filter(s => s.count > 0)
    const interestPct =
      activeSources.length === 0
        ? 0
        : Math.round(
            activeSources.reduce((acc, s) => acc + s.pct, 0) /
              activeSources.length,
          )
    const hiringCount = hiringBySkill[skill] ?? 0
    const hiringPct = _percentileRank(hiringCount, allHiring)

    // Categorise based on the (interest, hiring) quadrant.
    // Thresholds: 60+ percentile = "high", <60 = "low".
    const interestHigh = interestPct >= 60
    const hiringHigh = hiringPct >= 60 && hiringCount > 0
    const hasInterest = interestPct > 0 || activeSources.length > 0
    const hasHiring = hiringCount > 0

    let category: DivergenceCategory = "thin"
    if (!hasInterest && !hasHiring) category = "thin"
    else if (interestHigh && !hasHiring) category = "developer_fascination"
    else if (interestHigh && !hiringHigh) category = "rising_before_market"
    else if (interestHigh && hiringHigh) category = "aligned"
    else if (!interestHigh && hiringHigh) category = "cooling"
    else if (!hasInterest && hasHiring) category = "market_only"
    else category = "thin"

    // Pick the 3 sources with highest counts for this skill
    const topSources = sourcePercentiles
      .filter(s => s.count > 0)
      .sort((a, b) => b.count - a.count)
      .slice(0, 3)
      .map(s => ({ source: s.source, count: s.count }))

    return { skill, category, interestPct, hiringCount, topSources }
  })
}

const CATEGORY_META: Record<DivergenceCategory, { label: string; color: string; bg: string; border: string; icon: string; verdict: string }> = {
  rising_before_market: {
    label: "Rising before market",
    color: "#22d3ee",
    bg: "rgba(34, 211, 238, 0.06)",
    border: "rgba(34, 211, 238, 0.25)",
    icon: "↑",
    verdict: "Developers are talking about this faster than employers are hiring for it. Watch this skill.",
  },
  developer_fascination: {
    label: "Developer fascination",
    color: "#a78bfa",
    bg: "rgba(167, 139, 250, 0.06)",
    border: "rgba(167, 139, 250, 0.25)",
    icon: "✦",
    verdict: "High developer interest but no hiring footprint yet. Could be early; could be hype.",
  },
  aligned: {
    label: "Aligned",
    color: "#22c55e",
    bg: "rgba(34, 197, 94, 0.06)",
    border: "rgba(34, 197, 94, 0.25)",
    icon: "●",
    verdict: "Both interest and hiring are strong. Proven mainstream skill.",
  },
  cooling: {
    label: "Cooling",
    color: "#f59e0b",
    bg: "rgba(245, 158, 11, 0.06)",
    border: "rgba(245, 158, 11, 0.25)",
    icon: "↓",
    verdict: "Hiring is still strong but developer attention is fading — established and aging.",
  },
  market_only: {
    label: "Market only",
    color: "#fbbf24",
    bg: "rgba(251, 191, 36, 0.06)",
    border: "rgba(251, 191, 36, 0.25)",
    icon: "▣",
    verdict: "Job market wants this but developers aren't talking — niche or company-internal.",
  },
  thin: {
    label: "Thin signal",
    color: "#6b7280",
    bg: "rgba(107, 114, 128, 0.06)",
    border: "rgba(107, 114, 128, 0.2)",
    icon: "·",
    verdict: "Not enough data yet. Run more scans or wait for external sources to refresh.",
  },
}

const DIVERGENCE_PRIORITY: DivergenceCategory[] = [
  "rising_before_market",
  "developer_fascination",
  "aligned",
  "cooling",
  "market_only",
  "thin",
]

function DivergenceCard({ story }: { story: DivergenceStory }) {
  const meta = CATEGORY_META[story.category]
  return (
    <div style={{
      background: meta.bg,
      border: `1px solid ${meta.border}`,
      borderRadius: 10,
      padding: "14px 16px",
      display: "flex",
      flexDirection: "column",
      gap: 10,
    }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
          <div style={{
            width: 22, height: 22, borderRadius: "50%",
            background: meta.bg, border: `1px solid ${meta.border}`,
            display: "flex", alignItems: "center", justifyContent: "center",
            fontSize: 11, color: meta.color, fontWeight: 700, flexShrink: 0,
          }}>
            {meta.icon}
          </div>
          <div style={{ fontSize: 14, fontWeight: 600, color: "#fff", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
            {story.skill}
          </div>
        </div>
        <span style={{
          fontSize: 10, fontWeight: 600, padding: "3px 8px", borderRadius: 99,
          color: meta.color, background: meta.bg, border: `1px solid ${meta.border}`,
          letterSpacing: "0.02em", whiteSpace: "nowrap",
        }}>
          {meta.label}
        </span>
      </div>

      <div style={{ fontSize: 12, color: "var(--ink-2)", lineHeight: 1.5 }}>
        {meta.verdict}
      </div>

      {/* Two-column inline metrics */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, fontSize: 11 }}>
        <div>
          <div style={{ color: "var(--ink-3)", marginBottom: 3 }}>Interest signal</div>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <div style={{ width: 50, height: 4, background: "rgba(255,255,255,0.06)", borderRadius: 2, overflow: "hidden" }}>
              <div style={{ width: `${story.interestPct}%`, height: "100%", background: meta.color, opacity: 0.85 }} />
            </div>
            <span style={{ color: "#fff", fontWeight: 600 }}>{story.interestPct}/100</span>
          </div>
        </div>
        <div>
          <div style={{ color: "var(--ink-3)", marginBottom: 3 }}>Hiring signal</div>
          <div style={{ color: story.hiringCount > 0 ? "#fff" : "var(--ink-4)", fontWeight: 600 }}>
            {story.hiringCount > 0
              ? `${story.hiringCount} ${story.hiringCount === 1 ? "job" : "jobs"} observed`
              : "No hiring yet"}
          </div>
        </div>
      </div>

      {/* Source attribution chips */}
      {story.topSources.length > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
          {story.topSources.map(s => (
            <span key={s.source} style={{
              fontSize: 10, color: "var(--ink-3)",
              padding: "2px 7px", borderRadius: 99,
              background: "rgba(255,255,255,0.04)",
              border: "1px solid rgba(255,255,255,0.08)",
            }}>
              {SOURCE_ICON[s.source] ?? "•"} {SOURCE_LABEL[s.source] ?? s.source} · {s.count.toLocaleString()}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

function InterestVsHiringPanel({ data }: { data: InterestVsHiring | null }) {
  if (!data || data.skills.length === 0) {
    return (
      <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 20 }}>
        <div style={{ fontSize: 13, fontWeight: 600, color: "#fff", marginBottom: 4 }}>Interest vs Hiring</div>
        <div style={{ fontSize: 11, color: "var(--ink-3)", marginBottom: 14 }}>
          Where developer attention leads or lags the hiring market
        </div>
        <div style={{ height: 200, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--ink-4)", fontSize: 12 }}>
          {data?.note || "Run a scan to populate skills, then external signals will fetch on first load."}
        </div>
      </div>
    )
  }

  const stories = buildDivergenceStories(data)
  // Sort by category priority, then by interest signal within category, so
  // the most-actionable stories surface first.
  stories.sort((a, b) => {
    const aIdx = DIVERGENCE_PRIORITY.indexOf(a.category)
    const bIdx = DIVERGENCE_PRIORITY.indexOf(b.category)
    if (aIdx !== bIdx) return aIdx - bIdx
    return b.interestPct - a.interestPct
  })

  // Cap to 6 cards so the panel stays scannable
  const visible = stories.slice(0, 6)

  return (
    <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 20 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16 }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontSize: 13, fontWeight: 600, color: "#fff" }}>Interest vs Hiring</div>
          <div style={{ fontSize: 11, color: "var(--ink-3)" }}>
            Where developer attention leads or lags the hiring market.
            Each card is one skill's divergence story.
          </div>
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", justifyContent: "flex-end", maxWidth: 280 }}>
          {data.sources_enabled.map(s => (
            <span key={s} style={{
              fontSize: 10, color: "var(--ink-3)", padding: "2px 7px",
              background: "rgba(99,102,241,0.08)", borderRadius: 99,
              border: "1px solid rgba(99,102,241,0.2)",
            }}>
              {SOURCE_ICON[s] ?? "•"} {SOURCE_LABEL[s] ?? s}
            </span>
          ))}
        </div>
      </div>

      <div style={{
        marginTop: 14, display: "grid",
        gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))",
        gap: 12,
      }}>
        {visible.map(s => <DivergenceCard key={s.skill} story={s} />)}
      </div>

      {data.hiring_timeline.length === 0 && (
        <div style={{ fontSize: 10, color: "var(--ink-4)", marginTop: 12, fontStyle: "italic" }}>
          Hiring data will populate after your next scan — the observations table is fresh.
          Until then, "No hiring yet" on every card is honest, not broken.
        </div>
      )}
    </div>
  )
}

function VelocityChart({ signals, timeline }: {
  signals: VelocitySignal[]
  timeline: HiringTimeline | null
}) {
  const [highlighted, setHighlighted] = useState<string | null>(null)
  const visible = signals.slice(0, 10)

  // Prefer the real hiring timeline (computed from posted_at across all
  // accumulated scans) when it has ≥3 weeks of data. Otherwise fall back
  // to the truthful 2-point comparison from the velocity endpoint. No
  // synthetic interpolation in either case.
  const useTimeline =
    timeline !== null && timeline.weeks.length >= 3 && timeline.points.length > 0

  let chartData: Array<Record<string, unknown>>
  let chartSkills: string[]
  if (useTimeline && timeline) {
    // Pivot points → one row per week, columns per skill.
    // Use job_count (absolute) not frequency_pct: percentage-of-this-week's-
    // observations is volatile when sample sizes vary 10× across weeks
    // (sparse early weeks inflate single mentions to 30-50%; dense recent
    // weeks compress real activity to 1-3%). Absolute counts read honestly:
    // a skill rising means more jobs are mentioning it, full stop.
    const byWeek: Record<string, Record<string, number>> = {}
    timeline.weeks.forEach(w => { byWeek[w] = {} })
    timeline.points.forEach(p => {
      if (byWeek[p.week]) byWeek[p.week][p.canonical_name] = p.job_count
    })
    chartSkills = timeline.skills.slice(0, 10)
    chartData = timeline.weeks.map(w => ({ label: w, ...byWeek[w] }))
  } else {
    chartSkills = visible.map(s => s.canonical_name)
    chartData = ["Previous scan", "Latest scan"].map((label, i) => {
      const row: Record<string, unknown> = { label }
      visible.forEach(s => {
        row[s.canonical_name] = i === 0 ? s.prior_pct : s.current_pct
      })
      return row
    })
  }

  return (
    <div>
      <ResponsiveContainer width="100%" height={180}>
        <LineChart data={chartData} margin={{ top: 8, right: 60, bottom: 0, left: 0 }}>
          <XAxis dataKey="label" tick={{ fill: "#4b5563", fontSize: 10 }} axisLine={false} tickLine={false} />
          {/* When useTimeline: Y is absolute job_count, autoscale.
              Otherwise (2-point fallback): Y is a 0-100 percentage. */}
          <YAxis
            domain={useTimeline ? ["auto", "auto"] : [0, 100]}
            tick={{ fill: "#4b5563", fontSize: 9 }}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip contentStyle={{ background: "#12121a", border: "1px solid #1e1e2e", borderRadius: 8 }}
            labelStyle={{ color: "#fff" }} itemStyle={{ color: "#9ca3af" }} />
          {!useTimeline && (
            <ReferenceLine y={65} stroke="#f59e0b" strokeDasharray="3 2" strokeWidth={1} />
          )}
          {chartSkills.map((skillName, i) => (
            <Line key={skillName} type="monotone" dataKey={skillName}
              stroke={LINE_PALETTE[i % LINE_PALETTE.length]}
              strokeWidth={highlighted === skillName ? 2.5 : highlighted ? 0.8 : 1.5}
              opacity={highlighted && highlighted !== skillName ? 0.2 : 1}
              dot={false}
              onClick={() => setHighlighted(p => p === skillName ? null : skillName)} />
          ))}
        </LineChart>
      </ResponsiveContainer>
      {useTimeline && timeline?.note && (
        <div style={{ fontSize: 10, color: "var(--ink-4)", marginTop: 6, fontStyle: "italic" }}>
          {timeline.note}
        </div>
      )}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
        {chartSkills.map((skillName, i) => (
          <button key={skillName}
            onClick={() => setHighlighted(p => p === skillName ? null : skillName)}
            style={{
              display: "flex", alignItems: "center", gap: 5, padding: "3px 7px",
              borderRadius: 4, background: highlighted === skillName ? "#1e1e2e" : "transparent",
              border: "none", cursor: "pointer", opacity: highlighted && highlighted !== skillName ? 0.4 : 1,
            }}>
            <span style={{ width: 10, height: 2, background: LINE_PALETTE[i % LINE_PALETTE.length], borderRadius: 1, display: "inline-block" }} />
            <span style={{ fontSize: 10, color: "#9ca3af" }}>{skillName}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

// ─── Market Burning Fuse ──────────────────────────────────────────────────────

function MarketFuse({ clusters }: { clusters: ClusterFuse[] }) {
  const [showTip, setShowTip] = useState<string | null>(null)
  // Top 6 by urgency, highest first
  const sorted = [...clusters].sort((a, b) => b.urgency_now - a.urgency_now).slice(0, 6)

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
                  boxShadow: "0 8px 24px rgba(0,0,0,0.7)", maxWidth: 360,
                }}>
                  <div style={{ fontWeight: 600, marginBottom: 4 }}>{c.cluster_name}</div>
                  {/* Show actual member skills — no more "Other Skills" black hole */}
                  {c.skills.length > 0 && (
                    <div style={{ color: "#9ca3af", marginBottom: 6, fontSize: 10, lineHeight: 1.4 }}>
                      {c.skills.slice(0, 6).join(", ")}
                      {c.skills.length > 6 && ` +${c.skills.length - 6} more`}
                    </div>
                  )}
                  <div style={{ display: "flex", gap: 12, color: "#9ca3af", flexWrap: "wrap" }}>
                    <span>Now <strong style={{ color: "#fff" }}>{c.urgency_now.toFixed(1)}</strong></span>
                    <span>6mo <strong style={{ color: "#fff" }}>{c.urgency_6m == null ? "—" : c.urgency_6m.toFixed(1)}</strong></span>
                    <span>12mo <strong style={{ color: "#fff" }}>{c.urgency_12m == null ? "—" : c.urgency_12m.toFixed(1)}</strong></span>
                    <span>24mo <strong style={{ color: "#fff" }}>{c.urgency_24m == null ? "—" : c.urgency_24m.toFixed(1)}</strong></span>
                  </div>
                  {c.urgency_6m == null && (
                    <div style={{ color: "var(--ink-4)", fontSize: 10, marginTop: 4, fontStyle: "italic" }}>
                      Future projections appear after ≥3 historical scans.
                    </div>
                  )}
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
      <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11, color: "#22c55e", flexShrink: 0 }}>
        <div className="live-dot" />
        Live market data
      </div>
    </div>
  )
}

// ─── Main page ────────────────────────────────────────────────────────────────

export default function Trending() {
  const [velocity, setVelocity] = useState<VelocitySignal[]>([])
  const [alerts, setAlerts] = useState<VelocityAlert[]>([])
  const [clusters, setClusters] = useState<ClusterFuse[]>([])
  const [timeline, setTimeline] = useState<HiringTimeline | null>(null)
  const [interest, setInterest] = useState<InterestVsHiring | null>(null)
  const [loading, setLoading] = useState(true)
  const [lastRefresh, setLastRefresh] = useState<Date>(new Date())

  const load = () => {
    setLoading(true)
    Promise.all([
      client.get("/history/velocity?limit=30"),
      client.get("/history/alerts"),
      client.get("/history/clusters"),
      // Newer endpoints — handle 404 gracefully on older deployments.
      client.get("/history/hiring-timeline?weeks=12&top_skills=10").catch(() => ({ data: null })),
      // Interest-vs-hiring fans out to 8 external sources × 8 skills. Cold
      // cache can take 60s (GitHub paced at 6.5s × 8). 90s timeout covers
      // worst case; subsequent loads hit the 24h cache and finish in <1s.
      client.get("/history/interest-vs-hiring?weeks=12&top_skills=8", { timeout: 90000 })
        .catch(() => ({ data: null })),
    ]).then(([v, a, c, t, i]) => {
      setVelocity(v.data)
      setAlerts(a.data)
      setClusters(c.data)
      setTimeline(t?.data ?? null)
      setInterest(i?.data ?? null)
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
          <div style={{ display: "flex", alignItems: "center", gap: 7, padding: "5px 12px", borderRadius: 20, background: "rgba(34,197,94,0.1)", border: "1px solid rgba(34,197,94,0.25)", fontSize: 12, color: "#22c55e" }}>
            <div className="live-dot" />
            Live market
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
          {/* Panel 1 — Skill Constellation */}
          <ConstellationPanel signals={velocity} />

          {/* Panel 2 — Sankey */}
          <SankeyPanel signals={velocity} />

          {/* Panel 3 — Treemap / Sonar */}
          <TreemapPanel signals={velocity} />
        </div>
      )}

      {/* Bottom row: velocity + market fuse */}
      {velocity.length > 0 && (
        <div style={{ display: "grid", gridTemplateColumns: "3fr 2fr", gap: 16 }}>
          <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 20 }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: "#fff", marginBottom: 4 }}>Velocity Trends</div>
            <div style={{ fontSize: 11, color: "var(--ink-3)", marginBottom: 14 }}>
              {velocity.length > 0
                ? (timeline && timeline.weeks.length >= 3
                    ? "Jobs per week mentioning each skill (real hiring observations) · hover to highlight"
                    : "Frequency shift between your most recent scans · hover to highlight")
                : "Run at least 2 scans to see velocity"}
            </div>
            {velocity.length > 0 ? (
              <VelocityChart signals={velocity} timeline={timeline} />
            ) : (
              <div style={{ height: 180, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--ink-4)", fontSize: 12, border: "1px dashed var(--border)", borderRadius: 8 }}>
                Not enough history yet — velocity needs ≥2 completed scans
              </div>
            )}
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

      {/* Interest vs Hiring — external signal sources merged with hiring data */}
      {velocity.length > 0 && <InterestVsHiringPanel data={interest} />}

      {/* Word cloud */}
      {velocity.length > 0 && <WordCloud signals={velocity} />}

    </div>
  )
}
