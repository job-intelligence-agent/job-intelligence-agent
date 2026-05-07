import { useState, useRef, DragEvent, ChangeEvent } from "react"
import { useNavigate } from "react-router-dom"
import { motion, AnimatePresence } from "framer-motion"
import client from "../api/client"
import { Card, SectionHeader, AnimBar, zoneColor } from "../components/ui"

interface ResumeProfile {
  title?: string
  skills: string[]
  years_experience?: number
  education?: string
  companies: string[]
  certifications: string[]
}

interface Suggestion {
  role: string
  rationale: string
  confidence: "high" | "medium"
}

// ─── Step indicator ───────────────────────────────────────────────────────────
function Steps({ current }: { current: number }) {
  const steps = ["Upload", "Review", "Target", "Launch"]
  return (
    <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 0, marginBottom: 56 }}>
      {steps.map((s, i) => {
        const state = i < current ? "done" : i === current ? "active" : "idle"
        return (
          <div key={s} style={{ display: "flex", alignItems: "center" }}>
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 10 }}>
              <motion.div
                animate={state === "active" ? { scale: [1, 1.08, 1], boxShadow: ["0 0 0px rgba(74,144,226,0)", "0 0 20px rgba(74,144,226,0.4)", "0 0 0px rgba(74,144,226,0)"] } : {}}
                transition={{ repeat: Infinity, duration: 2 }}
                style={{
                  width: 52, height: 52, borderRadius: "50%", fontSize: 18, fontWeight: 700,
                  display: "flex", alignItems: "center", justifyContent: "center",
                  background: state === "done" ? "var(--ap-green)" : state === "active" ? "var(--ap-blue)" : "var(--surface-2)",
                  color: state === "idle" ? "var(--ink-4)" : "#fff",
                  border: `2px solid ${state === "active" ? "rgba(74,144,226,0.5)" : state === "done" ? "transparent" : "var(--border)"}`,
                  transition: "all 0.3s ease",
                }}
              >
                {state === "done" ? "✓" : i + 1}
              </motion.div>
              <span style={{
                fontSize: 11, fontWeight: 700,
                color: state === "active" ? "var(--ap-blue)" : state === "done" ? "var(--ap-green)" : "var(--ink-4)",
                textTransform: "uppercase", letterSpacing: "0.12em",
              }}>{s}</span>
            </div>
            {i < steps.length - 1 && (
              <div style={{
                width: 120, height: 2, margin: "0 8px",
                background: i < current ? "var(--ap-green)" : "var(--border)",
                marginBottom: 26, borderRadius: 2, transition: "background 0.4s ease",
              }} />
            )}
          </div>
        )
      })}
    </div>
  )
}

