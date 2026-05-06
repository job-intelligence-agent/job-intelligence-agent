from fastapi import APIRouter
from api.schemas import ScanEstimateResponse, ScanStartRequest, ScanStatusResponse
from services.token_estimator import estimate

router = APIRouter()


@router.get("/estimate", response_model=ScanEstimateResponse)
async def get_estimate(tier: int = 50):
    return estimate(tier)


@router.post("/start")
async def start_scan(req: ScanStartRequest):
    # TODO: create Scan record, dispatch to orchestrator via Celery
    return {"scan_id": 1, "status": "pending"}


@router.get("/{scan_id}/status", response_model=ScanStatusResponse)
async def get_status(scan_id: int):
    # TODO: fetch Scan from DB and return status
    return {"scan_id": scan_id, "status": "pending", "cursor": 0, "total_jobs_processed": 0, "cost_usd_actual": None}


@router.post("/{scan_id}/cancel")
async def cancel_scan(scan_id: int):
    # TODO: signal Celery task to stop, save checkpoint
    return {"status": "cancelling"}
