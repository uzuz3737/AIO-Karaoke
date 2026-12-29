import json
import platform
import shutil
import subprocess
from importlib.metadata import PackageNotFoundError, version

from fastapi import APIRouter, HTTPException

from ..schemas import SettingsUpdate
from ..services.separation import load_settings, save_settings
from ..services.storage import ROOT_DIR

router = APIRouter(prefix="/api/settings", tags=["settings"])


def package_version(package: str) -> str:
    try:
        return version(package)
    except PackageNotFoundError:
        return "not-installed"


def node_version(package: str) -> str:
    try:
        data = json.loads((ROOT_DIR / "node_modules" / package / "package.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "not-installed"
    if not isinstance(data, dict):
        return "not-installed"
    return str(data.get("version", "unknown"))


def tool_version(tool: str) -> str:
    executable = shutil.which(tool)
    if executable is None:
        return "not-installed"
    try:
        result = subprocess.run(
            [executable, "-version"], capture_output=True, text=True, timeout=5, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    if result.returncode != 0:
        return "unknown"
    lines = (result.stdout or result.stderr).strip().splitlines()
    return lines[0] if lines else "unknown"


def system_info() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "pytorch": package_version("torch"),
        "melband_roformer": package_version("melband-roformer-infer"),
        "fastapi": package_version("fastapi"),
        "sqlalchemy": package_version("sqlalchemy"),
        "pydantic": package_version("pydantic"),
        "uvicorn": package_version("uvicorn"),
        "yt_dlp": package_version("yt-dlp"),
        "ffmpeg": tool_version("ffmpeg"),
        "ffprobe": tool_version("ffprobe"),
        "nextjs": node_version("next"),
        "react": node_version("react"),
        "typescript": node_version("typescript"),
    }


@router.get("")
def get_settings() -> dict[str, object]:
    return {**load_settings(), "info": system_info()}


@router.put("")
def update_settings(payload: SettingsUpdate) -> dict[str, str]:
    try:
        return save_settings(payload.model_name, payload.device)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