// ─── Drop zone ────────────────────────────────────────────────────────────────
function DropZone({ onFile, uploading }: { onFile: (f: File) => void; uploading: boolean }) {
  const [dragging, setDragging] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault(); setDragging(false)
    const file = e.dataTransfer.files?.[0]
    if (file) onFile(file)
  }

  return (
    <motion.div
      onClick={() => !uploading && inputRef.current?.click()}
      onDragOver={e => { e.preventDefault(); setDragging(true) }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
      animate={{
        borderColor: dragging ? "rgba(74,144,226,0.7)" : "rgba(255,255,255,0.08)",
        background: dragging ? "rgba(74,144,226,0.06)" : "var(--surface-1)",
      }}
      style={{
        border: "2px dashed rgba(255,255,255,0.08)", borderRadius: 28,
        padding: "100px 60px", textAlign: "center", cursor: "pointer",
        transition: "background 0.2s ease",
        boxShadow: dragging ? "0 0 60px rgba(74,144,226,0.12), inset 0 0 60px rgba(74,144,226,0.04)" : "none",
      }}
      whileHover={{ borderColor: "rgba(255,255,255,0.18)" }}
    >
      <input
        ref={inputRef} type="file" accept=".pdf,.doc,.docx" className="hidden"
        onChange={(e: ChangeEvent<HTMLInputElement>) => { const f = e.target.files?.[0]; if (f) onFile(f) }}
      />

      {uploading ? (
        <div>
          <motion.div
            animate={{ rotate: 360 }}
            transition={{ repeat: Infinity, duration: 1.5, ease: "linear" }}
            style={{ width: 56, height: 56, borderRadius: "50%", margin: "0 auto 28px",
              border: "3px solid rgba(255,255,255,0.06)", borderTopColor: "var(--ap-blue)" }}
          />
          <div style={{ fontSize: 20, fontWeight: 700, color: "var(--ink-1)", marginBottom: 10 }}>Parsing resume…</div>
          <div style={{ fontSize: 14, color: "var(--ink-3)" }}>Extracting text · Stripping PII · AI analysis</div>
          <div style={{ marginTop: 28, maxWidth: 320, margin: "28px auto 0" }}>
            <AnimBar pct={100} color="var(--ap-blue)" height={3} />
          </div>
        </div>
      ) : (
        <div>
          <div style={{
            width: 88, height: 88, borderRadius: 24, margin: "0 auto 28px",
            background: "var(--surface-2)", display: "flex", alignItems: "center", justifyContent: "center",
            boxShadow: "0 0 0 1px rgba(255,255,255,0.08), 0 8px 32px rgba(0,0,0,0.3)",
            fontSize: 38,
          }}>📄</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: "var(--ink-1)", marginBottom: 10, letterSpacing: "-0.3px" }}>
            Drop your resume here
          </div>
          <div style={{ fontSize: 14, color: "var(--ink-3)", marginBottom: 28 }}>
            PDF or DOCX · Max 10 MB · PII stripped before AI processing
          </div>
          <button className="btn-primary" style={{ fontSize: 14, padding: "12px 28px" }}>Browse files</button>
        </div>
      )}
    </motion.div>
  )
}

