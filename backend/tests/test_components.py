import asyncio
import json
from pathlib import Path
from threading import Event
import time

from fastapi.testclient import TestClient

from app.main import app
from app.services import components


def test_onboarding_and_component_operations(tmp_path, monkeypatch):
    installed = set()
    calls = []
    allow_completion = Event()
    monkeypatch.setattr(components, "STORAGE_DIR", tmp_path / "storage")
    monkeypatch.setattr(components, "ROOT_DIR", tmp_path)

    class Process:
        returncode = None

        async def wait(self):
            while not allow_completion.is_set():
                await asyncio.sleep(.01)
            if self.returncode is None:
                action, name = calls[-1][-2:]
                if action == "install":
                    installed.add(name)
                else:
                    installed.remove(name)
                self.returncode = 0
            return self.returncode

    async def spawn(*args, **kwargs):
        assert kwargs["cwd"] == tmp_path
        calls.append(args)
        if args[-2:] == ("install", "media"):
            progress = Path(kwargs["env"]["KARAOKE_COMPONENT_PROGRESS"])
            progress.write_text(json.dumps({
                "phase": "download", "asset": "fixture.tar.gz", "downloaded": 8, "total": 32,
            }), encoding="utf-8")
        return Process()

    def rows():
        return [
            dict(id=name, installed=name in installed, managed=name in installed,
                 supported=True, external=False, active=name in installed)
            for name in components.COMPONENTS
        ]

    monkeypatch.setattr(components.asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(components, "status_rows", rows)
    monkeypatch.setattr("app.api.components.status_rows", rows)
    monkeypatch.setattr(components, "enable_media_path", lambda: None)

    def until_complete(client):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            status = client.get("/api/components").json()
            if status["operation"]["state"] != "running":
                return status["operation"]
            time.sleep(.03)
        raise AssertionError("Component operation did not finish")

    with TestClient(app) as client:
        assert not client.get("/api/components").json()["initialized"]
        route = "/api/components/operations"
        payload = {"action": "install", "components": ["media", "asr"]}
        assert client.post(route, json=payload, headers={"Origin": "https://example.com"}).status_code == 403
        assert client.post(route, json=dict(payload, components=["../../storage"])).status_code == 422
        assert client.post(route, json=payload).status_code == 202
        assert client.post("/api/jobs", json={}).status_code == 409
        assert client.put("/api/components/setup").status_code == 409
        for _ in range(100):
            operation = client.get("/api/components").json()["operation"]
            if "progress" in operation:
                break
            time.sleep(.01)
        allow_completion.set()
        assert operation["progress"] == {
            "phase": "download", "asset": "fixture.tar.gz", "downloaded": 8, "total": 32,
        }
        assert operation["current"] == "media" and operation["elapsed_seconds"] >= 0
        assert until_complete(client)["completed"] == ["media", "asr"]
        assert client.put("/api/components/setup").json() == {"initialized": True}
        assert client.get("/api/components").json()["initialized"]
        assert client.post(route, json={"action": "remove", "components": ["asr"]}).status_code == 202
        assert until_complete(client)["state"] == "completed"
        assert installed == {"media"}
        assert client.post(route, json={"action": "remove", "components": ["uvr"]}).status_code == 409
        assert [call[-2:] for call in calls] == [
            ("install", "media"), ("install", "asr"), ("remove", "asr"),
        ]
        assert all(call[1:3] == ("-m", "scripts.component_setup") for call in calls)


def test_removing_managed_asr_keeps_cached_models(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts.component_setup import asr_python, manage

    python = asr_python(tmp_path)
    python.parent.mkdir(parents=True)
    python.touch()
    model = tmp_path / "models/asr/weights"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"fixture")
    manage(tmp_path, "remove", "asr")
    assert not python.parents[1].exists()
    assert model.read_bytes() == b"fixture"


def test_managed_whisper_cuda_runtime_installs_and_removes_separately(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts import component_setup

    monkeypatch.setattr(component_setup.local_tools, "target", lambda: "linux-x64")
    asr_python = component_setup.asr_python(tmp_path)

    def install_asr(root):
        asr_python.parent.mkdir(parents=True, exist_ok=True)
        asr_python.touch()

    def install_packages(root, python, *args, phase):
        assert root == tmp_path and python == asr_python
        if phase == "asr_cuda":
            target = args[args.index("--target") + 1]
            assert any(arg.startswith("nvidia-cublas-cu12") for arg in args if isinstance(arg, str))
            (target / "nvidia/cublas/lib").mkdir(parents=True)

    monkeypatch.setattr(component_setup, "install_asr", install_asr)
    monkeypatch.setattr(component_setup.python_packages, "install", install_packages)
    component_setup.manage(tmp_path, "install", "asr-cuda")
    target = component_setup.component_folder(tmp_path, "asr-cuda")
    assert (target / ".ready").is_file()
    assert (target / "nvidia/cublas/lib").is_dir()
    component_setup.manage(tmp_path, "remove", "asr-cuda")
    assert asr_python.is_file() and not target.exists()
