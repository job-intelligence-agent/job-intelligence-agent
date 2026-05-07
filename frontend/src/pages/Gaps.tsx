import { useState, useEffect } from "react"
import { motion, AnimatePresence } from "framer-motion"
import client from "../api/client"
import { Card, SectionHeader, ScoreRing, AnimBar, EmptyState, SkeletonCard, SegControl, zoneColor } from "../components/ui"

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

type Tab = "gaps" | "strengths" | "path";

function AlignmentHero({ pct }: { pct: number }) {
  const color = pct >= 70 ? "var(--ap-green)" : pct >= 40 ? "var(--ap-orange)" : "var(--ap-red)";
  const label = pct >= 70 ? "Strong fit" : pct >= 40 ? "Partial fit" : "Weak fit";
  return (
    <div style={{
      display: "flex", flexDirection: "row", alignItems: "center", gap: 48,
      padding: "48px 56px", marginBottom: 40, borderRadius: 20,
      background: "var(--card)", border: "1px solid var(--border)",
    }}>
      <ScoreRing score={pct} max={100} size={160} color={color} label="aligned" />
      <div style={{ flex: 1 }}>
        <p style={{ fontSize: 13, color: "var(--ink-3)", marginBottom: 8 }}>Resume market alignment</p>
        <div style={{ display: "flex", alignItems: "baseline", gap: 12, marginBottom: 24 }}>
          <span style={{ fontSize: 52, fontWeight: 800, fontFamily: "JetBrains Mono", color, letterSpacing: "-2px" }}>
            {pct.toFixed(1)}%
          </span>
          <span style={{
            fontSize: 13, padding: "4px 12px", borderRadius: 999,
            background: color + "22", color, fontWeight: 600,
          }}>{label}</span>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
          <div style={{ padding: "16px 20px", borderRadius: 14, background: "var(--surface-3)" }}>
            <p style={{ fontSize: 11, color: "var(--ink-4)", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>What you have</p>
            <p style={{ fontSize: 26, fontWeight: 800, color: "var(--ap-green)", fontFamily: "JetBrains Mono" }}>{pct.toFixed(0)}%</p>
          </div>
          <div style={{ padding: "16px 20px", borderRadius: 14, background: "var(--surface-3)" }}>
            <p style={{ fontSize: 11, color: "var(--ink-4)", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>Opportunity gap</p>
            <p style={{ fontSize: 26, fontWeight: 800, color: "var(--ap-orange)", fontFamily: "JetBrains Mono" }}>{(100 - pct).toFixed(0)}%</p>
          </div>
        </div>
      </div>
    </div>
  );
}

function MoatCard({ skill, index }: { skill: StrengthItem; index: number }) {
  const zone = skill.quadrant || "commoditized";
  const zc = zoneColor(zone);
  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.04, type: "spring", stiffness: 280, damping: 26 }}
      className="card card-hover p-4"
    >
      <div className="flex items-start justify-between mb-3">
        <h3 className="font-medium text-sm" style={{ color: "var(--ink-1)" }}>{skill.canonical_name}</h3>
        {skill.quadrant && (
          <span className="text-xs px-2 py-0.5 rounded-full" style={{ background: zc + "22", color: zc }}>
            {skill.quadrant.replace("_", " ")}
          </span>
        )}
      </div>
      <div className="flex items-center gap-2">
        <div className="flex-1 h-1 rounded-full" style={{ background: "var(--surface-3)" }}>
          <div className="h-1 rounded-full transition-all" style={{ width: `${skill.frequency_pct}%`, background: zc }} />
        </div>
        <span className="text-xs font-mono" style={{ color: "var(--ink-3)" }}>{skill.frequency_pct.toFixed(0)}%</span>
      </div>
      {skill.irreplaceability_score != null && (
        <p className="text-xs mt-2" style={{ color: "var(--ink-4)" }}>
          Irreplaceability {skill.irreplaceability_score}/100
        </p>
      )}
    </motion.div>
  );
}

function GapCard({ gap, index }: { gap: GapItem; index: number }) {
  const [open, setOpen] = useState(false);
  const zone = gap.quadrant || "commoditized";
  const zc = zoneColor(zone);
  const pColors: Record<string, string> = {
    critical: "var(--ap-red)",
    high: "var(--ap-orange)",
    medium: "var(--ink-3)",
  };
  const pc = pColors[gap.priority || "medium"] || pColors.medium;
  return (
    <motion.div
      initial={{ opacity: 0, x: -16 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ delay: index * 0.05, type: "spring", stiffness: 260, damping: 24 }}
    >
      <div
        className="card card-hover cursor-pointer select-none"
        onClick={() => setOpen(o => !o)}
        style={{ borderColor: open ? pc + "44" : undefined }}
      >
        <div className="flex items-center gap-4 p-4">
          <span className="text-2xl font-bold font-mono w-8 flex-shrink-0" style={{ color: "var(--ink-4)" }}>
            {String(index + 1).padStart(2, "0")}
          </span>
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="font-medium" style={{ color: "var(--ink-1)" }}>{gap.canonical_name}</span>
              {gap.priority && (
                <span className="text-xs px-2 py-0.5 rounded-full" style={{ background: pc + "20", color: pc }}>
                  {gap.priority}
                </span>
              )}
              {gap.quadrant && (
                <span className="text-xs px-2 py-0.5 rounded-full" style={{ background: zc + "20", color: zc }}>
                  {gap.quadrant.replace("_", " ")}
                </span>
              )}
            </div>
            <div className="flex gap-3 mt-1 text-xs" style={{ color: "var(--ink-4)" }}>
              <span>In {gap.frequency_pct.toFixed(1)}% of jobs</span>
              {gap.hard_req_pct > 0 && <span>Hard req {gap.hard_req_pct.toFixed(1)}%</span>}
              {gap.learning_time_weeks && <span>{gap.learning_time_weeks}w to learn</span>}
            </div>
          </div>
          <motion.span
            animate={{ rotate: open ? 180 : 0 }}
            transition={{ duration: 0.2 }}
            className="text-xs flex-shrink-0"
            style={{ color: "var(--ink-4)" }}
          >
            ▼
          </motion.span>
        </div>

        <AnimatePresence initial={false}>
          {open && (
            <motion.div
              key="bridge"
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.22, ease: "easeInOut" }}
              style={{ overflow: "hidden" }}
            >
              <div className="px-4 pb-4 pt-0 border-t" style={{ borderColor: "var(--border)" }}>
                <div className="flex items-center gap-2 mb-2 mt-3">
                  <span className="text-xs font-medium" style={{ color: "var(--ink-3)" }}>Bridge recommendation</span>
                </div>
                <p className="text-sm" style={{ color: "var(--ink-2)" }}>{gap.bridge_recommendation}</p>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </motion.div>
  );
}

function LearningPath({ skills }: { skills: string[] }) {
  return (
    <div className="relative pl-8">
      <div className="absolute left-3 top-4 bottom-4 w-px" style={{ background: "var(--border-hi)" }} />
      <div className="space-y-3">
        {skills.map((skill, i) => (
          <motion.div
            key={skill}
            initial={{ opacity: 0, x: -12 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: i * 0.06, type: "spring", stiffness: 300, damping: 28 }}
            className="relative flex items-center gap-4 p-4 rounded-2xl"
            style={{
              background: i === 0 ? "linear-gradient(135deg, var(--ap-blue)14, var(--surface-2))" : "var(--surface-2)",
              border: `1px solid ${i === 0 ? "var(--ap-blue)40" : "var(--border)"}`,
            }}
          >
            <div
              className="absolute -left-5 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold"
              style={{
                background: i === 0 ? "var(--ap-blue)" : "var(--surface-3)",
                color: i === 0 ? "#fff" : "var(--ink-3)",
                border: `2px solid ${i === 0 ? "var(--ap-blue)" : "var(--border-hi)"}`,
              }}
            >
              {i + 1}
            </div>
            <span className="font-medium text-sm" style={{ color: i === 0 ? "var(--ap-blue)" : "var(--ink-1)" }}>
              {skill}
            </span>
            {i === 0 && (
              <span className="ml-auto text-xs px-2 py-0.5 rounded-full" style={{ background: "var(--ap-blue)20", color: "var(--ap-blue)" }}>
                Start here
              </span>
            )}
          </motion.div>
        ))}
      </div>
    </div>
  );
}

export default function Gaps() {
  const [analysis, setAnalysis] = useState<GapAnalysis | null>(null);
  const [loading, setLoading] = useState(false);
  const [tab, setTab] = useState<Tab>("gaps");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const paramId = params.get("scan");
    const resolveId = async () => {
      if (paramId) return parseInt(paramId);
      try {
        const r = await client.get("/history/scans?limit=5");
        const completed = (r.data as any[]).find((s: any) => s.status === "completed");
        return completed ? completed.id : (r.data[0]?.id ?? 1);
      } catch { return 1; }
    };
    setLoading(true);
    resolveId().then(id => client.get(`/results/${id}/gaps`))
      .then(r => setAnalysis(r.data))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const tabs = [
    { id: "gaps" as Tab, label: "Gaps", count: analysis?.gaps.length },
    { id: "strengths" as Tab, label: "Strengths", count: analysis?.strengths.length },
    { id: "path" as Tab, label: "Learning Path" },
  ];

  if (loading) {
    return (
      <div style={{ maxWidth: 980, margin: "0 auto", display: "flex", flexDirection: "column", gap: 16 }}>
        <SkeletonCard lines={3} />
        <SkeletonCard lines={2} />
        <SkeletonCard lines={2} />
      </div>
    );
  }

  const alignmentPct = analysis?.resume_alignment_pct ?? 0;
  const hasData = analysis && (analysis.gaps.length > 0 || analysis.strengths.length > 0 || alignmentPct > 0);

  return (
    <div style={{ maxWidth: 980, margin: "0 auto", width: "100%" }}>
      <div style={{ textAlign: "center", marginBottom: 48 }}>
        <h1 style={{ fontSize: 40, fontWeight: 800, color: "var(--ink-1)", letterSpacing: "-1px", marginBottom: 10 }}>
          Gap Analysis
        </h1>
        <p style={{ fontSize: 15, color: "var(--ink-3)" }}>Your skills vs what the market demands right now</p>
      </div>

      {hasData ? (
        <AlignmentHero pct={alignmentPct} />
      ) : (
        <EmptyState
          icon="🎯"
          title="No gap data yet"
          body="Run a scan first to see your gap analysis."
        />
      )}

      {hasData && (
        <>
          <SegControl<Tab>
            tabs={tabs.map(t => ({ id: t.id, label: t.label, count: t.count }))}
            active={tab}
            onChange={setTab}
          />

          <div className="mt-6">
            <AnimatePresence mode="wait">
              {tab === "gaps" && (
                <motion.div
                  key="gaps"
                  initial={{ opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  transition={{ duration: 0.18 }}
                  className="space-y-3"
                >
                  {analysis.gaps.length > 0 ? (
                    analysis.gaps.map((g, i) => <GapCard key={g.canonical_name} gap={g} index={i} />)
                  ) : (
                    <EmptyState icon="✅" title="No gaps found" body="You're well aligned with market demand." />
                  )}
                </motion.div>
              )}

              {tab === "strengths" && (
                <motion.div
                  key="strengths"
                  initial={{ opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  transition={{ duration: 0.18 }}
                  style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 16 }}
                >
                  {analysis.strengths.length > 0 ? (
                    analysis.strengths.map((s, i) => <MoatCard key={s.canonical_name} skill={s} index={i} />)
                  ) : (
                    <div style={{ gridColumn: "span 3" }}>
                      <EmptyState icon="💪" title="No strength data yet" body="Complete a scan to see your skill moat." />
                    </div>
                  )}
                </motion.div>
              )}

              {tab === "path" && (
                <motion.div
                  key="path"
                  initial={{ opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  transition={{ duration: 0.18 }}
                >
                  <p className="text-sm mb-6" style={{ color: "var(--ink-3)" }}>
                    Ordered by impact × demand. Start at the top.
                  </p>
                  {analysis.priority_learning_path.length > 0 ? (
                    <LearningPath skills={analysis.priority_learning_path} />
                  ) : (
                    <EmptyState icon="🗺️" title="No learning path yet" body="Gap analysis needed to generate your path." />
                  )}
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </>
      )}
    </div>
  );
}
