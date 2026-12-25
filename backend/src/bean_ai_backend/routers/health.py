from fastapi import APIRouter

from ..core.config import model_registry

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "model": model_registry.default}
