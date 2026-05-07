import { motion, AnimatePresence } from "framer-motion"
import { ReactNode, useEffect, useRef, useState } from "react"

// ─── Card ─────────────────────────────────────────────────────────────────────
export function Card({ children, className = "", hover = false, onClick }: {
  children: ReactNode; className?: string; hover?: boolean; onClick?: () => void
}) {
  return (
    <motion.div
      onClick={onClick}
      className={`card ${hover ? "card-hover" : ""} ${className}`}
      whileHover={hover ? { y: -2 } : undefined}
      whileTap={hover ? { scale: 0.99 } : undefined}
      transition={{ type: "spring", stiffness: 500, damping: 35 }}
      style={{ cursor: hover || onClick ? "pointer" : undefined }}
    >
      {children}
    </motion.div>
  )
}

// ─── GlassCard ───────────────────────────────────────────────────────────────
export function GlassCard({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`glass rounded-2xl ${className}`}>{children}</div>
}

// ─── Section header ──────────────────────────────────────────────────────────
export function SectionHeader({ title, subtitle, action }: {
  title: string; subtitle?: string; action?: ReactNode
}) {
  return (
    <div className="flex items-start justify-between mb-6">
      <div>
        <h1 className="text-gradient font-bold" style={{ fontSize: 28, letterSpacing: "-0.5px" }}>{title}</h1>
        {subtitle && <p style={{ color: "var(--ink-3)", marginTop: 4, fontSize: 13 }}>{subtitle}</p>}
      </div>
      {action && <div className="flex-shrink-0">{action}</div>}
    </div>
  )
}

// ─── Badge ────────────────────────────────────────────────────────────────────
type QuadrantKey = "future_proof" | "leverage" | "endangered" | "commoditized"
type PriorityKey = "critical" | "high" | "medium"
type StatusKey = "completed" | "running" | "in_progress" | "failed" | "pending" | "cancelled"

const QMAP: Record<string, string> = {
  future_proof: "qbadge-future",
  leverage: "qbadge-leverage",
  endangered: "qbadge-endangered",
  commoditized: "qbadge-commoditized",
}

export function QuadrantBadge({ quadrant }: { quadrant: string }) {
  const label = quadrant.replace(/_/g, " ")
  return <span className={`tag ${QMAP[quadrant] || "qbadge-commoditized"}`}>{label}</span>
}

const PMAP: Record<string, string> = {
  critical: "pbadge-critical", high: "pbadge-high", medium: "pbadge-medium"
}
export function PriorityBadge({ priority }: { priority: string }) {
  return <span className={`tag ${PMAP[priority] || "pbadge-medium"}`}>{priority}</span>
}

const SMAP: Record<string, string> = {
  completed: "sbadge-completed", running: "sbadge-running", in_progress: "sbadge-running",
  failed: "sbadge-failed", pending: "sbadge-pending", cancelled: "sbadge-cancelled",
}
export function StatusBadge({ status }: { status: string }) {
  return <span className={`tag ${SMAP[status] || "sbadge-pending"}`}>{status}</span>
}

const TMAP: Record<string, string> = {
  rising: "tbadge-rising", falling: "tbadge-falling",
  stable: "tbadge-stable", spike: "tbadge-spike", fading: "tbadge-falling",
}
export function TrendBadge({ trend }: { trend: string }) {
  const icons: Record<string, string> = { rising: "↑", falling: "↓", spike: "⚡", fading: "↘", stable: "→" }
  return <span className={`tag ${TMAP[trend] || "tbadge-stable"}`}>{icons[trend] || ""} {trend}</span>
}

// ─── Score ring ───────────────────────────────────────────────────────────────
export function ScoreRing({ score, max = 100, size = 72, color = "#4a90e2", label }: {
  score: number; max?: number; size?: number; color?: string; label?: string
}) {
  const r = (size - 8) / 2
  const circ = 2 * Math.PI * r
  const pct = Math.min(1, score / max)
  const dash = pct * circ

  return (
    <div style={{ position: "relative", width: size, height: size, flexShrink: 0 }}>
      <svg width={size} height={size} style={{ transform: "rotate(-90deg)" }}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgba(255,255,255,0.07)" strokeWidth={6} />
        <motion.circle
          cx={size / 2} cy={size / 2} r={r}
          fill="none" stroke={color} strokeWidth={6}
          strokeLinecap="round"
          strokeDasharray={`${circ}`}
          initial={{ strokeDashoffset: circ }}
          animate={{ strokeDashoffset: circ - dash }}
          transition={{ duration: 1, ease: "easeOut", delay: 0.2 }}
          style={{ filter: `drop-shadow(0 0 6px ${color}60)` }}
        />
      </svg>
      <div style={{
        position: "absolute", inset: 0,
        display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center"
      }}>
        <span style={{ fontFamily: "JetBrains Mono", fontSize: size / 4.2, fontWeight: 600, color }}>
          {Math.round(score)}
        </span>
        {label && <span style={{ fontSize: 9, color: "var(--ink-3)", marginTop: 1 }}>{label}</span>}
      </div>
    </div>
  )
}

