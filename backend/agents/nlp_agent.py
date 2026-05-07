"""
NLP Agent — frequency engine + synonym resolution + entity extraction.

Pipeline per scan:
  1. Preflight: verify taxonomy loaded, job count > 0
  2. Per-job: resolve synonyms → extract skills → classify hard/nice-to-have
  3. Roll up frequency table across all jobs (with seniority breakdown)
  4. Co-occurrence pass: which skills appear together
  5. Validate every output record against NLP skill contract

LLM is used ONLY as fallback for tokens that don't match taxonomy.
Taxonomy-first resolution is the primary path.
"""
import json
import re
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from typing import Optional

from agents.base_agent import BaseAgent, AgentError
from services import checkpoint as cp
from services.logger import get_logger, timed_operation
from services.normalizer import strip_boilerplate

# Locate skills.json. Path differs between Docker (/app/taxonomy) and host
# (project_root/taxonomy) layouts, so reuse the shared finder.
from scrapers.board_catalog import find_taxonomy_dir as _find_tax_dir
_TAXONOMY_PATH = _find_tax_dir() / "skills.json"

# Hard-requirement signal phrases (preceding a skill mention)
_HARD_REQ_SIGNALS = [
    "required", "must have", "must-have", "mandatory", "essential",
    "minimum", "you will need", "requirements:", "qualifications:",
    "you must", "we require", "expected to have",
]

# Nice-to-have signal phrases
_NICE_SIGNALS = [
    "preferred", "nice to have", "nice-to-have", "bonus", "plus",
    "desired", "advantageous", "ideal candidate", "ideally", "a plus",
    "good to have", "familiarity with", "exposure to",
]

_SENTENCE_RE = re.compile(r"[.!?\n•\-–—]")


