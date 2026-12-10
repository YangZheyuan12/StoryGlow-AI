from fastapi import APIRouter

from app.api.v1.accounts import auth_router, community_router, me_router
from app.api.v1.conversations import router as conversations_router

router = APIRouter(prefix="/api/v1")
router.include_router(auth_router)
router.include_router(me_router)
router.include_router(conversations_router)
router.include_router(community_router)