// ─── Animated bar ─────────────────────────────────────────────────────────────
export function AnimBar({ pct, color = "#4a90e2", height = 4, delay = 0 }: {
  pct: number; color?: string; height?: number; delay?: number
}) {
  return (
    <div className="progress-track" style={{ height, borderRadius: 99 }}>
      <motion.div
        style={{ height, borderRadius: 99, background: color, boxShadow: `0 0 6px ${color}60` }}
        initial={{ width: 0 }}
        animate={{ width: `${Math.min(100, pct)}%` }}
        transition={{ duration: 0.8, ease: "easeOut", delay }}
      />
    </div>
  )
}

// ─── Number ticker ────────────────────────────────────────────────────────────
export function NumberTicker({ value, suffix = "", decimals = 0, color }: {
  value: number; suffix?: string; decimals?: number; color?: string
}) {
  const [displayed, setDisplayed] = useState(0)
  useEffect(() => {
    let start: number | null = null
    const duration = 800
    const target = value
    const step = (ts: number) => {
      if (!start) start = ts
      const progress = Math.min((ts - start) / duration, 1)
      const ease = 1 - Math.pow(1 - progress, 3)
      setDisplayed(target * ease)
      if (progress < 1) requestAnimationFrame(step)
    }
    requestAnimationFrame(step)
  }, [value])

  return (
    <span style={color ? { color } : undefined}>
      {decimals > 0 ? displayed.toFixed(decimals) : Math.round(displayed)}{suffix}
    </span>
  )
}

// ─── Skeleton ─────────────────────────────────────────────────────────────────
export function Skeleton({ h = "16px", w = "100%", radius = 8 }: {
  h?: string | number; w?: string | number; radius?: number
}) {
  return (
    <div className="shimmer" style={{ height: h, width: w, borderRadius: radius }} />
  )
}

export function SkeletonCard({ lines = 3 }: { lines?: number }) {
  return (
    <div className="card p-5 flex flex-col gap-3">
      <Skeleton h={18} w="60%" />
      {Array.from({ length: lines - 1 }).map((_, i) => (
        <Skeleton key={i} h={12} w={`${70 + i * 10}%`} />
      ))}
    </div>
  )
}

// ─── Empty state ──────────────────────────────────────────────────────────────
export function EmptyState({ icon = "◎", title, body, action }: {
  icon?: string; title: string; body?: string; action?: ReactNode
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3 }}
      style={{ textAlign: "center", padding: "64px 32px", color: "var(--ink-3)" }}
    >
      <div style={{ fontSize: 40, marginBottom: 16, opacity: 0.4 }}>{icon}</div>
      <div style={{ fontSize: 15, fontWeight: 600, color: "var(--ink-2)", marginBottom: 8 }}>{title}</div>
      {body && <div style={{ fontSize: 13, maxWidth: 380, margin: "0 auto" }}>{body}</div>}
      {action && <div style={{ marginTop: 20 }}>{action}</div>}
    </motion.div>
  )
}

// ─── Segmented control ────────────────────────────────────────────────────────
export function SegControl<T extends string>({ tabs, active, onChange }: {
  tabs: { id: T; label: string; count?: number }[];
  active: T;
  onChange: (t: T) => void;
}) {
  return (
    <div className="seg-control">
      {tabs.map(t => (
        <button key={t.id} className={`seg-btn ${active === t.id ? "active" : ""}`} onClick={() => onChange(t.id)}>
          {t.label}{t.count != null ? ` (${t.count})` : ""}
        </button>
      ))}
    </div>
  )
}

