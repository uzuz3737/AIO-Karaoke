"""Read the installed UVR release's Download Center and install compatible models."""

import hashlib
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from uvr6 import constants as uv
from uvr6.models import catalog, model_catalog
from uvr6.models.download import DownloadError, download_to_part
from uvr6.models.metadata import MetadataTables
from uvr6.models.registry import ModelRegistry, uvr_model_hash
from uvr6.paths import AppPaths

METHODS = {uv.VR_ARCH_TYPE: ("vr", ".pth"), uv.MDX_ARCH_TYPE: ("mdx", ".onnx")}
VOCAL_MODELS = {"Vocals", "Instrumental", "Vocals / Instrumental", "Instrumental / Vocals", "Karaoke"}


def compatible_method(entry):
    method, extension = METHODS.get(entry.arch, (None, None))
    if (
        method
        and entry.model_type in VOCAL_MODELS
        and len(entry.files) == 1
        and len(entry.model_files) == 1
        and Path(entry.primary_file.name).suffix == extension
    ):
        return method
    return None


def has_stem_pair(metadata, architecture, file):
    record = metadata.lookup(architecture, uvr_model_hash(file))
    return bool(record and record.get("primary_stem") in (uv.VOCAL_STEM, uv.INST_STEM))


def list_models(release, metadata, registry):
    result = []
    for entry in release.entries:
        method = compatible_method(entry)
        file = entry.primary_file
        installed = bool(entry.files) and not entry.missing_files()
        ready = method and installed and has_stem_pair(metadata, entry.arch, file.dest)
        resolved = (
            next((model for model in registry.models(entry.arch) if model.path == file.dest), None)
            if ready else None
        )
        state = "unsupported"
        if entry.gated:
            state = "manual"
        if method:
            state = "installed" if resolved else "needs setup" if installed else "missing"
            if state == "missing" and not installable(entry):
                state = "manual"
        result.append({
            "id": key_for(entry),
            "name": entry.display_name,
            "architecture": entry.arch,
            "purpose": entry.model_type,
            "filename": file.name if file else "",
            "method": method,
            "state": state,
            "model_name": resolved.model_name if resolved else None,
            "alias": resolved.display_name if resolved else None,
        })
    return result


def key_for(entry):
    return hashlib.sha256(entry.key.encode()).hexdigest()[:24]


def installable(entry):
    return bool(
        compatible_method(entry)
        and not entry.gated
        and not catalog.check_download_url(entry.primary_file.url)
    )


def install(entry, paths, metadata):
    if not installable(entry):
        raise ValueError("This model requires manual installation or a different engine.")
    file = entry.primary_file
    folder = paths.vr_models_dir if entry.arch == uv.VR_ARCH_TYPE else paths.mdx_models_dir
    dest = folder / file.name
    if dest != file.dest or folder.resolve().parent != paths.models_dir.resolve():
        raise ValueError("Unexpected model directory.")
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("The model file already exists.")
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder, prefix=".karaoke-") as temp:
        part = download_to_part(
            file.url, Path(temp) / file.name,
            expected_size=file.expected_size, checksum=file.checksum, max_bytes=512 * 1024**2,
        )
        if not has_stem_pair(metadata, entry.arch, part):
            raise ValueError("UVR does not recognize this download as a vocals and instrumental model.")
        if dest.exists() or dest.is_symlink():
            raise FileExistsError("The model file already exists.")
        part.replace(dest)


def main():
    root = Path(__file__).resolve().parents[1]
    os.environ.setdefault("UVR_MODELS_DIR", str(root / "models/uvr6"))
    os.environ.setdefault("UVR_USER_DATA_DIR", str(root / "runtime/uvr6"))
    paths = AppPaths()
    release = catalog.build_catalog(
        catalog.BundledCatalogSource(catalog.bundled_catalog_file(paths)).fetch(),
        paths,
        model_catalog.load_bundled(paths),
    )
    metadata = MetadataTables(paths)
    if len(sys.argv) == 2:
        entry = next((entry for entry in release.entries if key_for(entry) == sys.argv[1]), None)
        if entry is None:
            return {"status": 404, "error": "Unknown UVR model."}
        try:
            install(entry, paths, metadata)
        except FileExistsError as exc:
            return {"status": 409, "error": str(exc)}
        except ValueError as exc:
            return {"status": 422, "error": str(exc)}
        except (DownloadError, OSError) as exc:
            return {"status": 502, "error": f"Model download failed. {exc}"}
    return {"models": list_models(release, metadata, ModelRegistry(paths))}


if __name__ == "__main__":
    print(json.dumps(main()))
