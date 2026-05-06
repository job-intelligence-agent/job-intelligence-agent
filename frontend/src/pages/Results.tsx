import { useState, useEffect } from "react";
import client from "../api/client";

interface SkillResult {
  canonical_name: string;
  frequency_pct: number;
  hard_req_pct: number;
  nice_to_have_pct: number;
  job_count: number;
  irreplaceability_score?: number;
  quadrant?: string;
}

interface JobCard {
  id?: number;
  title: string;
  company: string;
  location?: string;
  seniority?: string;
  salary_min?: number;
  salary_max?: number;
  salary_currency?: string;
  apply_url?: string;
  posted_at?: string;
  source?: string;
  match_score?: number;
  matched_skills: string[];
}

const QUADRANT_COLORS: Record<string, string> = {
  future_proof: "text-green-400",
  leverage: "text-blue-400",
  endangered: "text-red-400",
  commoditized: "text-gray-400",
};

export default function Results() {
  const [scanId, setScanId] = useState<number | null>(null);
  const [skills, setSkills] = useState<SkillResult[]>([]);
  const [jobs, setJobs] = useState<JobCard[]>([]);
  const [tab, setTab] = useState<"skills" | "jobs">("skills");
  const [loading, setLoading] = useState(false);
  const [page, setPage] = useState(1);
  const [totalJobs, setTotalJobs] = useState(0);
  const PAGE_SIZE = 20;

  // Try to load latest scan ID from URL params or default to 1
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const id = parseInt(params.get("scan") || "1");
    setScanId(id);
  }, []);

  useEffect(() => {
    if (!scanId) return;
    setLoading(true);
    Promise.all([
      client.get(`/results/${scanId}/frequency`),
      client.get(`/results/${scanId}/jobs?page=1&page_size=${PAGE_SIZE}`),
    ])
      .then(([freqRes, jobsRes]) => {
        setSkills(freqRes.data);
        setJobs(jobsRes.data.jobs || []);
        setTotalJobs(jobsRes.data.total || 0);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [scanId]);

  const loadPage = async (p: number) => {
    if (!scanId) return;
    const r = await client.get(`/results/${scanId}/jobs?page=${p}&page_size=${PAGE_SIZE}`);
    setJobs(r.data.jobs || []);
    setPage(p);
  };

  if (loading) return <div className="text-gray-400 animate-pulse">Loading results…</div>;

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Scan Results</h1>
        {scanId && <span className="text-gray-500 text-sm">Scan #{scanId}</span>}
      </div>

      {/* Tab switcher */}
      <div className="flex gap-2 mb-6 border-b border-gray-800 pb-2">
        {(["skills", "jobs"] as const).map(t => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-4 py-1.5 rounded-t text-sm font-medium transition-colors ${
              tab === t ? "text-white border-b-2 border-blue-500" : "text-gray-500 hover:text-gray-300"
            }`}
          >
            {t === "skills" ? `Skills (${skills.length})` : `Jobs (${totalJobs})`}
          </button>
        ))}
      </div>

      {tab === "skills" && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-gray-500 text-xs uppercase tracking-wide border-b border-gray-800">
                <th className="text-left py-2 pr-4">Skill</th>
                <th className="text-right py-2 pr-4">Frequency</th>
                <th className="text-right py-2 pr-4">Hard Req</th>
                <th className="text-right py-2 pr-4">Irrepl.</th>
                <th className="text-left py-2">Quadrant</th>
              </tr>
            </thead>
            <tbody>
              {skills.map((s) => (
                <tr key={s.canonical_name} className="border-b border-gray-900 hover:bg-gray-900/50">
                  <td className="py-2 pr-4 font-medium text-gray-100">{s.canonical_name}</td>
                  <td className="py-2 pr-4 text-right">
                    <div className="flex items-center justify-end gap-2">
                      <div className="w-24 bg-gray-800 rounded-full h-1.5">
                        <div className="bg-blue-500 h-1.5 rounded-full" style={{ width: `${s.frequency_pct}%` }} />
                      </div>
                      <span className="text-gray-300 font-mono w-12 text-right">{s.frequency_pct.toFixed(1)}%</span>
                    </div>
                  </td>
                  <td className="py-2 pr-4 text-right text-gray-400 font-mono">{s.hard_req_pct.toFixed(1)}%</td>
                  <td className="py-2 pr-4 text-right text-gray-300 font-mono">
                    {s.irreplaceability_score != null ? s.irreplaceability_score.toFixed(0) : "—"}
                  </td>
                  <td className="py-2">
                    {s.quadrant && (
                      <span className={`text-xs ${QUADRANT_COLORS[s.quadrant] || "text-gray-400"}`}>
                        {s.quadrant.replace("_", " ")}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {skills.length === 0 && (
            <p className="text-gray-500 text-sm py-8 text-center">No skill data yet — start a scan first.</p>
          )}
        </div>
      )}

      {tab === "jobs" && (
        <div>
          <div className="space-y-3">
            {jobs.map((j, i) => (
              <div key={i} className="p-4 bg-gray-900 border border-gray-800 rounded-xl">
                <div className="flex items-start justify-between">
                  <div>
                    <h3 className="font-medium text-gray-100">{j.title}</h3>
                    <p className="text-sm text-gray-400 mt-0.5">{j.company} {j.location ? `· ${j.location}` : ""}</p>
                  </div>
                  <div className="text-right">
                    {j.match_score != null && (
                      <span className="text-xs font-mono text-blue-400">{j.match_score.toFixed(0)}% match</span>
                    )}
                    {j.seniority && (
                      <p className="text-xs text-gray-600 mt-0.5">{j.seniority}</p>
                    )}
                  </div>
                </div>

                {j.matched_skills.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 mt-2">
                    {j.matched_skills.slice(0, 6).map(s => (
                      <span key={s} className="px-1.5 py-0.5 bg-green-900/30 border border-green-800/50 rounded text-xs text-green-400">
                        {s}
                      </span>
                    ))}
                  </div>
                )}

                <div className="flex items-center gap-4 mt-3">
                  {j.salary_min && (
                    <span className="text-xs text-gray-500">
                      ${(j.salary_min / 1000).toFixed(0)}k–${(j.salary_max! / 1000).toFixed(0)}k
                    </span>
                  )}
                  {j.source && <span className="text-xs text-gray-600">{j.source}</span>}
                  {j.apply_url && (
                    <a
                      href={j.apply_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-xs text-blue-400 hover:text-blue-300 ml-auto"
                    >
                      Apply →
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>

          {/* Pagination */}
          {totalJobs > PAGE_SIZE && (
            <div className="flex gap-2 mt-6">
              <button
                onClick={() => loadPage(page - 1)}
                disabled={page === 1}
                className="px-3 py-1 bg-gray-800 hover:bg-gray-700 disabled:opacity-40 rounded text-sm"
              >
                Previous
              </button>
              <span className="px-3 py-1 text-sm text-gray-500">
                Page {page} of {Math.ceil(totalJobs / PAGE_SIZE)}
              </span>
              <button
                onClick={() => loadPage(page + 1)}
                disabled={page >= Math.ceil(totalJobs / PAGE_SIZE)}
                className="px-3 py-1 bg-gray-800 hover:bg-gray-700 disabled:opacity-40 rounded text-sm"
              >
                Next
              </button>
            </div>
          )}

          {jobs.length === 0 && (
            <p className="text-gray-500 text-sm py-8 text-center">No jobs yet — start a scan first.</p>
          )}
        </div>
      )}
    </div>
  );
}
