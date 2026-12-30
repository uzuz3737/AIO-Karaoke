import os
import re
import shutil
from contextlib import asynccontextmanager
from ipaddress import ip_address

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import models  # noqa: F401 - register all tables before database initialization
from .api.components import router as components_router
from .api.jobs import router as jobs_router
from .api.lyrics import router as lyrics_router
from .api.playback import router as playback_router
from .api.recordings import router as recordings_router
from .api.search import router as search_router
from .api.settings import router as settings_router
from .database import SessionLocal, initialize_database
from .services.components import ComponentManager, enable_media_path
from .services.storage import ROOT_DIR, STORAGE_DIR, ensure_storage
from .workers.jobs import JobManager


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_storage()
    enable_media_path()
    initialize_database()
    manager = JobManager()
    app.state.job_manager = manager
    app.state.components = ComponentManager()
    await manager.start()
    try:
        yield
    finally:
        await app.state.components.stop()
        await manager.stop()


class StudioHostMiddleware:
    """Accept the configured name and the actual destination IP, including IPv6."""

    def __init__(self, app: ASGIApp, bind_host: str):
        self.app = app
        self.hosts = {"localhost", "127.0.0.1", "[::1]"}
        self.wildcard = bind_host in ("0.0.0.0", "::")
        if not self.wildcard:
            self.hosts.add(f"[{bind_host}]" if ":" in bind_host else bind_host)

    def accepts(self, scope: Scope) -> bool:
        hosts = Headers(scope=scope).getlist("host")
        if len(hosts) != 1:
            return False
        host = re.sub(r":[0-9]+$", "", hosts[0].lower())
        if host in self.hosts:
            return True
        # Uvicorn supplies the socket's local address even on a wildcard bind.
        server = scope.get("server")
        if not self.wildcard or not server:
            return False
        try:
            address = ip_address(server[0])
        except ValueError:
            return False
        return host == (f"[{address}]" if address.version == 6 else str(address))

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] not in ("http", "websocket") or self.accepts(scope):
            await self.app(scope, receive, send)
        elif scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        else:
            await PlainTextResponse("Invalid host header", status_code=400)(scope, receive, send)


app = FastAPI(title="AIO Karaoke API", version="0.2.0", lifespan=lifespan)
app.add_middleware(StudioHostMiddleware, bind_host=os.getenv("KARAOKE_BIND_HOST", "127.0.0.1"))
app.add_middleware(
    CORSMiddleware,
    allow_origins=("http://localhost:3000", "http://127.0.0.1:3000"),
    allow_methods=("*",),
    allow_headers=("*",),
)
app.include_router(components_router)
app.include_router(search_router)
app.include_router(recordings_router)
app.include_router(jobs_router)
app.include_router(lyrics_router)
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
