"""Headless UVR entry point for the project-managed environment."""

from importlib.metadata import PackageNotFoundError, version
import json
import sys
from pathlib import Path


def attach_progress(cli, path: Path) -> None:
    """Forward the managed CLI's per-file percentage to the studio poller."""
    class StudioReporter(cli.ConsoleReporter):
        last_percent = None

        def on_progress(self, value):
            super().on_progress(value)
            percent = max(0, min(100, int(value)))
            if self.last_percent == percent:
                return
            temporary = path.with_suffix(".tmp")
            try:
                temporary.write_text(
                    json.dumps({"phase": "inferring", "percent": percent}),
                    encoding="utf8",
                )
                temporary.replace(path)
                self.last_percent = percent
            except OSError:
                # Optional progress updates must not interrupt a separation.
                pass

    cli.ConsoleReporter = StudioReporter


if __name__ == "__main__":
    import os

    root = Path(__file__).resolve().parents[1]
    os.environ.setdefault("UVR_MODELS_DIR", str(root / "models/uvr6"))
    os.environ.setdefault("UVR_USER_DATA_DIR", str(root / "runtime/uvr6"))

    import onnxruntime

    onnxruntime.disable_telemetry_events()

    # PyTorch and ORT share CUDA and cuDNN libraries in the managed NVIDIA build.
    # Keep the default CPU/Apple installations on the original import path.
    if sys.argv[1:2] == ["separate"] and "--cpu" not in sys.argv:
        try:
            version("onnxruntime-gpu")
        except PackageNotFoundError:
            pass
        else:
            import torch  # noqa: F401  Load bundled CUDA/cuDNN before the ORT session.

    from uvr6 import cli

    if sys.argv[1:2] == ["separate"] and "--output" in sys.argv:
        folder = Path(sys.argv[sys.argv.index("--output") + 1])
        attach_progress(cli, folder / ".separation-progress.json")
    raise SystemExit(cli.main())
