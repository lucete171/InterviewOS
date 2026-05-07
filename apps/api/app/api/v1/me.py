from fastapi import APIRouter, Depends

from app.core.deps import auth_context
from app.core.security import AuthContext
from app.models.schemas import MeResponse

router = APIRouter(tags=["me"])


@router.get("/me", response_model=MeResponse)
async def me(auth: AuthContext = Depends(auth_context)) -> MeResponse:
    return MeResponse(user_id=auth.user_id, email=auth.email)
