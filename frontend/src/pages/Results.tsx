import { useState, useEffect, useCallback } from "react"
import { motion, AnimatePresence } from "framer-motion"
import client from "../api/client"
import { Card, SectionHeader, QuadrantBadge, SegControl, FreqBar, EmptyState, SkeletonCard, ScoreRing, zoneColor, urgencyColor } from "../components/ui"

interface CoOccurrence { skill: string; count: number }

interface SkillResult {
  canonical_name: string
  frequency_pct: number
  hard_req_pct: number
  nice_to_have_pct: number
  job_count: number
  irreplaceability_score?: number
  ai_risk_score?: number
  urgency_score?: number
  quadrant?: string
  half_life_months?: number
  trajectory?: string
  bridge_recommendation?: string
  co_occurrences: CoOccurrence[]
}

interface JobCard {
  id?: number
  title: string
  company: string
  location?: string
  seniority?: string
  salary_min?: number
  salary_max?: number
  salary_currency?: string
  apply_url?: string
  posted_at?: string
  source?: string
  match_score?: number
  matched_skills: string[]
  missing_skills?: string[]
}

// ─── Skill detail drawer ──────────────────────────────────────────────────────
function SkillDrawer({ skill, onClose }: { skill: SkillResult; onClose: () => void }) {
  const color = zoneColor(skill.quadrant || "commoditized")
  return (
    <motion.div
      initial={{ opacity: 0, x: 20 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: 20 }}
      transition={{ type: "spring", stiffness: 400, damping: 35 }}
      style={{
        position: "fixed", top: 0, right: 0, width: 340, height: "100dvh",
        background: "var(--surface-1)",
        borderLeft: "1px solid var(--border-hi)",
        boxShadow: "-16px 0 48px rgba(0,0,0,0.5)",
        zIndex: 50, overflowY: "auto", padding: 24,
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 24 }}>
        <div>
          <div style={{ fontSize: 16, fontWeight: 700, color: "var(--ink-1)", marginBottom: 4 }}>
            {skill.canonical_name}
          </div>
          {skill.quadrant && <QuadrantBadge quadrant={skill.quadrant} />}
        </div>
        <button className="btn-ghost" onClick={onClose} style={{ fontSize: 16 }}>✕</button>
      </div>

      {/* Score ring */}
      <div style={{ display: "flex", justifyContent: "center", marginBottom: 24 }}>
        <ScoreRing
          score={skill.irreplaceability_score || 50}
          max={100}
          size={88}
          color={color}
          label="irrepl."
        />
      </div>

      {/* Metrics grid */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginBottom: 20 }}>
        {[
          { label: "Frequency", value: `${skill.frequency_pct.toFixed(1)}%`, color: "var(--ap-blue)" },
          { label: "Hard req", value: `${skill.hard_req_pct.toFixed(1)}%`, color: "var(--ap-orange)" },
          { label: "AI risk", value: skill.ai_risk_score != null ? `${skill.ai_risk_score}/100` : "—", color: urgencyColor(skill.ai_risk_score || 0) },
          { label: "Half-life", value: skill.half_life_months ? `${skill.half_life_months}mo` : "—", color: "var(--ink-2)" },
        ].map(m => (
          <div key={m.label} style={{
            padding: "12px", borderRadius: 12, background: "var(--surface-2)",
            border: "1px solid var(--border)",
          }}>
            <div style={{ fontSize: 10, color: "var(--ink-4)", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 4 }}>
              {m.label}
            </div>
            <div style={{ fontSize: 16, fontWeight: 700, fontFamily: "JetBrains Mono", color: m.color }}>
              {m.value}
            </div>
          </div>
        ))}
      </div>

      {/* Trajectory */}
      {skill.trajectory && (
        <div style={{ marginBottom: 16, padding: "10px 14px", borderRadius: 10, background: "var(--surface-2)", border: "1px solid var(--border)" }}>
          <div style={{ fontSize: 10, color: "var(--ink-4)", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 4 }}>Trajectory</div>
          <div style={{ fontSize: 13, color: "var(--ink-1)", fontWeight: 600 }}>{skill.trajectory}</div>
        </div>
      )}

      {/* Bridge */}
      {skill.bridge_recommendation && (
        <div style={{ marginBottom: 16, padding: "12px 14px", borderRadius: 10, background: "rgba(74,144,226,0.06)", border: "1px solid rgba(74,144,226,0.15)" }}>
          <div style={{ fontSize: 10, color: "var(--ap-blue)", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 6 }}>Bridge Strategy</div>
          <div style={{ fontSize: 12, color: "var(--ink-2)", lineHeight: 1.6 }}>{skill.bridge_recommendation}</div>
        </div>
      )}

      {/* Co-occurrences */}
      {skill.co_occurrences?.length > 0 && (
        <div>
          <div style={{ fontSize: 10, color: "var(--ink-4)", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>Co-occurs with</div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {skill.co_occurrences.slice(0, 8).map(c => (
              <span key={c.skill} style={{
                padding: "4px 10px", borderRadius: 999, fontSize: 11,
                background: "var(--surface-2)", border: "1px solid var(--border)",
                color: "var(--ink-2)",
              }}>{c.skill}</span>
            ))}
          </div>
        </div>
      )}
    </motion.div>
  )
}

// ─── Skill card ───────────────────────────────────────────────────────────────
function SkillCard({ skill, onClick, selected }: { skill: SkillResult; onClick: () => void; selected: boolean }) {
  const color = zoneColor(skill.quadrant || "commoditized")
  return (
    <motion.div
      onClick={onClick}
      whileHover={{ y: -2 }}
      whileTap={{ scale: 0.98 }}
      style={{
        padding: "16px", borderRadius: 14, cursor: "pointer",
        background: selected ? `${color}0a` : "var(--surface-1)",
        border: `1px solid ${selected ? `${color}40` : "var(--border)"}`,
        boxShadow: selected ? `0 0 0 1px ${color}20, 0 4px 20px rgba(0,0,0,0.3)` : "var(--shadow-card)",
        transition: "all 0.18s ease",
      }}
    >
      {/* Top row */}
      <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", marginBottom: 10 }}>
        <div style={{ fontSize: 13, fontWeight: 600, color: "var(--ink-1)", lineHeight: 1.3 }}>
          {skill.canonical_name}
        </div>
        <div style={{ width: 10, height: 10, borderRadius: "50%", background: color, flexShrink: 0, marginTop: 2, boxShadow: `0 0 6px ${color}60` }} />
      </div>

      {/* Frequency bar */}
      <div style={{ marginBottom: 10 }}>
        <FreqBar pct={skill.frequency_pct} color={color} />
      </div>

      {/* Bottom row */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        {skill.quadrant && (
          <span style={{ fontSize: 10, color, fontWeight: 600, textTransform: "capitalize" }}>
            {skill.quadrant.replace(/_/g, " ")}
          </span>
        )}
        {skill.urgency_score != null && (
          <span style={{
            fontSize: 10, fontFamily: "JetBrains Mono", fontWeight: 600,
            color: urgencyColor(skill.urgency_score), marginLeft: "auto",
          }}>
            U:{skill.urgency_score.toFixed(1)}
          </span>
        )}
      </div>
    </motion.div>
  )
}

// ─── Job card ─────────────────────────────────────────────────────────────────
function JobListCard({ job }: { job: JobCard }) {
  const matchColor = (job.match_score || 0) >= 70 ? "var(--ap-green)"
    : (job.match_score || 0) >= 40 ? "var(--ap-blue)" : "var(--ink-3)"

  return (
    <motion.div
      whileHover={{ y: -1 }}
      style={{
        padding: "16px 20px", borderRadius: 14,
        background: "var(--surface-1)", border: "1px solid var(--border)",
        boxShadow: "0 0 0 1px rgba(255,255,255,0.04), 0 4px 16px rgba(0,0,0,0.35)",
        transition: "all 0.18s ease",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16 }}>
        {/* Left: company avatar + title */}
        <div style={{ display: "flex", alignItems: "flex-start", gap: 12, flex: 1, minWidth: 0 }}>
          <div style={{
            width: 38, height: 38, borderRadius: 10, flexShrink: 0,
            background: `hsl(${job.company.charCodeAt(0) * 7 % 360}, 40%, 18%)`,
            border: "1px solid rgba(255,255,255,0.08)",
            display: "flex", alignItems: "center", justifyContent: "center",
            fontSize: 14, fontWeight: 700, color: "var(--ink-2)",
          }}>
            {job.company.charAt(0)}
          </div>
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--ink-1)", marginBottom: 2, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {job.title}
            </div>
            <div style={{ fontSize: 12, color: "var(--ink-3)" }}>
              {job.company}{job.location ? ` · ${job.location}` : ""}
              {job.seniority && <span style={{ marginLeft: 6, color: "var(--ink-4)" }}>· {job.seniority}</span>}
            </div>
          </div>
        </div>

        {/* Right: match score + salary */}
        <div style={{ textAlign: "right", flexShrink: 0 }}>
          {job.match_score != null && (
            <div style={{ fontSize: 15, fontWeight: 700, fontFamily: "JetBrains Mono", color: matchColor, marginBottom: 2 }}>
              {job.match_score.toFixed(0)}%
            </div>
          )}
          {job.salary_min && (
            <div style={{ fontSize: 11, color: "var(--ink-3)", fontFamily: "JetBrains Mono" }}>
              ${Math.round(job.salary_min / 1000)}k–${Math.round((job.salary_max || 0) / 1000)}k
            </div>
          )}
        </div>
      </div>

      {/* Skills */}
      {((job.matched_skills?.length ?? 0) > 0 || (job.missing_skills?.length ?? 0) > 0) && (
        <div style={{ marginTop: 12, display: "flex", flexWrap: "wrap", gap: 5 }}>
          {job.matched_skills?.slice(0, 5).map(s => (
            <span key={s} style={{
              padding: "2px 8px", borderRadius: 999, fontSize: 10, fontWeight: 500,
              background: "rgba(52,199,89,0.08)", color: "var(--ap-green)", border: "1px solid rgba(52,199,89,0.2)",
            }}>{s}</span>
          ))}
          {job.missing_skills?.slice(0, 2).map(s => (
            <span key={s} style={{
              padding: "2px 8px", borderRadius: 999, fontSize: 10, fontWeight: 500,
              background: "rgba(255,59,48,0.06)", color: "#ff6b60", border: "1px solid rgba(255,59,48,0.15)",
            }}>−{s}</span>
          ))}
        </div>
      )}

      {/* Footer */}
      <div style={{ marginTop: 12, display: "flex", alignItems: "center", gap: 12 }}>
        {job.source && <span style={{ fontSize: 10, color: "var(--ink-4)", textTransform: "capitalize" }}>{job.source}</span>}
        {job.posted_at && (
          <span style={{ fontSize: 10, color: "var(--ink-4)" }}>
            {new Date(job.posted_at).toLocaleDateString()}
          </span>
        )}
        {job.apply_url && (
          <a href={job.apply_url} target="_blank" rel="noopener noreferrer"
            style={{ marginLeft: "auto", fontSize: 11, color: "var(--ap-blue)", fontWeight: 600, textDecoration: "none" }}
            onClick={e => e.stopPropagation()}
          >
            Apply →
          </a>
        )}
      </div>
    </motion.div>
  )
}

// ─── Main page ────────────────────────────────────────────────────────────────
export default function Results() {
  const [scanId, setScanId] = useState<number | null>(null)
  const [skills, setSkills] = useState<SkillResult[]>([])
  const [jobs, setJobs] = useState<JobCard[]>([])
  const [tab, setTab] = useState<"skills" | "jobs">("skills")
  const [loading, setLoading] = useState(true)
  const [page, setPage] = useState(1)
  const [totalJobs, setTotalJobs] = useState(0)
  const [seniorityFilter, setSeniorityFilter] = useState("")
  const [sortBy, setSortBy] = useState("recency")
  const [selectedSkill, setSelectedSkill] = useState<SkillResult | null>(null)
  const PAGE_SIZE = 20

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const pid = params.get("scan")
    if (pid) { setScanId(parseInt(pid)); return }
    client.get("/history/scans?limit=5").then(r => {
      const done = (r.data as any[]).find(s => s.status === "completed")
      if (done) setScanId(done.id)
    }).catch(() => setScanId(null))
  }, [])

  const buildJobsUrl = useCallback((p: number, seniority = seniorityFilter, sort = sortBy) => {
    const params = new URLSearchParams({ page: String(p), page_size: String(PAGE_SIZE), sort_by: sort })
    if (seniority) params.set("seniority", seniority)
    return `/results/${scanId}/jobs?${params}`
  }, [scanId, seniorityFilter, sortBy])

  useEffect(() => {
    if (!scanId) return
    setLoading(true)
    Promise.all([
      client.get(`/results/${scanId}/frequency`),
      client.get(buildJobsUrl(1)),
    ]).then(([freqRes, jobsRes]) => {
      setSkills(freqRes.data)
      setJobs(jobsRes.data.jobs || [])
      setTotalJobs(jobsRes.data.total || 0)
    }).catch(() => {}).finally(() => setLoading(false))
  }, [scanId])

  const loadPage = async (p: number, seniority = seniorityFilter, sort = sortBy) => {
    if (!scanId) return
    const r = await client.get(buildJobsUrl(p, seniority, sort))
    setJobs(r.data.jobs || [])
    setTotalJobs(r.data.total || 0)
    setPage(p)
  }

  const qCounts = skills.reduce((acc, s) => {
    if (s.quadrant) acc[s.quadrant] = (acc[s.quadrant] || 0) + 1
    return acc
  }, {} as Record<string, number>)

  return (
    <div>
      <SectionHeader
        title="Scan Results"
        subtitle={scanId ? `Scan #${scanId}` : "Loading…"}
        action={
          scanId ? (
            <div style={{ display: "flex", gap: 8 }}>
              <a href={`/gaps?scan=${scanId}`} className="btn-secondary" style={{ textDecoration: "none", fontSize: 12 }}>Gap Analysis</a>
              <a href={`/displacement?scan=${scanId}`} className="btn-secondary" style={{ textDecoration: "none", fontSize: 12 }}>Displacement</a>
            </div>
          ) : undefined
        }
      />

      {/* Quadrant summary row */}
      {!loading && skills.length > 0 && (
        <motion.div
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 10, marginBottom: 24 }}
        >
          {["future_proof", "leverage", "endangered", "commoditized"].map(q => {
            const color = zoneColor(q)
            const count = qCounts[q] || 0
            return (
              <div key={q} style={{
                padding: "14px 16px", borderRadius: 12,
                background: `${color}08`, border: `1px solid ${color}25`,
                cursor: "pointer",
              }} onClick={() => { setTab("skills") }}>
                <div style={{ fontSize: 20, fontWeight: 800, fontFamily: "JetBrains Mono", color, marginBottom: 2 }}>{count}</div>
                <div style={{ fontSize: 11, color: "var(--ink-3)", textTransform: "capitalize" }}>{q.replace(/_/g, " ")}</div>
              </div>
            )
          })}
        </motion.div>
      )}

      {/* Tab control */}
      <div style={{ marginBottom: 20 }}>
        <SegControl
          tabs={[
            { id: "skills" as const, label: "Skills", count: skills.length },
            { id: "jobs" as const, label: "Jobs", count: totalJobs },
          ]}
          active={tab}
          onChange={setTab}
        />
      </div>

      {/* Skills tab */}
      {tab === "skills" && (
        <div style={{ position: "relative" }}>
          {loading ? (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 12 }}>
              {Array.from({ length: 9 }).map((_, i) => <SkeletonCard key={i} lines={3} />)}
            </div>
          ) : skills.length === 0 ? (
            <EmptyState icon="◎" title="No skills yet" body="Run a scan to extract skills from job postings." />
          ) : (
            <motion.div
              style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 12 }}
              initial="hidden"
              animate="visible"
              variants={{ visible: { transition: { staggerChildren: 0.04 } } }}
            >
              {skills.map(s => (
                <motion.div
                  key={s.canonical_name}
                  variants={{ hidden: { opacity: 0, y: 12 }, visible: { opacity: 1, y: 0, transition: { duration: 0.2 } } }}
                >
                  <SkillCard
                    skill={s}
                    selected={selectedSkill?.canonical_name === s.canonical_name}
                    onClick={() => setSelectedSkill(prev => prev?.canonical_name === s.canonical_name ? null : s)}
                  />
                </motion.div>
              ))}
            </motion.div>
          )}

          {/* Skill drawer */}
          <AnimatePresence>
            {selectedSkill && (
              <SkillDrawer skill={selectedSkill} onClose={() => setSelectedSkill(null)} />
            )}
          </AnimatePresence>
        </div>
      )}

      {/* Jobs tab */}
      {tab === "jobs" && (
        <div>
          {/* Filter bar */}
          <div style={{ display: "flex", gap: 10, marginBottom: 16, alignItems: "center" }}>
            <select value={seniorityFilter}
              onChange={e => { setSeniorityFilter(e.target.value); loadPage(1, e.target.value, sortBy) }}
              style={{
                background: "var(--surface-2)", border: "1px solid var(--border)", borderRadius: 8,
                padding: "6px 10px", color: "var(--ink-2)", fontSize: 12, cursor: "pointer",
              }}
            >
              <option value="">All seniority</option>
              {["entry", "mid", "senior", "lead", "principal"].map(s => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
            <select value={sortBy}
              onChange={e => { setSortBy(e.target.value); loadPage(1, seniorityFilter, e.target.value) }}
              style={{
                background: "var(--surface-2)", border: "1px solid var(--border)", borderRadius: 8,
                padding: "6px 10px", color: "var(--ink-2)", fontSize: 12, cursor: "pointer",
              }}
            >
              <option value="recency">Sort: Recent</option>
              <option value="match">Sort: Match</option>
              <option value="salary">Sort: Salary</option>
            </select>
            <div style={{ marginLeft: "auto", fontSize: 12, color: "var(--ink-3)" }}>{totalJobs} jobs</div>
          </div>

          {loading ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {Array.from({ length: 6 }).map((_, i) => <SkeletonCard key={i} lines={4} />)}
            </div>
          ) : jobs.length === 0 ? (
            <EmptyState icon="📋" title="No jobs yet" body="Run a scan to find matching job listings." />
          ) : (
            <motion.div
              style={{ display: "flex", flexDirection: "column", gap: 10 }}
              initial="hidden"
              animate="visible"
              variants={{ visible: { transition: { staggerChildren: 0.035 } } }}
            >
              {jobs.map((j, i) => (
                <motion.div
                  key={i}
                  variants={{ hidden: { opacity: 0, y: 10 }, visible: { opacity: 1, y: 0, transition: { duration: 0.2 } } }}
                >
                  <JobListCard job={j} />
                </motion.div>
              ))}
            </motion.div>
          )}

          {totalJobs > PAGE_SIZE && (
            <div style={{ display: "flex", gap: 8, marginTop: 24, justifyContent: "center" }}>
              <button className="btn-secondary" onClick={() => loadPage(page - 1)} disabled={page === 1} style={{ fontSize: 12 }}>← Prev</button>
              <span style={{ padding: "8px 14px", fontSize: 12, color: "var(--ink-3)" }}>
                {page} / {Math.ceil(totalJobs / PAGE_SIZE)}
              </span>
              <button className="btn-secondary" onClick={() => loadPage(page + 1)} disabled={page >= Math.ceil(totalJobs / PAGE_SIZE)} style={{ fontSize: 12 }}>Next →</button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
