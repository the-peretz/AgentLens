from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.config import get_settings
from app.services.diagnostics import diagnostics_summary
from app.viewer import Viewer, get_viewer


def require_workspace_admin(viewer: Viewer = Depends(get_viewer)) -> None:
    if not viewer.is_admin or get_settings().agentlens_demo:
        raise HTTPException(403, "Self-hosted admin only")


router = APIRouter(
    prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_workspace_admin)]
)


@router.get("/diagnostics")
def diagnostics(db: Session = Depends(get_db)) -> dict:
    return diagnostics_summary(db, get_settings())
