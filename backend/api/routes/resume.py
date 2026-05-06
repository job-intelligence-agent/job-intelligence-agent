from fastapi import APIRouter, UploadFile, File, HTTPException
from api.schemas import ResumeProfile

router = APIRouter()


@router.post("/upload")
async def upload_resume(file: UploadFile = File(...)):
    # TODO: parse PDF/DOCX, scrub PII, run resume agent, cache result
    return {"status": "accepted", "filename": file.filename}


@router.get("/profile", response_model=ResumeProfile)
async def get_profile():
    # TODO: return cached parsed profile from DB
    raise HTTPException(status_code=404, detail="No resume uploaded yet")


@router.delete("")
async def delete_resume():
    # TODO: clear resume + parsed profile from DB
    return {"status": "cleared"}
