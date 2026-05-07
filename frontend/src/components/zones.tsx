// Shared zone/quadrant helpers — single source of truth for colors and labels.
// All pages import from here. Never duplicate these values.

export type Zone = "future_proof" | "leverage" | "fading" | "automated" | "emerging"
  | "endangered" | "commoditized"  // legacy DB values, treated as fading/automated

export const ZONE_COLOR: Record<string, string> = {
  future_proof: "#22c55e",
  leverage:     "#3b82f6",
  fading:       "#f59e0b",
  automated:    "#6b7280",
  emerging:     "#818cf8",
  // legacy compat
  endangered:   "#f59e0b",
  commoditized: "#6b7280",
}

export const ZONE_BG: Record<string, string> = {
  future_proof: "rgba(34,197,94,0.06)",
  leverage:     "rgba(59,130,246,0.06)",
  fading:       "rgba(245,158,11,0.08)",
  automated:    "rgba(107,114,128,0.06)",
  emerging:     "rgba(129,140,248,0.06)",
  endangered:   "rgba(245,158,11,0.08)",
  commoditized: "rgba(107,114,128,0.06)",
}

export const ZONE_LABEL: Record<string, string> = {
  future_proof: "Future-Proof",
  leverage:     "Leverage",
  fading:       "Fading",
  automated:    "Automated",
  emerging:     "Emerging",
  endangered:   "Fading",
  commoditized: "Automated",
}

export const ZONE_CLASS: Record<string, string> = {
  future_proof: "zone-future",
  leverage:     "zone-leverage",
  fading:       "zone-fading",
  automated:    "zone-auto",
  emerging:     "zone-emerging",
  endangered:   "zone-fading",
  commoditized: "zone-auto",
}

export function zoneColor(q: string): string {
  return ZONE_COLOR[q] || "#6b7280"
}

export function ZoneBadge({ zone }: { zone: string }) {
  const cls = ZONE_CLASS[zone] || "zone-auto"
  const label = ZONE_LABEL[zone] || zone
  return <span className={`zone-badge ${cls}`}>{label}</span>
}

export function CircularGauge({
  value, max = 100, size = 80, empty = false, label,
}: {
  value: number; max?: number; size?: number; empty?: boolean; label?: string
}) {
  const r = (size - 10) / 2
  const circ = 2 * Math.PI * r
  const pct = empty ? 0 : Math.min(1, value / max)
  const color = empty ? "#2a2a3e"
    : value / max >= 0.81 ? "#22c55e"
    : value / max >= 0.61 ? "#3b82f6"
    : value / max >= 0.31 ? "#f59e0b"
    : "#ef4444"
  const textColor = empty ? "#6b7280" : color

  return (
    <div style={{ position: "relative", width: size, height: size, flexShrink: 0 }}>
      <svg width={size} height={size} style={{ transform: "rotate(-90deg)" }}>
        <circle cx={size/2} cy={size/2} r={r} fill="none" stroke="#1e1e2e" strokeWidth={7} />
        {!empty && (
          <circle
            cx={size/2} cy={size/2} r={r}
            fill="none" stroke={color} strokeWidth={7}
            strokeLinecap="round"
            strokeDasharray={`${pct * circ} ${circ}`}
            style={{ transition: "stroke-dasharray 1s ease" }}
          />
        )}
      </svg>
      <div style={{
        position: "absolute", inset: 0,
        display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center",
      }}>
        <span style={{ fontSize: size / 3.5, fontWeight: 700, color: textColor, fontFamily: "monospace" }}>
          {empty ? "–" : `${Math.round(value)}`}
        </span>
        {label && <span style={{ fontSize: 9, color: "var(--ink-3)", marginTop: 1 }}>{label}</span>}
      </div>
    </div>
  )
}
