from fastapi import APIRouter

router = APIRouter()


@router.get("/scans")
async def list_scans():
    # TODO: list all past scans from DB
    return []


@router.get("/velocity")
async def get_velocity():
    # TODO: skill frequency over time from SkillHistory
    return []


@router.get("/drift")
async def get_drift():
    # TODO: resume drift score over time
    return {}
