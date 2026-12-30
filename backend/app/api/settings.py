import json
import platform
import re
import shutil
import subprocess
from importlib.metadata import PackageNotFoundError, version

from fastapi import APIRouter, HTTPException

from ..schemas import SettingsUpdate
from ..services import model_catalog
from ..services.components import maintenance
from ..services.uvr import command as uvr_command
from ..services.uvr import device_info as uvr_device_info
from ..services.separation import load_settings, save_settings
from ..services.storage import ROOT_DIR, STORAGE_DIR

router = APIRouter(prefix="/api/settings", tags=["settings"])


def package_version(package: str) -> str:
    try:
        return version(package)
    except PackageNotFoundError:
        return "not-installed"


def node_version(package: str) -> str:
    try:
        data = json.loads(
            (ROOT_DIR / "node_modules" / package / "package.json").read_text(encoding="utf-8")
        )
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
        "uvr6": "configured" if shutil.which(uvr_command()[0]) else "not-installed",
        "uvr_device": uvr_device_info(),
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
        return save_settings(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/resources")
def resources() -> dict:
    import psutil

    ram = psutil.virtual_memory()
    data = {
        "cpu": psutil.cpu_percent(),
        "ram": ram.percent,
        "free_gib": round(shutil.disk_usage(STORAGE_DIR).free / 2**30, 1),
    }
    if tool := shutil.which("nvidia-smi"):
        try:
            result = subprocess.check_output(
                [
                    tool,
                    "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                text=True,
                timeout=2,
                stderr=subprocess.DEVNULL,
            )
            data["gpu"] = [line.split(", ") for line in result.splitlines()]
        except (OSError, subprocess.SubprocessError):
            pass
    return data


@router.get("/models")
def models() -> dict:
    return model_catalog.catalog()


@router.post("/models/{key}")
def install_model(key: str) -> dict:
    if not maintenance.acquire(blocking=False):
        raise HTTPException(409, "Wait for component or model maintenance to finish.")
    try:
        return model_catalog.install_with_progress(key, _install_model)
    finally:
        maintenance.release()


@router.get("/models/progress")
def model_progress() -> dict | None:
    return model_catalog.transfer_status()


def _install_model(key: str):
    pinned = key in model_catalog.MODELS
    if not pinned and not re.fullmatch(r"[0-9a-f]{24}", key):
        raise HTTPException(404, "Unknown model")
    if not model_catalog.managed():
        raise HTTPException(409, "The project-managed UVR installation is required")
    try:
        if pinned:
            model_catalog.install(key)
            return model_catalog.catalog()
        result = model_catalog.install_catalog_model(key)
    except FileExistsError as exc:
        raise HTTPException(409, "File already exists. Refresh the model list.") from exc
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise HTTPException(502, "Could not download and verify the model.") from exc
    if "error" in result:
        raise HTTPException(result["status"], result["error"])
    return model_catalog.catalog(result["models"])