// ─── Profile card ─────────────────────────────────────────────────────────────
function ProfileCard({ profile, onReset }: { profile: ResumeProfile; onReset: () => void }) {
  const skillColors = ["var(--ap-blue)", "var(--ap-green)", "var(--ap-purple)", "var(--ap-teal)", "var(--ap-orange)"]

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, ease: "easeOut" }}
    >
      <Card className="p-6">
        {/* Header */}
        <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", marginBottom: 24 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <div style={{
              width: 48, height: 48, borderRadius: 14,
              background: "linear-gradient(135deg, var(--ap-blue), var(--ap-purple))",
              display: "flex", alignItems: "center", justifyContent: "center",
              fontSize: 20, color: "#fff", fontWeight: 700, flexShrink: 0,
              boxShadow: "0 4px 16px rgba(74,144,226,0.35)",
            }}>
              {profile.title?.charAt(0) || "?"}
            </div>
            <div>
              <div style={{ fontSize: 16, fontWeight: 700, color: "var(--ink-1)", marginBottom: 2 }}>
                {profile.title || "Professional"}
              </div>
              <div style={{ display: "flex", gap: 12, fontSize: 12, color: "var(--ink-3)" }}>
                {profile.years_experience != null && (
                  <span>{profile.years_experience}y experience</span>
                )}
                {profile.education && <span>· {profile.education}</span>}
              </div>
            </div>
          </div>
          <button className="btn-ghost" onClick={onReset} style={{ fontSize: 12 }}>
            ↺ Re-upload
          </button>
        </div>

        {/* Certifications */}
        {profile.certifications?.length > 0 && (
          <div style={{ marginBottom: 18 }}>
            <div style={{ fontSize: 10, fontWeight: 700, color: "var(--ink-4)", textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>
              Certifications
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {profile.certifications.map(c => (
                <span key={c} style={{
                  padding: "4px 10px", borderRadius: 999, fontSize: 11, fontWeight: 500,
                  background: "rgba(191,90,242,0.10)", color: "var(--ap-purple)",
                  border: "1px solid rgba(191,90,242,0.2)",
                }}>{c}</span>
              ))}
            </div>
          </div>
        )}

        {/* Skills */}
        {profile.skills.length > 0 && (
          <div style={{ marginBottom: 18 }}>
            <div style={{ fontSize: 10, fontWeight: 700, color: "var(--ink-4)", textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>
              Skills detected ({profile.skills.length})
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {profile.skills.map((s, i) => (
                <motion.span
                  key={s}
                  initial={{ opacity: 0, scale: 0.8 }}
                  animate={{ opacity: 1, scale: 1 }}
                  transition={{ delay: i * 0.04, duration: 0.2 }}
                  style={{
                    padding: "4px 10px", borderRadius: 999, fontSize: 11, fontWeight: 500,
                    background: `${skillColors[i % skillColors.length]}18`,
                    color: skillColors[i % skillColors.length],
                    border: `1px solid ${skillColors[i % skillColors.length]}30`,
                  }}
                >
                  {s}
                </motion.span>
              ))}
            </div>
          </div>
        )}

        {/* Companies */}
        {profile.companies.length > 0 && (
          <div style={{ borderTop: "1px solid var(--border)", paddingTop: 14, marginTop: 4 }}>
            <div style={{ fontSize: 10, fontWeight: 700, color: "var(--ink-4)", textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 6 }}>
              Companies
            </div>
            <div style={{ fontSize: 12, color: "var(--ink-2)" }}>
              {profile.companies.join(" · ")}
            </div>
          </div>
        )}
      </Card>
    </motion.div>
  )
}

// ─── Role target panel ────────────────────────────────────────────────────────
function RolePanel({ resumeTitle, onConfirm }: {
  resumeTitle: string
  onConfirm: (r: string, src: string) => void
}) {
  const [selected, setSelected] = useState<"A" | "B" | "C" | null>(null)
  const [custom, setCustom] = useState("")
  const [suggestions, setSuggestions] = useState<Suggestion[] | null>(null)
  const [loadingSug, setLoadingSug] = useState(false)
  const [picked, setPicked] = useState<string | null>(null)

  const selectOpt = async (opt: "A" | "B" | "C") => {
    setSelected(opt)
    if (opt === "C" && !suggestions) {
      setLoadingSug(true)
      try {
        const r = await client.get("/resume/role-suggestions")
        setSuggestions(r.data.suggestions)
      } catch { setSuggestions([]) }
      finally { setLoadingSug(false) }
    }
  }

  const canConfirm = selected === "A" || (selected === "B" && custom.trim()) || (selected === "C" && picked)

  const confirm = () => {
    if (selected === "A") onConfirm(resumeTitle, "current_background")
    else if (selected === "B") onConfirm(custom.trim(), "user_specified")
    else if (selected === "C" && picked) onConfirm(picked, "agent_suggested")
  }

  const opts = [
    {
      id: "A" as const,
      title: "Search based on my background",
      sub: `Uses your title: "${resumeTitle}"`,
      icon: "🎯",
    },
    {
      id: "B" as const,
      title: "I'm targeting a specific role",
      sub: "Type any role title — gap analysis will compare against your resume",
      icon: "✍️",
    },
    {
      id: "C" as const,
      title: "Suggest roles I'm qualified for",
      sub: "Agent infers the 3 best roles from your profile",
      icon: "✨",
    },
  ]

  return (
    <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.15 }}>
      <Card className="p-6 mt-5">
        <div style={{ marginBottom: 20 }}>
          <div style={{ fontSize: 16, fontWeight: 700, color: "var(--ink-1)", marginBottom: 4 }}>
            What role are you targeting?
          </div>
          <div style={{ fontSize: 12, color: "var(--ink-3)" }}>
            This shapes what the agent searches for across all job boards.
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {opts.map(opt => (
            <motion.div
              key={opt.id}
              onClick={() => selectOpt(opt.id)}
              whileHover={{ scale: 1.005 }}
              whileTap={{ scale: 0.998 }}
              style={{
                border: `1px solid ${selected === opt.id ? "rgba(74,144,226,0.45)" : "var(--border)"}`,
                borderRadius: 14, padding: "14px 16px", cursor: "pointer",
                background: selected === opt.id ? "rgba(74,144,226,0.07)" : "var(--surface-2)",
                transition: "all 0.15s ease",
                boxShadow: selected === opt.id ? "0 0 0 1px rgba(74,144,226,0.2), 0 0 20px rgba(74,144,226,0.08)" : "none",
              }}
            >
              <div style={{ display: "flex", alignItems: "flex-start", gap: 12 }}>
                <div style={{
                  width: 32, height: 32, borderRadius: 10, flexShrink: 0,
                  background: selected === opt.id ? "rgba(74,144,226,0.15)" : "var(--surface-3)",
                  display: "flex", alignItems: "center", justifyContent: "center", fontSize: 16,
                }}>{opt.icon}</div>
                <div style={{ flex: 1 }}>
                  <div style={{ fontSize: 13, fontWeight: 600, color: "var(--ink-1)", marginBottom: 2 }}>{opt.title}</div>
                  <div style={{ fontSize: 11, color: "var(--ink-3)" }}>{opt.sub}</div>
                  {opt.id === "B" && selected === "B" && (
                    <input
                      autoFocus className="inp" style={{ marginTop: 10 }}
                      value={custom} onChange={e => setCustom(e.target.value)}
                      onClick={e => e.stopPropagation()}
                      placeholder="e.g. Red Team Lead, Security Architect, DevSecOps…"
                    />
                  )}
                  {opt.id === "C" && selected === "C" && (
                    <div style={{ marginTop: 10 }} onClick={e => e.stopPropagation()}>
                      {loadingSug && (
                        <div style={{ fontSize: 12, color: "var(--ap-blue)", display: "flex", alignItems: "center", gap: 8 }}>
                          <motion.div animate={{ rotate: 360 }} transition={{ repeat: Infinity, duration: 1, ease: "linear" }}
                            style={{ width: 12, height: 12, border: "2px solid rgba(74,144,226,0.3)", borderTopColor: "var(--ap-blue)", borderRadius: "50%" }} />
                          Analysing your profile…
                        </div>
                      )}
                      {suggestions && suggestions.map(s => (
                        <motion.div
                          key={s.role}
                          initial={{ opacity: 0, x: -8 }}
                          animate={{ opacity: 1, x: 0 }}
                          onClick={() => setPicked(s.role)}
                          style={{
                            border: `1px solid ${picked === s.role ? "rgba(74,144,226,0.4)" : "var(--border)"}`,
                            borderRadius: 10, padding: "10px 12px", marginTop: 6, cursor: "pointer",
                            background: picked === s.role ? "rgba(74,144,226,0.08)" : "var(--surface-1)",
                            transition: "all 0.15s ease",
                          }}
                        >
                          <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 2 }}>
                            <span style={{ fontSize: 12, fontWeight: 600, color: "var(--ink-1)" }}>{s.role}</span>
                            <span style={{
                              fontSize: 10, padding: "2px 7px", borderRadius: 999,
                              background: s.confidence === "high" ? "rgba(52,199,89,0.12)" : "rgba(255,159,10,0.12)",
                              color: s.confidence === "high" ? "var(--ap-green)" : "var(--ap-orange)",
                            }}>{s.confidence} fit</span>
                          </div>
                          <div style={{ fontSize: 11, color: "var(--ink-3)" }}>{s.rationale}</div>
                        </motion.div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </motion.div>
          ))}
        </div>

        <motion.button
          className="btn-primary"
          onClick={confirm}
          disabled={!canConfirm}
          style={{ marginTop: 20, width: "100%", justifyContent: "center", fontSize: 14, padding: "12px 0" }}
          whileTap={canConfirm ? { scale: 0.98 } : undefined}
        >
          Continue to Scan →
        </motion.button>
      </Card>
    </motion.div>
  )
}

// ─── Launch card ──────────────────────────────────────────────────────────────
function LaunchCard({ role, profile, onGo }: { role: string; profile: ResumeProfile; onGo: () => void }) {
  return (
    <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}>
      <div className="card p-7 text-center" style={{ background: "var(--surface-2)" }}>
        <div style={{ fontSize: 40, marginBottom: 16 }}>🚀</div>
        <div style={{ fontSize: 20, fontWeight: 700, color: "var(--ink-1)", marginBottom: 8 }}>
          Ready to scan
        </div>
        <div style={{ fontSize: 13, color: "var(--ink-3)", marginBottom: 6 }}>
          Targeting <span style={{ color: "var(--ink-1)", fontWeight: 600 }}>"{role}"</span>
        </div>
        <div style={{ fontSize: 12, color: "var(--ink-4)", marginBottom: 28 }}>
          {profile.skills.length} skills detected · {profile.companies.length} companies
        </div>
        <button className="btn-primary" onClick={onGo} style={{ fontSize: 14, padding: "12px 32px" }}>
          Go to Scan →
        </button>
      </div>
    </motion.div>
  )
}

// ─── Main page ────────────────────────────────────────────────────────────────
export default function Upload() {
  const navigate = useNavigate()
  const [step, setStep] = useState(0)
  const [uploading, setUploading] = useState(false)
  const [profile, setProfile] = useState<ResumeProfile | null>(null)
  const [role, setRole] = useState("")
  const [error, setError] = useState<string | null>(null)

  const handleFile = async (file: File) => {
    setError(null); setUploading(true)
    try {
      const form = new FormData()
      form.append("file", file)
      const res = await client.post("/resume/upload", form, {
        headers: { "Content-Type": "multipart/form-data" }, timeout: 60000,
      })
      setProfile(res.data.profile)
      setStep(1)
    } catch (e: any) {
      setError(e?.response?.data?.detail || e?.message || "Upload failed")
    } finally {
      setUploading(false)
    }
  }

  const handleRoleConfirm = (r: string, src: string) => {
    localStorage.setItem("jia_role_target", r)
    localStorage.setItem("jia_role_target_source", src)
    setRole(r)
    setStep(3)
  }

  const goToScan = () => navigate("/scan")

  return (
    <div style={{ maxWidth: 860, margin: "0 auto", width: "100%" }}>
      <div style={{ textAlign: "center", marginBottom: 48 }}>
        <h1 style={{ fontSize: 40, fontWeight: 800, color: "var(--ink-1)", letterSpacing: "-1px", marginBottom: 10 }}>
          Upload Resume
        </h1>
        <p style={{ fontSize: 15, color: "var(--ink-3)" }}>PII is stripped before any AI processing. Your data stays local.</p>
      </div>

      <Steps current={step} />


      <AnimatePresence mode="wait">
        {step === 0 && (
          <motion.div key="drop" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
            <DropZone onFile={handleFile} uploading={uploading} />
            {error && (
              <motion.div
                initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                style={{
                  marginTop: 14, padding: "12px 16px", borderRadius: 12,
                  background: "rgba(255,59,48,0.08)", border: "1px solid rgba(255,59,48,0.25)",
                  color: "var(--ap-red)", fontSize: 13,
                }}
              >
                {error}
              </motion.div>
            )}
          </motion.div>
        )}

        {step >= 1 && profile && step < 3 && (
          <motion.div key="profile" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
            <ProfileCard profile={profile} onReset={() => { setProfile(null); setStep(0) }} />
            {step === 1 && (
              <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 16 }}>
                <button className="btn-primary" onClick={() => setStep(2)}>
                  Looks good → Set target role
                </button>
              </div>
            )}
            {step === 2 && (
              <RolePanel
                resumeTitle={profile.title || "current role"}
                onConfirm={handleRoleConfirm}
              />
            )}
          </motion.div>
        )}

        {step === 3 && profile && (
          <motion.div key="launch" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
            <LaunchCard role={role} profile={profile} onGo={goToScan} />
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
