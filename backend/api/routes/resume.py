import json
from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from database import get_db
from models.resume import Resume
from agents.resume_agent import ResumeAgent
from agents.base_agent import AgentError, ValidationError
from api.schemas import ResumeProfile

router = APIRouter()

_MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


@router.post("/upload")
async def upload_resume(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    if file.content_type not in (
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/msword",
    ):
        raise HTTPException(
            status_code=415,
            detail="Only PDF and DOCX files are accepted.",
        )

    file_bytes = await file.read()
    if len(file_bytes) > _MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="File too large (max 10 MB).")
    if len(file_bytes) == 0:
        raise HTTPException(status_code=400, detail="File is empty.")

    try:
        agent = ResumeAgent()
        profile = await agent.run(
            file_bytes=file_bytes,
            filename=file.filename or "resume.pdf",
            db=db,
        )
    except AgentError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except ValidationError as e:
        raise HTTPException(status_code=422, detail=str(e))

    return {"status": "parsed", "profile": profile, **agent.usage}


@router.get("/role-suggestions")
async def get_role_suggestions(db: AsyncSession = Depends(get_db)):
    """
    Infer 2-3 target roles from the latest parsed resume (Option C).
    Cached 14 days. Returns empty list if no resume uploaded yet.
    """
    result = await db.execute(
        select(Resume)
        .where(Resume.parsed_profile_json.isnot(None))
        .order_by(Resume.parsed_at.desc())
        .limit(1)
    )
    resume = result.scalar_one_or_none()
    if not resume:
        raise HTTPException(status_code=404, detail="No resume uploaded yet.")

    try:
        profile = json.loads(resume.parsed_profile_json)
    except (json.JSONDecodeError, TypeError):
        raise HTTPException(status_code=422, detail="Resume profile is malformed.")

    try:
        agent = ResumeAgent()
        suggestions = await agent.suggest_roles(profile=profile, db=db)
    except AgentError as e:
        raise HTTPException(status_code=422, detail=str(e))

    return {"suggestions": suggestions}


@router.get("/profile", response_model=ResumeProfile)
async def get_profile(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Resume)
        .where(Resume.parsed_profile_json.isnot(None))
        .order_by(Resume.parsed_at.desc())
        .limit(1)
    )
    resume = result.scalar_one_or_none()
    if not resume:
        raise HTTPException(status_code=404, detail="No resume uploaded yet.")

    profile = json.loads(resume.parsed_profile_json)
    return ResumeProfile(**profile)


@router.delete("")
async def delete_resume(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Resume).order_by(Resume.uploaded_at.desc()).limit(1))
    resume = result.scalar_one_or_none()
    if resume:
        await db.delete(resume)
        await db.commit()
    return {"status": "cleared"}
