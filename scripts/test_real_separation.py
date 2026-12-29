"""Manual opt-in test; install requirements-ml.txt and allow the checkpoint download first."""

import asyncio
import shutil
import sys
import tempfile
import wave
from pathlib import Path

from local_tools import configure

ROOT = Path(__file__).resolve().parents[1]
configure(ROOT)
sys.path.insert(0, str(ROOT / "backend"))

from app.services.audio import AudioService
from app.services.separation import SeparationService


def make_source(path: Path) -> None:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(44100)
        output.writeframes(b"\x00\x00\x00\x00" * 44100)


async def main() -> None:
    with tempfile.TemporaryDirectory(prefix="karaoke-real-separation-") as temporary:
        root = Path(temporary)
        source = root / "source.wav"
        normalized = root / "normalized.wav"
        make_source(source)
        audio = AudioService()
        await audio.normalize(source, normalized)
        input_dir = root / "input"
        output_dir = root / "output"
        input_dir.mkdir()
        shutil.copyfile(normalized, input_dir / "mixture.wav")
        service = SeparationService()
        try:
            manifest = await service.separate(input_dir, output_dir)
        finally:
            await service.close()
        names = {entry["output_id"].lower() for entry in manifest}
        assert {"vocals", "instrumental"} <= names, manifest
        for entry in manifest:
            if entry["output_id"].lower() in {"vocals", "instrumental"}:
                info = await audio.probe(Path(entry["output_path"]))
                assert info.duration > 0 and info.sample_rate == 44100
                print(f"Verified {entry['output_id']}: {entry['output_path']}")
        print(f"Model: {service.model_name} ({service.model_version}), device: {service.device}")


if __name__ == "__main__":
    asyncio.run(main())
