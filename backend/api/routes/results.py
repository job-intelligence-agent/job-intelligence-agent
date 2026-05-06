from fastapi import APIRouter
from typing import List
from api.schemas import JobCard, SkillResult

router = APIRouter()


@router.get("/{scan_id}/jobs", response_model=List[JobCard])
async def get_jobs(scan_id: int, page: int = 1, page_size: int = 20):
    # TODO: paginated job cards from DB for this scan
    return []


@router.get("/{scan_id}/frequency", response_model=List[SkillResult])
async def get_frequency(scan_id: int):
    # TODO: skill frequency results for this scan
    return []


@router.get("/{scan_id}/displacement")
async def get_displacement(scan_id: int):
    # TODO: quadrant matrix + irreplaceability scores
    return []


@router.get("/{scan_id}/gaps")
async def get_gaps(scan_id: int):
    # TODO: gap analysis + bridge recommendations
    return {}
