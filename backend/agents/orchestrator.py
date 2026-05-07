"""
Orchestrator — wires the full scan pipeline end-to-end.

Pipeline (in order):
  1. init_scan checkpoint — mark scan in_progress, init per-source progress
  2. Load resume profile from DB (optional — gap analysis skipped if absent)
  3. ScrapeAgent — fetch raw jobs across all sources
  4. Dedup + Normalise — per-batch, write unique jobs to DB
  5. NlpAgent — frequency engine + co-occurrence
  6. Write Skill rows to DB
  7. DisplacementAgent — AI risk scoring per unique skill
  8. Update Skill rows with displacement scores
  9. GapAgent — resume vs market diff (skipped if no resume)
 10. ReportAgent — assemble final report, store drift score
 11. complete() checkpoint — mark scan completed with token/cost actuals

Any unhandled exception → fail() checkpoint → re-raise so the background
task caller can update the scan status.
"""
import json
import datetime
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from agents.base_agent import BaseAgent
from agents.scrape_agent import ScrapeAgent
from agents.nlp_agent import NlpAgent
from agents.displacement_agent import DisplacementAgent
from agents.gap_agent import GapAgent
from agents.report_agent import ReportAgent
from models.job import Job
from models.resume import Resume
from models.scan import Scan
from models.skill import Skill, SkillHistory
from services import checkpoint as cp
from services.deduplicator import deduplicate_batch
from services.domain_classifier import classify_domain, score_job_for_domain
from services.normalizer import normalise_job
from services.skill_observations import record_observations
from services.logger import get_logger, timed_operation

logger = get_logger("orchestrator")


