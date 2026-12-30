"""Headless UVR entry point for the project-managed environment."""

if __name__ == "__main__":
    import os
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    os.environ.setdefault("UVR_MODELS_DIR", str(root / "models/uvr6"))
    os.environ.setdefault("UVR_USER_DATA_DIR", str(root / "runtime/uvr6"))

    import onnxruntime

    onnxruntime.disable_telemetry_events()

    from uvr6.cli import main

    raise SystemExit(main())