class NlpAgent(BaseAgent):
    agent_name = "nlp"

    def __init__(self):
        super().__init__()
        self._taxonomy = self._load_taxonomy()
        self._canonical_map: dict[str, str] = self._build_canonical_map()
        self.logger = get_logger("nlp")

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    async def run(
        self,
        jobs: list[dict],
        scan_id: int,
        use_llm_fallback: bool = True,
        db=None,
    ) -> list[dict]:
        """
        Extract and aggregate skill frequency data from a list of job dicts.

        Each job dict must have at minimum:
          - description (str)
          - title (str)
          - seniority (str) — from normalizer

        When `db` is provided, the agent writes per-job cursor progress so
        the SSE stream can render exact "47/100 jobs" updates and a future
        pipeline restart can resume from the last completed job.

        Returns a list of skill frequency records conforming to NLP output_schema.
        """
        self.preflight("extract", {
            "taxonomy_loaded": bool(self._taxonomy),
            "job_count": len(jobs),
        })

        with timed_operation(self.logger, "nlp", "run", scan_id=scan_id):
            skill_records = await self._process_jobs(
                jobs, use_llm_fallback, scan_id=scan_id, db=db
            )
            cooccurrence_map = _build_cooccurrence(jobs, self._canonical_map)
            results = self._roll_up(skill_records, cooccurrence_map, len(jobs))

        self.preflight("cooccurrence", {
            "taxonomy_loaded": True,
            "frequency_complete": True,
        })

        self.validate(results)

        self.logger.info(
            "nlp_complete",
            scan_id=scan_id,
            jobs=len(jobs),
            unique_skills=len(results),
        )
        return results

    # ------------------------------------------------------------------
    # Per-job processing
    # ------------------------------------------------------------------

    async def _process_jobs(
        self,
        jobs: list[dict],
        use_llm_fallback: bool,
        scan_id: Optional[int] = None,
        db=None,
    ) -> list[dict]:
        """
        Returns a flat list of per-job skill mentions:
        [{canonical, raw_variant, is_hard, seniority, job_idx}, ...]
        """
        mentions = []
        total = len(jobs)

        for idx, job in enumerate(jobs):
            raw_desc = job.get("description", "") or ""
            title = job.get("title", "") or ""
            seniority = job.get("seniority", "mid") or "mid"
            clean_desc = strip_boilerplate(raw_desc)
            full_text = f"{title}\n{clean_desc}"

            # Segment text into sentences for hard/nice classification
            segments = _segment_text(full_text)
            seen_canonicals: set[str] = set()

            for segment_text, is_hard, is_nice in segments:
                tokens = _tokenize(segment_text)
                matched = self._resolve_tokens(tokens)

                # LLM fallback for unresolved multi-word tokens
                unresolved = [t for t in tokens if t not in matched and len(t) > 4]
                if use_llm_fallback and unresolved:
                    llm_hits = await self._llm_disambiguate(unresolved, segment_text)
                    matched.update(llm_hits)

                for canonical, raw_variant in matched.items():
                    if canonical in seen_canonicals:
                        continue
                    seen_canonicals.add(canonical)
                    mentions.append({
                        "canonical": canonical,
                        "raw_variant": raw_variant,
                        "is_hard": is_hard,
                        "is_nice": is_nice,
                        "seniority": seniority,
                        "job_idx": idx,
                    })

            # Per-job checkpoint write — index of last completed job.
            if db is not None and scan_id is not None:
                company = (job.get("company") or "").strip()
                op_msg = f"Processing job {idx + 1} of {total}"
                if company:
                    op_msg += f" — {company}"
                await cp.update_job_cursor(
                    db, scan_id, "nlp", idx + 1, total=total
                )
                await cp.set_operation(db, scan_id, op_msg)

        return mentions

    # ------------------------------------------------------------------
    # Synonym resolution — taxonomy-first, O(n) per token
    # ------------------------------------------------------------------

    def _resolve_tokens(self, tokens: list[str]) -> dict[str, str]:
        """
        Returns {canonical: raw_variant} for all tokens that match taxonomy.
        Tries single tokens first, then 2-token and 3-token combinations.
        """
        matched: dict[str, str] = {}

        # Single token
        for tok in tokens:
            if tok in self._canonical_map:
                matched[self._canonical_map[tok]] = tok

        # Bi-grams
        for i in range(len(tokens) - 1):
            bi = f"{tokens[i]} {tokens[i+1]}"
            if bi in self._canonical_map:
                matched[self._canonical_map[bi]] = bi

        # Tri-grams
        for i in range(len(tokens) - 2):
            tri = f"{tokens[i]} {tokens[i+1]} {tokens[i+2]}"
            if tri in self._canonical_map:
                matched[self._canonical_map[tri]] = tri

        return matched

    # ------------------------------------------------------------------
    # Frequency roll-up
    # ------------------------------------------------------------------

    def _roll_up(
        self,
        mentions: list[dict],
        cooccurrence_map: dict[str, dict[str, int]],
        total_jobs: int,
    ) -> list[dict]:
        """Aggregate per-mention data into per-skill frequency records."""
        skill_jobs: dict[str, set[int]] = defaultdict(set)
        skill_hard: dict[str, set[int]] = defaultdict(set)
        skill_nice: dict[str, set[int]] = defaultdict(set)
        skill_variants: dict[str, set[str]] = defaultdict(set)
        skill_seniority: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

        for m in mentions:
            c = m["canonical"]
            idx = m["job_idx"]
            skill_jobs[c].add(idx)
            skill_variants[c].add(m["raw_variant"])
            skill_seniority[c][m["seniority"]] += 1
            if m["is_hard"]:
                skill_hard[c].add(idx)
            elif m["is_nice"]:
                skill_nice[c].add(idx)

        results = []
        for canonical, job_indices in skill_jobs.items():
            job_count = len(job_indices)
            hard_count = len(skill_hard[canonical])
            nice_count = len(skill_nice[canonical])
            freq_pct = round(job_count / total_jobs * 100, 1) if total_jobs else 0.0
            hard_pct = round(hard_count / job_count * 100, 1) if job_count else 0.0
            nice_pct = round(nice_count / job_count * 100, 1) if job_count else 0.0

            top_co = sorted(
                cooccurrence_map.get(canonical, {}).items(),
                key=lambda x: x[1],
                reverse=True,
            )[:10]

            results.append({
                "canonical_name": canonical,
                "raw_variants": sorted(skill_variants[canonical]),
                # Job indices this skill matched in. Consumed by the
                # orchestrator's skill_observations writer (Phase 2 timeline)
                # so we know which jobs' posted_at to bucket this skill into.
                "job_indices": sorted(job_indices),
                "frequency_pct": freq_pct,
                "hard_req_pct": hard_pct,
                "nice_to_have_pct": nice_pct,
                "co_occurrences": [{"skill": s, "count": c} for s, c in top_co],
                "seniority_breakdown": dict(skill_seniority[canonical]),
                "job_count": job_count,
            })

        # Sort by frequency descending
        results.sort(key=lambda x: x["frequency_pct"], reverse=True)
        return results

    # ------------------------------------------------------------------
    # LLM fallback — disambiguation only, not primary extraction
    # ------------------------------------------------------------------

    async def _llm_disambiguate(
        self, tokens: list[str], context_text: str
    ) -> dict[str, str]:
        """
        Ask LLM to identify which (if any) of the unresolved tokens are
        technical skills. Returns {canonical: raw_variant}.
        Failures are silent — taxonomy resolution already covered the main cases.
        """
        if not tokens:
            return {}

        token_list = ", ".join(tokens[:20])  # cap at 20 unresolved tokens
        prompt = (
            f"From the following tokens extracted from a job description, "
            f"identify any that are technical skills, tools, programming languages, "
            f"frameworks, certifications, or methodologies. "
            f"Respond with a JSON object mapping each skill token to its canonical name. "
            f"If a token is not a skill, omit it. Use lowercase canonical names.\n\n"
            f"Tokens: {token_list}\n\n"
            f"Context: {context_text[:500]}"
        )

        try:
            raw, _ = await self.llm_call(
                messages=[
                    {"role": "system", "content": "You are a technical skills classifier. Respond with JSON only."},
                    {"role": "user", "content": prompt},
                ],
                operation="nlp_disambiguate",
                max_tokens=512,
                temperature=0.1,
                role="jd_extractor",
            )
            parsed = self.parse_json(raw)
            if not isinstance(parsed, dict):
                return {}
            return {v.lower().strip(): k for k, v in parsed.items() if isinstance(v, str)}
        except Exception:
            return {}

    # ------------------------------------------------------------------
    # Taxonomy loading
    # ------------------------------------------------------------------

    def _load_taxonomy(self) -> dict:
        try:
            with open(_TAXONOMY_PATH) as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            raise AgentError(f"[nlp] Cannot load taxonomy: {e}") from e

    def _build_canonical_map(self) -> dict[str, str]:
        """Build {synonym/alias → canonical_name} lookup from taxonomy."""
        mapping: dict[str, str] = {}
        canonical_skills = self._taxonomy.get("canonical_skills", {})

        for canonical, synonyms in canonical_skills.items():
            mapping[canonical.lower()] = canonical
            for synonym in synonyms:
                mapping[synonym.lower()] = canonical

        return mapping


