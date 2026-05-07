// Orbit Convergence — Variant 3: Sidebar / Header (32px mark height)
// Scale factor: 16/72 = 0.2222 | rx=16, ry=5
// Nodes: Green(16,0)  Indigo(8,14)  Amber(8,-14)

export function LogoSidebar({ className }: { className?: string }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
      {/* Mark — viewBox "-22 -22 44 44" */}
      <svg
        viewBox="-22 -22 44 44"
        width={32}
        height={32}
        role="img"
        aria-label="JIA — Job Intelligence Agent"
        className={className}
        style={{ overflow: "visible", flexShrink: 0 }}
      >
        <style>{`
          @keyframes orbit-pulse-sb {
            0%, 100% { opacity: 0.4; }
            50%       { opacity: 0.12; }
          }
          @keyframes core-breathe-sb {
            0%, 100% { opacity: 0.95; }
            50%       { opacity: 0.70; }
          }
        `}</style>

        {/* ── 1. Orbit tracks ── */}
        <ellipse rx={16} ry={5} fill="none" stroke="#22c55e" strokeWidth={0.8} opacity={0.35} />
        <ellipse rx={16} ry={5} fill="none" stroke="#818cf8" strokeWidth={0.8} opacity={0.35} transform="rotate(60)" />
        <ellipse rx={16} ry={5} fill="none" stroke="#f59e0b" strokeWidth={0.8} opacity={0.35} transform="rotate(-60)" />

        {/* ── 2. Front arcs ── */}
        <path d="M16,0 A16,5 0 0,0 -16,0" fill="none" stroke="#22c55e" strokeWidth={1.2} opacity={0.9} />
        <g transform="rotate(60)">
          <path d="M16,0 A16,5 0 0,0 -16,0" fill="none" stroke="#818cf8" strokeWidth={1.2} opacity={0.9} />
        </g>
        <g transform="rotate(-60)">
          <path d="M16,0 A16,5 0 0,0 -16,0" fill="none" stroke="#f59e0b" strokeWidth={1.2} opacity={0.9} />
        </g>

        {/* ── 3. Center ── */}
        <circle r={4} fill="#111827" stroke="#2a3a4a" strokeWidth={0.8} />

        {/* ── 4. Node bodies ── */}
        <circle cx={16}  cy={0}   r={2.5} fill="#052e16" stroke="#22c55e" strokeWidth={1.2} />
        <circle cx={8}   cy={14}  r={2.5} fill="#1e1b4b" stroke="#818cf8" strokeWidth={1.2} />
        <circle cx={8}   cy={-14} r={2.5} fill="#1c1003" stroke="#f59e0b" strokeWidth={1.2} />

        {/* ── 5. Node core dots ── */}
        <circle cx={16}  cy={0}   r={1.2} fill="#22c55e" />
        <circle cx={8}   cy={14}  r={1.2} fill="#818cf8" />
        <circle cx={8}   cy={-14} r={1.2} fill="#f59e0b" />

        {/* ── 6. Center core dot ── */}
        <circle
          r={1.8} fill="#ffffff" opacity={0.95}
          style={{ animation: "core-breathe-sb 4s ease-in-out infinite" }}
        />
      </svg>

      {/* Wordmark */}
      <div style={{ display: "flex", flexDirection: "column", lineHeight: 1, gap: 3 }}>
        <span style={{ fontSize: 14, fontWeight: 700, color: "#ffffff", letterSpacing: "0.04em" }}>JIA</span>
        <span style={{ fontSize: 9,  fontWeight: 400, color: "#4b5563",  letterSpacing: "0.02em" }}>Intelligence Agent</span>
      </div>
    </div>
  )
}
