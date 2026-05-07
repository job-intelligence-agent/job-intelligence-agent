"""
Resume agent — full implementation.

Responsibilities:
  - Extract text from PDF or DOCX
  - Scrub PII before any LLM call (enforced by preflight)
  - Call LLM to extract structured profile
  - Cache result permanently (until new resume uploaded)
  - Deduplicate via file hash — never re-parse the same resume twice
"""
import hashlib
import io
import json
import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from agents.base_agent import BaseAgent, AgentError, ValidationError
from models.resume import Resume
from services.pii_scrubber import scrub, assert_no_pii
from services.cache import (
    get as cache_get,
    set as cache_set,
    make_cache_key,
    content_key,
    prompt_version_hash,
)
from config import settings

# ---------------------------------------------------------------------------
# Prompt — versioned. Change wording → new prompt_version_hash → cache miss.
# ---------------------------------------------------------------------------

EXTRACTION_SYSTEM = """You are a resume parser. Extract structured professional information.
Return only valid JSON. Do not include PII (names, emails, phones, addresses).
Be precise — extract only what is explicitly stated, never infer or fabricate."""

EXTRACTION_PROMPT = """Extract structured data from this resume text.

Return a JSON object with exactly these fields:
{{
  "title": "most recent or current job title (string)",
  "skills": ["list", "of", "technical", "skills", "tools", "languages", "frameworks"],
  "years_experience": <total years of professional experience as integer>,
  "education": "highest degree and field, e.g. B.S. Computer Science",
  "companies": ["list", "of", "company", "names"],
  "certifications": ["list", "of", "certifications", "if any"],
  "project_descriptions": ["brief 1-sentence summary of each notable project"]
}}

Rules:
- skills: extract only technical skills (tools, languages, frameworks, platforms). No soft skills.
- years_experience: calculate from earliest job start to present. If unclear, estimate conservatively.
- certifications: empty list if none mentioned.
- project_descriptions: empty list if no projects mentioned.
- All list fields must be lists, never null.

Resume text:
{resume_text}"""

_PROMPT_HASH = prompt_version_hash(EXTRACTION_PROMPT)

# ---------------------------------------------------------------------------
# Role suggestion prompt — Option C
# ---------------------------------------------------------------------------

ROLE_SUGGEST_SYSTEM = """You are a career advisor. Suggest job roles a candidate is qualified for.
Return only valid JSON. Be specific and realistic — only suggest roles the profile genuinely supports."""

ROLE_SUGGEST_PROMPT = """Based on this professional profile, suggest exactly 3 job roles this person could target next.

Profile:
- Current title: {title}
- Skills: {skills}
- Years of experience: {years_experience}
- Education: {education}
- Certifications: {certifications}

Return a JSON array with exactly 3 objects:
[
  {{
    "role": "exact job title to search for",
    "rationale": "1-2 sentences explaining why this fits their background",
    "confidence": "high" or "medium"
  }}
]

Rules:
- Suggest roles that are realistic next steps given their background
- Make role titles specific enough to be useful as job search queries
- Order from best fit to stretch goal
- No soft-skill roles, no management unless their profile supports it
- Return raw JSON only, no markdown"""

_ROLE_SUGGEST_PROMPT_HASH = prompt_version_hash(ROLE_SUGGEST_PROMPT)