# ---------------------------------------------------------------------------
# Module-level helpers (pure functions — testable without agent init)
# ---------------------------------------------------------------------------

def _segment_text(text: str) -> list[tuple[str, bool, bool]]:
    """
    Split text into (segment, is_hard, is_nice) tuples.
    Context is determined by looking at the preceding sentence/bullet.
    """
    segments = _SENTENCE_RE.split(text)
    results = []
    prev_is_hard = False
    prev_is_nice = False

    for seg in segments:
        seg_lower = seg.lower()
        is_hard = any(sig in seg_lower for sig in _HARD_REQ_SIGNALS)
        is_nice = any(sig in seg_lower for sig in _NICE_SIGNALS)

        # Inherit context from a header-style previous segment
        if not is_hard and not is_nice:
            is_hard = prev_is_hard
            is_nice = prev_is_nice

        # A new section header overrides inheritance for the next segment
        prev_is_hard = is_hard and len(seg.strip()) < 60
        prev_is_nice = is_nice and len(seg.strip()) < 60

        results.append((seg.strip(), is_hard, is_nice))

    return results


def _tokenize(text: str) -> list[str]:
    """
    Lowercase, strip punctuation (except hyphens in compound terms),
    return list of meaningful tokens.
    """
    text = text.lower()
    # Preserve hyphenated compound terms
    text = re.sub(r"[^\w\s\-\+\#\.]", " ", text)
    # Split and filter short noise words
    tokens = [t.strip(".-") for t in text.split() if len(t) > 1]
    return tokens


def _build_cooccurrence(
    jobs: list[dict], canonical_map: dict[str, str]
) -> dict[str, dict[str, int]]:
    """
    Build {canonical → {co_canonical → count}} from all jobs.
    Two skills co-occur if they appear in the same job.
    """
    cooc: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for job in jobs:
        raw_desc = job.get("description", "") or ""
        title = job.get("title", "") or ""
        full_text = f"{title}\n{strip_boilerplate(raw_desc)}".lower()
        tokens = _tokenize(full_text)

        # Resolve all canonical skills present in this job
        found: set[str] = set()
        for tok in tokens:
            if tok in canonical_map:
                found.add(canonical_map[tok])
        for i in range(len(tokens) - 1):
            bi = f"{tokens[i]} {tokens[i+1]}"
            if bi in canonical_map:
                found.add(canonical_map[bi])
        for i in range(len(tokens) - 2):
            tri = f"{tokens[i]} {tokens[i+1]} {tokens[i+2]}"
            if tri in canonical_map:
                found.add(canonical_map[tri])

        for a, b in combinations(sorted(found), 2):
            cooc[a][b] += 1
            cooc[b][a] += 1

    return cooc