class Orchestrator(BaseAgent):
    agent_name = "orchestrator"

    def __init__(self):
        super().__init__()
        self.logger = get_logger("orchestrator")

    async def run(
        self,
        scan_id: int,
        tier: int,
        role_target: str,
        sources: list[str],
        db: AsyncSession,
    ) -> None:
        """
        Execute the full scan pipeline for `scan_id`.
        Writes progress to DB at each stage. Never returns a value —
        results live in the DB for the API routes to serve.
        """
        self.preflight("start_scan", {
            "active_scan_count": 1,
            "spend_cap_usd": 999,  # checked by token_estimator before we get here
            "resume_uploaded": True,
        })

        try:
            await self._run_pipeline(scan_id, tier, role_target, sources, db)
        except Exception as e:
            logger.error("pipeline_error", scan_id=scan_id, error=str(e))
            await cp.fail(db, scan_id, reason=str(e))
            raise

    # ------------------------------------------------------------------
    # Private pipeline
    # ------------------------------------------------------------------

    async def _run_pipeline(
        self,
        scan_id: int,
        tier: int,
        role_target: str,
        sources: list[str],
        db: AsyncSession,
    ) -> None:
        with timed_operation(self.logger, "orchestrator", "pipeline", scan_id=scan_id):

            # Step 1: Init checkpoint
            await cp.init_scan(db, scan_id, sources, tier)
            await cp.set_stage(db, scan_id, "init")
            logger.info("pipeline_stage", stage="init", scan_id=scan_id)

            # Step 2: Load resume profile (optional)
            resume_profile = await _load_latest_resume(db)
            if resume_profile:
                logger.info("resume_loaded", scan_id=scan_id, skills=len(resume_profile.get("skills", [])))
            else:
                logger.info("no_resume", scan_id=scan_id, note="gap analysis will be skipped")

            # Resolve effective role target:
            #   1. User typed a role → use it
            #   2. No role + resume exists → use resume's parsed title
            #   3. No role + no resume → broad search (empty = no filter)
            effective_role = role_target
            if not effective_role and resume_profile:
                effective_role = resume_profile.get("title", "")
                if effective_role:
                    logger.info("role_inferred_from_resume", scan_id=scan_id, role=effective_role)

            # Classify user's professional domain from resume profile.
            # Used downstream to filter domain-mismatched jobs (e.g. finance
            # jobs for a cybersecurity professional, or vice versa).
            user_domain, domain_confidence = ("general", 0.0)
            if resume_profile:
                user_domain, domain_confidence = classify_domain(
                    skills=resume_profile.get("skills", []),
                    title=resume_profile.get("title", ""),
                )
                logger.info(
                    "domain_classified",
                    scan_id=scan_id,
                    domain=user_domain,
                    confidence=round(domain_confidence, 2),
                )

            # Step 2.5: Detect cumulative base scan (same role, completed within 24h).
            # If found, link the new scan to the base via base_scan_id — the
            # results endpoint unions both scans so the user sees a combined
            # dataset, and the existing exact-hash deduplicator will naturally
            # skip any job already present in the base scan.
            base_scan = await _find_recent_completed_scan_for_role(
                db, effective_role, current_scan_id=scan_id, hours=24
            )
            if base_scan is not None:
                current = await db.get(Scan, scan_id)
                if current:
                    current.base_scan_id = base_scan.id
                    await db.commit()
                logger.info(
                    "cumulative_mode_engaged",
                    scan_id=scan_id,
                    base_scan_id=base_scan.id,
                )

            # Step 3: Scrape
            await cp.set_stage(db, scan_id, "scraping")
            await cp.set_operation(
                db, scan_id,
                f"Searching {len(sources)} source(s) for {effective_role or 'all roles'}...",
            )
            logger.info("pipeline_stage", stage="scrape", scan_id=scan_id)
            scrape_agent = ScrapeAgent()
            raw_jobs = await scrape_agent.run(
                sources=sources,
                tier=tier,
                role_target=effective_role,
                user_domain=user_domain if domain_confidence >= 0.3 else None,
                db=db,
                scan_id=scan_id,
                # Cumulative scans must oversample: ~70% of raw jobs will
                # exact-hash-dedupe against the base scan and disappear.
                cumulative_mode=base_scan is not None,
            )
            logger.info("scrape_done", scan_id=scan_id, raw_count=len(raw_jobs))

            # Step 3b: Domain coherence filter — confidence-scored.
            # High-confidence matches go through cleanly; mid-confidence get
            # flagged is_adjacent so the UI can badge them; low-confidence are
            # dropped entirely. This avoids over-filtering hybrid roles like
            # Trust & Safety Engineer (security-adjacent) for a security user.
            if user_domain != "general" and domain_confidence >= 0.3:
                before = len(raw_jobs)
                kept: list[dict] = []
                adjacent_count = 0
                for j in raw_jobs:
                    score = score_job_for_domain(
                        job_description=j.get("description", ""),
                        job_title=j.get("title", ""),
                        user_domain=user_domain,
                        user_confidence=domain_confidence,
                    )
                    if not score["matches"]:
                        continue
                    j["domain_confidence"] = score["confidence"]
                    j["is_adjacent"] = score["is_adjacent"]
                    if score["is_adjacent"]:
                        adjacent_count += 1
                    kept.append(j)
                raw_jobs = kept
                logger.info(
                    "domain_filter_applied",
                    scan_id=scan_id,
                    domain=user_domain,
                    removed=before - len(raw_jobs),
                    remaining=len(raw_jobs),
                    adjacent=adjacent_count,
                )

            # Step 4: Dedup + Normalise + DB insert
            await cp.set_stage(db, scan_id, "processing")
            await cp.set_operation(
                db, scan_id, f"Deduplicating {len(raw_jobs)} jobs..."
            )
            logger.info("pipeline_stage", stage="dedup_normalise", scan_id=scan_id)
            unique_jobs = await deduplicate_batch(db, raw_jobs, scan_id)
            for job in unique_jobs:
                normalise_job(job)

            db_jobs = await _insert_jobs(db, unique_jobs, scan_id=scan_id)
            await cp.save(db, scan_id, cursor=len(db_jobs))
            logger.info("jobs_inserted", scan_id=scan_id, count=len(db_jobs))

            if not db_jobs:
                logger.warning("no_jobs_after_dedup", scan_id=scan_id)
                await cp.complete(db, scan_id, tokens_actual=0, cost_usd=0.0)
                return

            # Step 5: NLP frequency engine
            await cp.set_stage(db, scan_id, "extracting_skills")
            logger.info("pipeline_stage", stage="nlp", scan_id=scan_id)
            nlp_agent = NlpAgent()
            skill_frequencies = await nlp_agent.run(
                jobs=unique_jobs,
                scan_id=scan_id,
                use_llm_fallback=False,  # LLM fallback off — taxonomy-only for speed
                db=db,
            )
            logger.info("nlp_done", scan_id=scan_id, unique_skills=len(skill_frequencies))

            # Step 5b: Persist per-job skill observations for the hiring
            # timeline. Each row records (skill, job's posted_at week) so
            # /history/hiring-timeline can compute real weekly frequencies
            # across all accumulated scans — no more fake "8w ago" axes.
            try:
                # Invert skill_frequencies → per-job-index list of canonical names
                per_job_skills: list[set[str]] = [set() for _ in unique_jobs]
                for sf in skill_frequencies:
                    canon = sf.get("canonical_name")
                    if not canon:
                        continue
                    for idx in sf.get("job_indices", []):
                        if 0 <= idx < len(per_job_skills):
                            per_job_skills[idx].add(canon)
                obs_count = await record_observations(
                    db, scan_id, unique_jobs, per_job_skills
                )
                logger.info(
                    "observations_written", scan_id=scan_id, count=obs_count
                )
            except Exception as e:
                logger.warning(
                    "observation_write_skipped", scan_id=scan_id, error=str(e)
                )

            # Step 6: Write Skill rows
            skill_rows = await _insert_skills(db, scan_id, skill_frequencies)
            logger.info("skills_inserted", scan_id=scan_id, count=len(skill_rows))

            # Step 7: Displacement scoring
            await cp.set_stage(db, scan_id, "scoring_displacement")
            logger.info("pipeline_stage", stage="displacement", scan_id=scan_id)
            displacement_agent = DisplacementAgent()
            displacement_scores = await displacement_agent.run(
                skills=skill_frequencies,
                db=db,
                scan_id=scan_id,
            )
            logger.info("displacement_done", scan_id=scan_id, scored=len(displacement_scores))

            # Step 8: Update Skill rows with displacement scores
            await _update_skills_displacement(db, scan_id, displacement_scores)

            # Also write SkillHistory for velocity tracking
            await _write_skill_history(db, scan_id, skill_frequencies)

            # Step 8b: Compute match scores (resume skill overlap %) if resume present
            if resume_profile:
                await _compute_match_scores(db, db_jobs, unique_jobs, resume_profile)

            # Step 9: Gap analysis (only if resume present AND skills were found)
            gap_result: Optional[dict] = None
            if resume_profile and skill_frequencies:
                await cp.set_stage(db, scan_id, "gap_analysis")
                await cp.set_operation(db, scan_id, "Building your skill gap analysis...")
                logger.info("pipeline_stage", stage="gap", scan_id=scan_id)
                gap_agent = GapAgent()
                gap_result = await gap_agent.run(
                    resume_profile=resume_profile,
                    skill_frequencies=skill_frequencies,
                    displacement_scores=displacement_scores,
                )
                logger.info("gap_done", scan_id=scan_id, gaps=len(gap_result.get("gaps", [])))

            # Step 10: Report assembly + store drift score in source_progress_json
            await cp.set_stage(db, scan_id, "building_report")
            await cp.set_operation(db, scan_id, "Assembling your scan report...")
            logger.info("pipeline_stage", stage="report", scan_id=scan_id)
            report_agent = ReportAgent()
            report = await report_agent.run(
                scan_id=scan_id,
                frequency_data=skill_frequencies,
                displacement_data=displacement_scores,
                gap_data=gap_result,
                jobs=unique_jobs,
                resume_profile=resume_profile,
            )

            # Persist drift score + gap analysis into scan record for API retrieval
            await _store_report_metadata(db, scan_id, report, gap_result)

            # Step 11: Complete
            total_tokens = self.usage["total_tokens"] + displacement_agent.usage["total_tokens"]
            total_cost = self.usage["total_cost_usd"] + displacement_agent.usage["total_cost_usd"]
            if gap_result:
                total_tokens += gap_agent.usage["total_tokens"]
                total_cost += gap_agent.usage["total_cost_usd"]

            await cp.complete(db, scan_id, tokens_actual=total_tokens, cost_usd=total_cost)
            logger.info(
                "pipeline_complete",
                scan_id=scan_id,
                jobs=len(db_jobs),
                skills=len(skill_rows),
                tokens=total_tokens,
                cost_usd=round(total_cost, 4),
            )


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

