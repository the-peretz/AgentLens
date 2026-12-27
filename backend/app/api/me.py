from fastapi import APIRouter, Depends

from app.config import get_settings
from app.viewer import Viewer, get_viewer

router = APIRouter(prefix="/api", tags=["me"])


@router.get("/me")
def me(viewer: Viewer = Depends(get_viewer)) -> dict:
    return {
        "email": viewer.email,
        "demo": get_settings().agentlens_demo,
        "is_admin": viewer.is_admin,
        "is_security": viewer.is_security,
    }
