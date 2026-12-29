from fastapi import APIRouter, HTTPException, Query

from ..schemas import SearchResult
from ..services.errors import YouTubeError
from ..services.youtube import get_youtube_service

router = APIRouter(prefix="/api/search", tags=["search"])


@router.get("", response_model=list[SearchResult])
def search(q: str = Query(min_length=1)) -> list[dict]:
    try:
        return get_youtube_service().search(q)
    except YouTubeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