// ─── Tooltip wrapper ──────────────────────────────────────────────────────────
export function Tooltip({ content, children }: { content: ReactNode; children: ReactNode }) {
  const [visible, setVisible] = useState(false)
  const [pos, setPos] = useState({ x: 0, y: 0 })
  const ref = useRef<HTMLDivElement>(null)

  return (
    <div
      ref={ref}
      style={{ position: "relative", display: "inline-flex" }}
      onMouseEnter={() => setVisible(true)}
      onMouseLeave={() => setVisible(false)}
    >
      {children}
      <AnimatePresence>
        {visible && (
          <motion.div
            className="tooltip"
            style={{ bottom: "calc(100% + 8px)", left: "50%", transform: "translateX(-50%)" }}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 4 }}
            transition={{ duration: 0.12 }}
          >
            {content}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

// ─── Page motion wrapper ──────────────────────────────────────────────────────
export function PageMotion({ children }: { children: ReactNode }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.22, ease: "easeOut" }}
    >
      {children}
    </motion.div>
  )
}

// ─── Stagger children ─────────────────────────────────────────────────────────
export function StaggerList({ children, delay = 0.05 }: { children: ReactNode[]; delay?: number }) {
  return (
    <motion.div
      initial="hidden"
      animate="visible"
      variants={{ visible: { transition: { staggerChildren: delay } } }}
    >
      {(children as ReactNode[]).map((child, i) => (
        <motion.div
          key={i}
          variants={{
            hidden: { opacity: 0, y: 14 },
            visible: { opacity: 1, y: 0, transition: { duration: 0.25, ease: "easeOut" } },
          }}
        >
          {child}
        </motion.div>
      ))}
    </motion.div>
  )
}

// ─── Mini sparkline bar ───────────────────────────────────────────────────────
export function FreqBar({ pct, color = "#4a90e2" }: { pct: number; color?: string }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8, flex: 1 }}>
      <div style={{ flex: 1, height: 3, background: "var(--surface-3)", borderRadius: 99, overflow: "hidden" }}>
        <motion.div
          style={{ height: "100%", background: color, borderRadius: 99 }}
          initial={{ width: 0 }}
          animate={{ width: `${pct}%` }}
          transition={{ duration: 0.7, ease: "easeOut" }}
        />
      </div>
      <span style={{ fontFamily: "JetBrains Mono", fontSize: 11, color: "var(--ink-2)", minWidth: 38, textAlign: "right" }}>
        {pct.toFixed(1)}%
      </span>
    </div>
  )
}

// ─── Stat card ────────────────────────────────────────────────────────────────
export function StatCard({ label, value, sub, color }: {
  label: string; value: ReactNode; sub?: string; color?: string
}) {
  return (
    <Card className="p-5">
      <div style={{ fontSize: 11, color: "var(--ink-3)", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>
        {label}
      </div>
      <div style={{ fontSize: 28, fontWeight: 700, fontFamily: "JetBrains Mono", color: color || "var(--ink-1)", letterSpacing: "-1px" }}>
        {value}
      </div>
      {sub && <div style={{ fontSize: 11, color: "var(--ink-3)", marginTop: 4 }}>{sub}</div>}
    </Card>
  )
}

// ─── Inline divider ───────────────────────────────────────────────────────────
export function Divider({ label }: { label?: string }) {
  if (!label) return <div style={{ borderTop: "1px solid var(--border)", margin: "20px 0" }} />
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 12, margin: "20px 0" }}>
      <div style={{ flex: 1, borderTop: "1px solid var(--border)" }} />
      <span style={{ fontSize: 10, color: "var(--ink-4)", textTransform: "uppercase", letterSpacing: "0.1em" }}>{label}</span>
      <div style={{ flex: 1, borderTop: "1px solid var(--border)" }} />
    </div>
  )
}

// ─── Urgency color helper (exported for reuse) ────────────────────────────────
export function urgencyColor(score: number): string {
  if (score >= 8) return "#ef4444"
  if (score >= 6) return "#f59e0b"
  if (score >= 4) return "#3b82f6"
  return "#22c55e"
}

export function zoneColor(quadrant: string): string {
  const map: Record<string, string> = {
    future_proof: "#22c55e", leverage: "#3b82f6",
    fading: "#f59e0b", automated: "#6b7280",
    emerging: "#818cf8",
    // legacy compat
    endangered: "#f59e0b", commoditized: "#6b7280",
  }
  return map[quadrant] || "#6b7280"
}
