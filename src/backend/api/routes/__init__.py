from fastapi import APIRouter

from src.backend.api.deps import get_app_settings
from src.backend.api.routes.admin import router as admin_router
from src.backend.api.routes.auth import router as auth_router
from src.backend.api.routes.bookings import router as bookings_router
from src.backend.api.routes.handoffs import router as handoffs_router
from src.backend.api.routes.health import router as health_router
from src.backend.api.routes.hitl import router as hitl_router
from src.backend.api.routes.livekit import router as livekit_router
from src.backend.api.routes.maps import route_router as maps_route_router
from src.backend.api.routes.maps import router as maps_router
from src.backend.api.routes.policies import router as policies_router
from src.backend.api.routes.quotes import router as quotes_router
from src.backend.api.routes.sessions import router as sessions_router
from src.backend.api.routes.settings import router as settings_router
from src.backend.api.routes.trips import router as trips_router
from src.backend.api.routes.vehicles import router as vehicles_router
from src.voice_agent.config import get_livekit_voice_settings

router = APIRouter()

router.include_router(auth_router)
router.include_router(admin_router)
router.include_router(sessions_router)
router.include_router(bookings_router)
router.include_router(handoffs_router)
router.include_router(hitl_router)
router.include_router(livekit_router)
router.include_router(policies_router)
router.include_router(quotes_router)
router.include_router(trips_router)
router.include_router(vehicles_router)
router.include_router(settings_router)
router.include_router(maps_router)
router.include_router(maps_route_router)


@router.get("/status")
async def agent_status():
    """Agent readiness and language-understanding configuration."""
    settings = get_app_settings()
    livekit_settings = get_livekit_voice_settings()
    llm_ready = settings.agent_llm_enabled and bool(settings.llm_api_key_for(settings.agent_llm_base_url))
    return {
        "status": "ready",
        "agent": "AloSM conversation engine",
        "llm_enabled": settings.agent_llm_enabled,
        "llm_provider": settings.agent_llm_provider,
        "llm_model": settings.agent_llm_model,
        "understanding_mode": "openai" if llm_ready else "rules",
        "conversation_backend": "engine",
        "livekit_configured": not livekit_settings.configuration_errors(),
        "livekit_agent_name": livekit_settings.livekit_agent_name,
        "livekit_stt_model": livekit_settings.livekit_stt_model,
        "livekit_llm_model": livekit_settings.livekit_llm_model,
        "livekit_tts_model": livekit_settings.livekit_tts_model,
    }


__all__ = ["health_router", "router"]
