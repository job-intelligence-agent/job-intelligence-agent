import { useState } from "react";
import client from "../api/client";

interface Suggestion {
  role: string;
  rationale: string;
  confidence: "high" | "medium";
}

interface RoleChoice {
  role: string;
  source: "current_background" | "user_specified" | "agent_suggested";
}

interface Props {
  resumeTitle: string;
  onConfirm: (choice: RoleChoice) => void;
}

export default function RoleTargetPanel({ resumeTitle, onConfirm }: Props) {
  const [selected, setSelected] = useState<"A" | "B" | "C" | null>(null);
  const [customRole, setCustomRole] = useState("");
  const [suggestions, setSuggestions] = useState<Suggestion[] | null>(null);
  const [loadingSuggestions, setLoadingSuggestions] = useState(false);
  const [suggestError, setSuggestError] = useState<string | null>(null);
  const [pickedSuggestion, setPickedSuggestion] = useState<string | null>(null);

  const selectOption = async (opt: "A" | "B" | "C") => {
    setSelected(opt);
    setSuggestError(null);
    if (opt === "C" && !suggestions) {
      setLoadingSuggestions(true);
      try {
        const r = await client.get("/resume/role-suggestions");
        setSuggestions(r.data.suggestions);
      } catch {
        setSuggestError("Could not generate suggestions. Try again or choose another option.");
      } finally {
        setLoadingSuggestions(false);
      }
    }
  };

  const confirm = () => {
    if (selected === "A") {
      onConfirm({ role: resumeTitle, source: "current_background" });
    } else if (selected === "B" && customRole.trim()) {
      onConfirm({ role: customRole.trim(), source: "user_specified" });
    } else if (selected === "C" && pickedSuggestion) {
      onConfirm({ role: pickedSuggestion, source: "agent_suggested" });
    }
  };

  const canConfirm =
    (selected === "A") ||
    (selected === "B" && customRole.trim().length > 0) ||
    (selected === "C" && pickedSuggestion !== null);

  return (
    <div className="mt-6 p-6 bg-gray-900 border border-gray-800 rounded-xl">
      <h3 className="text-base font-semibold text-gray-100 mb-1">What role are you targeting?</h3>
      <p className="text-sm text-gray-500 mb-5">This shapes what the agent searches for across all sources.</p>

      <div className="space-y-3">
        {/* Option A */}
        <div
          onClick={() => selectOption("A")}
          className={`border rounded-xl p-4 cursor-pointer transition-colors ${
            selected === "A"
              ? "border-blue-500 bg-blue-950/20"
              : "border-gray-700 hover:border-gray-500"
          }`}
        >
          <div className="flex items-start gap-3">
            <span className={`mt-0.5 w-4 h-4 rounded-full border-2 flex-shrink-0 ${
              selected === "A" ? "border-blue-500 bg-blue-500" : "border-gray-600"
            }`} />
            <div>
              <p className="text-sm font-medium text-gray-100">Search based on my current background</p>
              <p className="text-xs text-gray-500 mt-1">
                Uses your current title: <span className="text-gray-300 font-mono">"{resumeTitle}"</span>
              </p>
            </div>
          </div>
        </div>

        {/* Option B */}
        <div
          onClick={() => selectOption("B")}
          className={`border rounded-xl p-4 cursor-pointer transition-colors ${
            selected === "B"
              ? "border-blue-500 bg-blue-950/20"
              : "border-gray-700 hover:border-gray-500"
          }`}
        >
          <div className="flex items-start gap-3">
            <span className={`mt-0.5 w-4 h-4 rounded-full border-2 flex-shrink-0 ${
              selected === "B" ? "border-blue-500 bg-blue-500" : "border-gray-600"
            }`} />
            <div className="flex-1">
              <p className="text-sm font-medium text-gray-100">I'm targeting a different role</p>
              <p className="text-xs text-gray-500 mt-1">Type any role title — gap analysis will compare it against your resume</p>
              {selected === "B" && (
                <input
                  autoFocus
                  type="text"
                  value={customRole}
                  onChange={e => setCustomRole(e.target.value)}
                  onClick={e => e.stopPropagation()}
                  placeholder="e.g. Red Team Lead, Security Architect, DevSecOps Engineer"
                  className="mt-3 w-full bg-gray-800 border border-gray-600 rounded-lg px-3 py-2 text-sm text-gray-100 placeholder-gray-600 focus:border-blue-500 focus:outline-none"
                />
              )}
            </div>
          </div>
        </div>

        {/* Option C */}
        <div
          onClick={() => selectOption("C")}
          className={`border rounded-xl p-4 cursor-pointer transition-colors ${
            selected === "C"
              ? "border-blue-500 bg-blue-950/20"
              : "border-gray-700 hover:border-gray-500"
          }`}
        >
          <div className="flex items-start gap-3">
            <span className={`mt-0.5 w-4 h-4 rounded-full border-2 flex-shrink-0 ${
              selected === "C" ? "border-blue-500 bg-blue-500" : "border-gray-600"
            }`} />
            <div className="flex-1">
              <p className="text-sm font-medium text-gray-100">Suggest roles I'm qualified for</p>
              <p className="text-xs text-gray-500 mt-1">Agent infers 3 plausible roles from your profile</p>

              {selected === "C" && (
                <div className="mt-3" onClick={e => e.stopPropagation()}>
                  {loadingSuggestions && (
                    <div className="flex items-center gap-2 text-sm text-blue-400 animate-pulse">
                      <span>Analysing your profile…</span>
                    </div>
                  )}
                  {suggestError && (
                    <p className="text-xs text-red-400">{suggestError}</p>
                  )}
                  {suggestions && (
                    <div className="space-y-2 mt-1">
                      {suggestions.map((s) => (
                        <div
                          key={s.role}
                          onClick={() => setPickedSuggestion(s.role)}
                          className={`border rounded-lg p-3 cursor-pointer transition-colors ${
                            pickedSuggestion === s.role
                              ? "border-blue-500 bg-blue-900/30"
                              : "border-gray-700 hover:border-gray-500"
                          }`}
                        >
                          <div className="flex items-center justify-between mb-1">
                            <span className="text-sm font-medium text-gray-100">{s.role}</span>
                            <span className={`text-xs px-2 py-0.5 rounded-full ${
                              s.confidence === "high"
                                ? "bg-green-900/50 text-green-400"
                                : "bg-yellow-900/50 text-yellow-400"
                            }`}>
                              {s.confidence} fit
                            </span>
                          </div>
                          <p className="text-xs text-gray-500">{s.rationale}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Confirm button */}
      <button
        onClick={confirm}
        disabled={!canConfirm}
        className={`mt-5 px-5 py-2.5 rounded-lg text-sm font-medium transition-colors ${
          canConfirm
            ? "bg-blue-600 hover:bg-blue-700 text-white"
            : "bg-gray-800 text-gray-600 cursor-not-allowed"
        }`}
      >
        Confirm & Go to Scan →
      </button>
    </div>
  );
}