async def _find_recent_completed_scan_for_role(
    db: AsyncSession,
    role_target: str,
    current_scan_id: int,
    hours: int = 24,
) -> Optional[Scan]:
    """
    Return the most recent COMPLETED scan for the same role within `hours`.
    Used as the cumulative-mode base scan. Returns None when no recent scan
    exists or role_target is empty (broad searches don't meaningfully cumulate).
    """
    if not role_target:
        return None
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(hours=hours)
    result = await db.execute(
        select(Scan)
        .where(
            Scan.id != current_scan_id,
            Scan.status == "completed",
            Scan.role_target == role_target,
            Scan.completed_at.isnot(None),
            Scan.completed_at >= cutoff,
        )
        .order_by(Scan.completed_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


def _job_is_newer_than(job: dict, since: datetime.datetime) -> bool:
    """
    Return True if the job's posted_at (or scraped_at) is later than `since`.
    Jobs without any timestamp are kept (better to risk a duplicate than drop
    a fresh listing whose date the source omitted).
    """
    raw = job.get("posted_at") or job.get("scraped_at")
    if not raw:
        return True
    try:
        if isinstance(raw, datetime.datetime):
            dt = raw
        else:
            dt = datetime.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return True
    if dt.tzinfo is not None:
        dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    if since.tzinfo is not None:
        since = since.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return dt > since


async def _load_latest_resume(db: AsyncSession) -> Optional[dict]:
    """Load the most recently parsed resume profile from DB."""
    result = await db.execute(
        select(Resume)
        .where(Resume.parsed_profile_json.isnot(None))
        .order_by(Resume.parsed_at.desc())
        .limit(1)
    )
    resume = result.scalar_one_or_none()
    if not resume:
        return None
    try:
        return json.loads(resume.parsed_profile_json)
    except (json.JSONDecodeError, TypeError):
        return None


async def _insert_jobs(db: AsyncSession, jobs: list[dict], scan_id: int | None = None) -> list[Job]:
    """Bulk-insert unique normalised jobs. Returns inserted Job ORM objects."""
    inserted = []
    for j in jobs:
        job = Job(
            scan_id=scan_id,
            source=j.get("source", "unknown"),
            external_id=j.get("external_id"),
            title=j.get("title", ""),
            company=j.get("company", ""),
            location=j.get("location"),
            seniority=j.get("seniority"),
            description_hash=j.get("description_hash", ""),
            posted_at=_parse_dt(j.get("posted_at")),
            apply_url=j.get("apply_url", ""),
            raw_description_local=j.get("description", ""),
            salary_min=j.get("salary_min"),
            salary_max=j.get("salary_max"),
            salary_currency=j.get("salary_currency"),
            is_remote=j.get("is_remote"),
            is_stale=bool(j.get("is_stale", False)),
            first_seen_at=_parse_dt(j.get("first_seen_at")),
            domain_confidence=j.get("domain_confidence"),
            is_adjacent=bool(j.get("is_adjacent", False)),
        )
        db.add(job)
        inserted.append(job)
    await db.commit()
    return inserted


async def _insert_skills(
    db: AsyncSession,
    scan_id: int,
    frequencies: list[dict],
) -> list[Skill]:
    """Insert Skill rows from NLP frequency output."""
    inserted = []
    for f in frequencies:
        skill = Skill(
            scan_id=scan_id,
            canonical_name=f["canonical_name"],
            raw_variants_json=json.dumps(f.get("raw_variants", [])),
            frequency_pct=f.get("frequency_pct"),
            hard_req_pct=f.get("hard_req_pct"),
            nice_to_have_pct=f.get("nice_to_have_pct"),
            co_occurrences_json=json.dumps(f.get("co_occurrences", [])),
        )
        db.add(skill)
        inserted.append(skill)
    await db.commit()
    return inserted


async def _update_skills_displacement(
    db: AsyncSession,
    scan_id: int,
    displacement_scores: list[dict],
) -> None:
    """Patch Skill rows with displacement scoring results."""
    score_map = {d["canonical_name"]: d for d in displacement_scores}
    result = await db.execute(select(Skill).where(Skill.scan_id == scan_id))
    skills = result.scalars().all()

    now = datetime.datetime.utcnow()
    for skill in skills:
        d = score_map.get(skill.canonical_name)
        if not d:
            continue
        skill.irreplaceability_score = d.get("irreplaceability_score")
        skill.ai_risk_score = d.get("ai_risk_score")
        skill.half_life_months = d.get("half_life_months")
        skill.quadrant = d.get("quadrant")
        skill.bridge_recommendation = d.get("bridge_recommendation")
        skill.ai_risk_trajectory = d.get("trajectory")
        skill.urgency_score = d.get("urgency_score")
        skill.cluster_id = d.get("cluster_id")
        skill.ai_tasks_pct = d.get("ai_tasks_pct")
        # Confidence written by double-scoring (Improvement 7).
        # 1.0 = high (divergence ≤ 12), 0.66 = medium, 0.33 = low (3-call median).
        if d.get("confidence") is not None:
            skill.confidence = d["confidence"]
        skill.displacement_scored_at = now

    await db.commit()


async def _compute_match_scores(
    db: AsyncSession,
    db_jobs: list[Job],
    unique_jobs: list[dict],
    resume_profile: dict,
) -> None:
    """
    Compute resume skill overlap % for each job.
    Uses taxonomy-aware matching: canonical name AND all known synonyms checked.
    Score = (resume skills that appear in job description) / (resume skills total) × 100
    """
    import json as _json
    from pathlib import Path as _Path

    resume_skills_raw = resume_profile.get("skills", [])
    if not resume_skills_raw:
        return

    # Build expanded skill → synonym list map from taxonomy.
    # Use the shared finder so the path is correct in both Docker and host layouts.
    from scrapers.board_catalog import find_taxonomy_dir
    taxonomy_path = find_taxonomy_dir() / "skills.json"
    try:
        taxonomy = _json.loads(taxonomy_path.read_text()).get("canonical_skills", {})
    except Exception:
        taxonomy = {}

    # For each resume skill, build all tokens to match against (canonical + synonyms)
    def get_match_tokens(skill_name: str) -> list[str]:
        sl = skill_name.lower().strip()
        # Direct taxonomy lookup
        if sl in taxonomy:
            return [sl] + [s.lower() for s in taxonomy[sl]]
        # Check if it's a synonym of something
        for canonical, synonyms in taxonomy.items():
            if sl in [s.lower() for s in synonyms]:
                return [canonical] + [s.lower() for s in synonyms]
        return [sl]

    resume_token_sets = [get_match_tokens(s) for s in resume_skills_raw]

    for db_job, job_dict in zip(db_jobs, unique_jobs):
        description = (job_dict.get("description", "") or "").lower()
        if not description:
            continue
        matched = sum(
            1 for tokens in resume_token_sets
            if any(tok in description for tok in tokens)
        )
        db_job.match_score = round(matched / len(resume_skills_raw) * 100, 1)

    await db.commit()


async def _write_skill_history(
    db: AsyncSession,
    scan_id: int,
    frequencies: list[dict],
) -> None:
    """Append SkillHistory records for velocity tracking across scans."""
    for f in frequencies:
        record = SkillHistory(
            scan_id=scan_id,
            canonical_name=f["canonical_name"],
            frequency_pct=f.get("frequency_pct", 0.0),
        )
        db.add(record)
    await db.commit()


async def _store_report_metadata(
    db: AsyncSession,
    scan_id: int,
    report: dict,
    gap_result: Optional[dict],
) -> None:
    """Persist drift score + gap analysis into scan.source_progress_json for API retrieval."""
    scan = await db.get(Scan, scan_id)
    if not scan:
        return

    try:
        progress = json.loads(scan.source_progress_json or "{}")
    except (json.JSONDecodeError, TypeError):
        progress = {}

    if report.get("resume_drift_score") is not None:
        progress["drift_score"] = report["resume_drift_score"]

    if gap_result:
        progress["gap_analysis"] = gap_result

    scan.source_progress_json = json.dumps(progress)
    await db.commit()


def _parse_dt(s: Optional[str]) -> Optional[datetime.datetime]:
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(s)
    except (ValueError, TypeError):
        return None
