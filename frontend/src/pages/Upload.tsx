import { useState, useRef, DragEvent, ChangeEvent } from "react";
import client from "../api/client";

interface ResumeProfile {
  title?: string;
  skills: string[];
  years_experience?: number;
  education?: string;
  companies: string[];
}

export default function Upload() {
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [profile, setProfile] = useState<ResumeProfile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleFile = async (file: File) => {
    if (!file) return;
    setError(null);
    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await client.post("/resume/upload", form, {
        headers: { "Content-Type": "multipart/form-data" },
        timeout: 60000,
      });
      setProfile(res.data.profile);
    } catch (e: any) {
      setError(e?.response?.data?.detail || e?.message || "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) handleFile(file);
  };

  return (
    <div className="max-w-2xl mx-auto">
      <h1 className="text-2xl font-bold mb-2">Upload Resume</h1>
      <p className="text-gray-400 text-sm mb-6">PII is stripped before any AI processing.</p>

      <div
        className={`border-2 border-dashed rounded-xl p-12 text-center cursor-pointer transition-colors ${
          dragging ? "border-blue-500 bg-blue-950/20" : "border-gray-700 hover:border-gray-500"
        }`}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        onClick={() => inputRef.current?.click()}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.doc,.docx"
          className="hidden"
          onChange={(e: ChangeEvent<HTMLInputElement>) => {
            const file = e.target.files?.[0];
            if (file) handleFile(file);
          }}
        />
        {uploading ? (
          <div className="text-blue-400">
            <div className="animate-pulse text-lg mb-2">Parsing resume…</div>
            <p className="text-sm text-gray-500">Extracting skills and experience</p>
          </div>
        ) : (
          <>
            <p className="text-gray-300 text-lg mb-2">Drag & drop your resume here</p>
            <p className="text-gray-500 text-sm">PDF or DOCX · max 10 MB</p>
            <button className="mt-4 px-4 py-2 bg-blue-600 hover:bg-blue-700 rounded-lg text-sm transition-colors">
              Browse files
            </button>
          </>
        )}
      </div>

      {error && (
        <div className="mt-4 p-4 bg-red-950/50 border border-red-800 rounded-lg text-red-300 text-sm">
          {error}
        </div>
      )}

      {profile && (
        <div className="mt-6 p-6 bg-gray-900 border border-gray-800 rounded-xl">
          <h2 className="text-lg font-semibold mb-4 text-green-400">Resume Parsed</h2>

          {profile.title && (
            <div className="mb-3">
              <span className="text-gray-500 text-xs uppercase tracking-wide">Title</span>
              <p className="text-gray-100 mt-1">{profile.title}</p>
            </div>
          )}

          {profile.years_experience != null && (
            <div className="mb-3">
              <span className="text-gray-500 text-xs uppercase tracking-wide">Experience</span>
              <p className="text-gray-100 mt-1">{profile.years_experience} years</p>
            </div>
          )}

          {profile.skills.length > 0 && (
            <div className="mb-3">
              <span className="text-gray-500 text-xs uppercase tracking-wide">Skills detected</span>
              <div className="flex flex-wrap gap-2 mt-2">
                {profile.skills.map((s) => (
                  <span key={s} className="px-2 py-1 bg-blue-900/50 border border-blue-800 rounded text-xs text-blue-300">
                    {s}
                  </span>
                ))}
              </div>
            </div>
          )}

          {profile.companies.length > 0 && (
            <div className="mb-3">
              <span className="text-gray-500 text-xs uppercase tracking-wide">Companies</span>
              <p className="text-gray-100 mt-1">{profile.companies.join(", ")}</p>
            </div>
          )}

          <div className="mt-4 pt-4 border-t border-gray-800">
            <a href="/scan" className="px-4 py-2 bg-blue-600 hover:bg-blue-700 rounded-lg text-sm inline-block transition-colors">
              Start Scan →
            </a>
          </div>
        </div>
      )}
    </div>
  );
}
