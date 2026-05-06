# Scan checkpoint logic — progress written to DB after each job so failure never loses work.
# Resume scanning from cursor position on restart.

from typing import Optional


class CheckpointService:
    async def save(self, db, scan_id: int, cursor: int, status: str = "in_progress"):
        from models.scan import Scan
        scan = await db.get(Scan, scan_id)
        if scan:
            scan.cursor = cursor
            scan.status = status
            await db.commit()

    async def load(self, db, scan_id: int) -> Optional[dict]:
        from models.scan import Scan
        scan = await db.get(Scan, scan_id)
        if scan:
            return {"cursor": scan.cursor, "status": scan.status}
        return None