class ResumeAgent(BaseAgent):
    agent_name = "resume"

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    async def run(
        self,
        file_bytes: bytes,
        filename: str,
        db: AsyncSession,
    ) -> dict:
        """
        Parse a resume file. Returns structured profile dict.
        Stores raw text + parsed profile in DB. Never re-parses same file.

        Args:
            file_bytes: raw bytes of the uploaded PDF or DOCX
            filename:   original filename (used to detect format)
            db:         async DB session
        """
        # Step 1: compute file hash for dedup
        file_hash = hashlib.sha256(file_bytes).hexdigest()

        # Step 2: check if already parsed (same file hash)
        existing = await self._lookup_by_hash(db, file_hash)
        if existing and existing.parsed_profile_json:
            cached_model = existing.model_name
            cached_prompt = existing.prompt_version_hash
            if cached_model == settings.LLM_MODEL and cached_prompt == _PROMPT_HASH:
                self.logger.info(
                    "resume_cache_hit",
                    file_hash=file_hash[:12],
                    parsed_at=str(existing.parsed_at),
                )
                return json.loads(existing.parsed_profile_json)

        # Step 3: extract raw text
        raw_text = self._extract_text(file_bytes, filename)

        # Step 4: validate raw text is usable (before scrub)
        if len(raw_text) < 100:
            raise AgentError(
                "Resume text is too short — likely a scanned image or empty file. "
                "Upload a text-based PDF or DOCX."
            )

        # Step 5: scrub PII
        scrub_result = scrub(raw_text)
        scrubbed_text = scrub_result.scrubbed_text
        self.logger.info(
            "pii_scrubbed",
            redactions=scrub_result.redactions,
            file_hash=file_hash[:12],
        )

        # Post-scrub double-check (hallucination guard layer)
        pii_warning = assert_no_pii(scrubbed_text)
        if pii_warning:
            self.logger.warning("pii_residual_detected", warning=pii_warning)

        # Step 6: preflight again with scrubbed flag
        self.preflight("parse", {
            "pii_scrubbed": True,
            "resume_text_length": len(scrubbed_text),
        })

        # Step 7: call LLM
        profile = await self._extract_profile(scrubbed_text)

        # Step 8: validate output + hallucination guard against scrubbed source
        self.validate(profile, source_text=scrubbed_text)

        # Step 9: persist to DB
        resume_record = await self._upsert_resume(
            db=db,
            file_hash=file_hash,
            raw_text=raw_text,
            profile=profile,
        )

        self.logger.info(
            "resume_parsed",
            resume_id=resume_record.id,
            file_hash=file_hash[:12],
            title=profile.get("title"),
            skills_count=len(profile.get("skills", [])),
            **self.usage,
        )

        return profile

    # ------------------------------------------------------------------
    # Text extraction
    # ------------------------------------------------------------------

    def _extract_text(self, file_bytes: bytes, filename: str) -> str:
        suffix = Path(filename).suffix.lower()

        if suffix == ".pdf":
            return self._extract_pdf(file_bytes)
        elif suffix in (".docx", ".doc"):
            return self._extract_docx(file_bytes)
        else:
            raise AgentError(
                f"Unsupported file type: '{suffix}'. Upload a PDF or DOCX file."
            )

    def _extract_pdf(self, file_bytes: bytes) -> str:
        try:
            import pdfplumber
        except ImportError:
            raise AgentError("pdfplumber not installed — cannot parse PDF")

        text_parts = []
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text_parts.append(page_text)

        text = "\n".join(text_parts).strip()
        if not text:
            raise AgentError(
                "PDF appears to be a scanned image (no text layer). "
                "Please upload a text-based PDF or DOCX."
            )
        return text

    def _extract_docx(self, file_bytes: bytes) -> str:
        try:
            from docx import Document
        except ImportError:
            raise AgentError("python-docx not installed — cannot parse DOCX")

        doc = Document(io.BytesIO(file_bytes))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        text = "\n".join(paragraphs).strip()
        if not text:
            raise AgentError("DOCX file appears to be empty.")
        return text

    # ------------------------------------------------------------------
    # Role suggestions (Option C)
    # ------------------------------------------------------------------

    async def suggest_roles(self, profile: dict, db: AsyncSession) -> list[dict]:
        """
        Infer 2-3 plausible target roles from the parsed resume profile.
        Cached for 14 days per (profile_hash, prompt_version).
        """
        cache_key = make_cache_key(
            "role_suggestions",
            content_key(json.dumps(profile, sort_keys=True)),
        )
        cached = await cache_get(db, cache_key, settings.LLM_MODEL, _ROLE_SUGGEST_PROMPT_HASH)
        if cached:
            self.logger.info("role_suggestions_cache_hit")
            return json.loads(cached)

        messages = [
            {"role": "system", "content": ROLE_SUGGEST_SYSTEM},
            {
                "role": "user",
                "content": ROLE_SUGGEST_PROMPT.format(
                    title=profile.get("title", "Unknown"),
                    skills=", ".join(profile.get("skills", [])[:20]),
                    years_experience=profile.get("years_experience", 0),
                    education=profile.get("education", "Not specified"),
                    certifications=", ".join(profile.get("certifications", [])) or "None",
                ),
            },
        ]

        raw, _ = await self.llm_call(
            messages=messages,
            operation="role_suggest",
            temperature=0.4,
            max_tokens=600,
            role="resume_parser",
        )

        suggestions = self.parse_json(raw)
        if not isinstance(suggestions, list):
            suggestions = []

        # Normalise and cap at 3
        result = []
        for s in suggestions[:3]:
            if isinstance(s, dict) and s.get("role"):
                result.append({
                    "role": str(s["role"]),
                    "rationale": str(s.get("rationale", "")),
                    "confidence": s.get("confidence", "medium"),
                })

        await cache_set(
            db, cache_key, settings.LLM_MODEL, _ROLE_SUGGEST_PROMPT_HASH,
            json.dumps(result), ttl_days=14,
        )

        self.logger.info("role_suggestions_generated", count=len(result))
        return result

    # ------------------------------------------------------------------
    # LLM extraction
    # ------------------------------------------------------------------

    async def _extract_profile(self, scrubbed_text: str) -> dict:
        messages = [
            {"role": "system", "content": EXTRACTION_SYSTEM},
            {
                "role": "user",
                "content": EXTRACTION_PROMPT.format(resume_text=scrubbed_text),
            },
        ]

        raw, tokens = await self.llm_call(
            messages=messages,
            operation="resume_parse",
            temperature=0.1,   # low temp — factual extraction
            max_tokens=1500,
            role="resume_parser",
        )

        profile = self.parse_json(raw)

        # Normalise: ensure all list fields are actually lists
        for list_field in ("skills", "companies", "certifications", "project_descriptions"):
            if not isinstance(profile.get(list_field), list):
                profile[list_field] = []

        # Normalise: years_experience must be int
        try:
            profile["years_experience"] = int(profile.get("years_experience") or 0)
        except (TypeError, ValueError):
            profile["years_experience"] = 0

        return profile

    # ------------------------------------------------------------------
    # DB operations
    # ------------------------------------------------------------------

    async def _lookup_by_hash(
        self, db: AsyncSession, file_hash: str
    ) -> Optional[Resume]:
        result = await db.execute(
            select(Resume).where(Resume.file_hash == file_hash)
        )
        return result.scalar_one_or_none()

    async def _upsert_resume(
        self,
        db: AsyncSession,
        file_hash: str,
        raw_text: str,
        profile: dict,
    ) -> Resume:
        existing = await self._lookup_by_hash(db, file_hash)

        if existing:
            existing.parsed_profile_json = json.dumps(profile)
            existing.model_name = settings.LLM_MODEL
            existing.prompt_version_hash = _PROMPT_HASH
            existing.parsed_at = datetime.datetime.utcnow()
            await db.commit()
            await db.refresh(existing)
            return existing

        resume = Resume(
            file_hash=file_hash,
            raw_text_local_only=raw_text,
            parsed_profile_json=json.dumps(profile),
            model_name=settings.LLM_MODEL,
            prompt_version_hash=_PROMPT_HASH,
            parsed_at=datetime.datetime.utcnow(),
        )
        db.add(resume)
        await db.commit()
        await db.refresh(resume)
        return resume
