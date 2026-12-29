import shutil
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import models  # noqa: F401 - register all tables before database initialization
from .api.jobs import router as jobs_router
from .api.playback import router as playback_router
from .api.recordings import router as recordings_router
from .api.search import router as search_router
from .api.settings import router as settings_router
from .database import SessionLocal, initialize_database
from .services.storage import ROOT_DIR, STORAGE_DIR, ensure_storage
from .workers.jobs import JobManager


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_storage()
    initialize_database()
    manager = JobManager()
    app.state.job_manager = manager
    await manager.start()
    try:
        yield
    finally:
        await manager.stop()


app = FastAPI(title="AIO Karaoke API", version="0.2.0", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
app.add_middleware(
    CORSMiddleware,
    allow_origins=("http://localhost:3000", "http://127.0.0.1:3000"),
    allow_methods=("*",),
    allow_headers=("*",),
)
app.include_router(search_router)
app.include_router(recordings_router)
app.include_router(jobs_router)
app.include_router(playback_router)
app.include_router(settings_router)


@app.get("/api/health", tags=["health"])
def health() -> dict[str, object]:
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "database": "connected",
        "storage": str(STORAGE_DIR),
        "ffmpeg_available": shutil.which("ffmpeg") is not None,
        "ffprobe_available": shutil.which("ffprobe") is not None,
    }


# Register last so API and WebSocket routes always win.
if (ROOT_DIR / "out" / "index.html").is_file():
    app.mount("/", StaticFiles(directory=ROOT_DIR / "out", html=True), name="studio")
