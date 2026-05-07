// Orbit Convergence — Variant 4: Top Navigation Bar (24px mark height)
// Scale factor: 11/72 = 0.1528 | rx=11, ry=3.5
// Nodes: Green(11,0)  Indigo(5.5,9.5)  Amber(5.5,-9.5)

export function LogoNav({ className }: { className?: string }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
      {/* Mark only — viewBox tight around 32x32 content */}
      <svg
        viewBox="-16 -16 32 32"
        width={36}
        height={36}
        role="img"
        aria-label="JIA — Job Intelligence Agent"
        className={className}
        style={{ overflow: "visible", flexShrink: 0 }}
      >
        <style>{`
          @keyframes core-breathe-nav {
            0%, 100% { opacity: 0.95; }
            50%       { opacity: 0.70; }
          }
        `}</style>

        {/* ── 1. Orbit tracks (dim full ellipses) ── */}
        {/* Green — 0° */}
        <ellipse rx={11} ry={3.5} fill="none" stroke="#22c55e" strokeWidth={0.7} opacity={0.35} />
        {/* Indigo — 60° */}
        <ellipse rx={11} ry={3.5} fill="none" stroke="#818cf8" strokeWidth={0.7} opacity={0.35} transform="rotate(60)" />
        {/* Amber — -60° */}
        <ellipse rx={11} ry={3.5} fill="none" stroke="#f59e0b" strokeWidth={0.7} opacity={0.35} transform="rotate(-60)" />

        {/* ── 2. Front arcs (bright, upper half — creates 3-D depth) ── */}
        <path d="M11,0 A11,3.5 0 0,0 -11,0" fill="none" stroke="#22c55e" strokeWidth={1.1} opacity={0.9} />
        <g transform="rotate(60)">
          <path d="M11,0 A11,3.5 0 0,0 -11,0" fill="none" stroke="#818cf8" strokeWidth={1.1} opacity={0.9} />
        </g>
        <g transform="rotate(-60)">
          <path d="M11,0 A11,3.5 0 0,0 -11,0" fill="none" stroke="#f59e0b" strokeWidth={1.1} opacity={0.9} />
        </g>

        {/* ── 3. Center (simplified — single ring + core) ── */}
        <circle r={3} fill="#111827" stroke="#1e293b" strokeWidth={0.8} />

        {/* ── 4. Node body circles ── */}
        <circle cx={11}   cy={0}    r={2} fill="#052e16" stroke="#22c55e" strokeWidth={1.0} />
        <circle cx={5.5}  cy={9.5}  r={2} fill="#1e1b4b" stroke="#818cf8" strokeWidth={1.0} />
        <circle cx={5.5}  cy={-9.5} r={2} fill="#1c1003" stroke="#f59e0b" strokeWidth={1.0} />

        {/* ── 5. Node core dots ── */}
        <circle cx={11}   cy={0}    r={1} fill="#22c55e" />
        <circle cx={5.5}  cy={9.5}  r={1} fill="#818cf8" />
        <circle cx={5.5}  cy={-9.5} r={1} fill="#f59e0b" />

        {/* ── 6. Center core dot (topmost) ── */}
        <circle
          r={1.4} fill="#ffffff" opacity={0.95}
          style={{ animation: "core-breathe-nav 4s ease-in-out infinite" }}
        />
      </svg>

      {/* Wordmark */}
      <div style={{ display: "flex", flexDirection: "column", lineHeight: 1, gap: 4 }}>
        <span style={{ fontSize: 16, fontWeight: 700, color: "#ffffff", letterSpacing: "0.04em" }}>JIA</span>
        <span style={{ fontSize: 10, fontWeight: 400, color: "#4b5563", letterSpacing: "0.06em" }}>Intelligence</span>
      </div>
    </div>
  )
}
