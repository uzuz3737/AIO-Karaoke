"""Read the installed UVR release's Download Center and install compatible models."""

import hashlib
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from .install_progress import report
else:
    from install_progress import report

from uvr6 import constants as uv
from uvr6.inference import variants
from uvr6.models import catalog, model_catalog
from uvr6.models.download import DownloadError, download_to_part
from uvr6.models.metadata import MetadataTables, load_yaml_config
from uvr6.models.registry import ModelRegistry, uvr_model_hash
from uvr6.paths import AppPaths

CLASSIC_METHODS = {uv.VR_ARCH_TYPE: ("vr", ".pth"), uv.MDX_ARCH_TYPE: ("mdx", ".onnx")}
VOCAL_MODELS = {"Vocals", "Instrumental", "Vocals / Instrumental", "Instrumental / Vocals", "Karaoke"}
STEM_PAIR = {uv.VOCAL_STEM, uv.INST_STEM}


def model_method(entry):
    if entry.arch == uv.DEMUCS_ARCH_TYPE and entry.model_type in (VOCAL_MODELS | {"Multi-Stem"}):
        return "demucs"
    if entry.model_type not in VOCAL_MODELS or len(entry.model_files) != 1:
        return None
    extension = Path(entry.primary_file.name).suffix
    if entry.arch == uv.MDX_ARCH_TYPE and extension == ".ckpt":
        return "mdx"
    method, expected = CLASSIC_METHODS.get(entry.arch, (None, None))
    return method if extension == expected else None


def config_supports_karaoke(path):
    config = load_yaml_config(path, is_mdx=True)
    if config is None:
        return False
    try:
        variants.canonical_training(config)
        stems = variants.stem_spec(config).outputs
        return (
            len(stems) in (1, 2)
            and set(stems) <= STEM_PAIR
            and variants.channel_spec(config).output_channels == 2
        )
    except (TypeError, ValueError):
        return False


def compatible_method(entry, metadata, installed):
    method = model_method(entry)
    if method is None or method == "demucs":
        return method
    file = entry.primary_file
    if not installed:
        # A bundled config can rule out incompatible training targets before download.
        for config in entry.config_files:
            path = metadata.mdx_c_config_path(config.name)
            if path.is_file() and not config_supports_karaoke(path):
                return None
        return method
    record = metadata.lookup(entry.arch, uvr_model_hash(file.dest))
    if not record:
        return None
    if "config_yaml" in record:
        return method if config_supports_karaoke(metadata.mdx_c_config_path(record["config_yaml"])) else None
    return method if record.get("primary_stem") in STEM_PAIR else None


def file_available(file, metadata):
    if file.exists():
        return True
    return file.folder == "mdx_c_config_dir" and metadata.mdx_c_config_path(file.name).is_file()


def list_models(release, metadata, registry):
    result = []
    for entry in release.entries:
        file = entry.primary_file
        installed = bool(entry.files) and all(file_available(item, metadata) for item in entry.files)
        if entry.gated:
            installed = entry.is_installed()
        method = compatible_method(entry, metadata, installed)
        if method and installed:
            files = {item.dest for item in entry.model_files}
            # Demucs v4 models are selected by the YAML bag, not by a component weight.
            resolved = next(
                (model for model in registry.models(entry.arch)
                 if model.path in files and model.basename == Path(file.name).stem),
                None,
            )
            if method == "demucs":
                resolved = next(
                    (model for model in registry.models(entry.arch)
                     if model.path in files and model.path.suffix == ".yaml"),
                    resolved,
                )
        else:
            resolved = None
        state = "manual"
        if installed:
            state = "installed" if resolved else "installed for UVR"
        elif installable(entry):
            state = "missing"
        result.append({
            "id": key_for(entry),
            "name": entry.display_name,
            "architecture": entry.arch,
            "network": entry.network_name or entry.family,
            "purpose": entry.model_type,
            "filename": file.name if file else "",
            "method": method,
            "state": state,
            "model_name": resolved.model_name if resolved else None,
            "alias": resolved.display_name if resolved else None,
            "publisher": entry.meta.gated_page if entry.gated else None,
            "download_size": sum(item.expected_size for item in entry.files)
            if entry.files and all(item.expected_size for item in entry.files) else None,
        })
    return result


def key_for(entry):
    return hashlib.sha256(entry.key.encode()).hexdigest()[:24]


def installable(entry):
    return (
        not entry.gated
        and bool(entry.files)
        and all(item.kind in ("model", "config") and not catalog.check_download_url(item.url)
                for item in entry.files)
    )


def install(entry, paths, metadata):
    if not installable(entry):
        raise ValueError("This model needs the publisher's manual download.")
    pending = [file for file in entry.files if not file_available(file, metadata)]
    if not pending:
        raise FileExistsError("The model files already exist. Refresh the catalog.")

    # Stage every file before exposing any weights to UVR. Reuse shared files and
    # bundled MDX configs so installing a second model never overwrites the first.
    root = paths.models_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root, prefix=".karaoke-") as temp:
        staged = []
        for index, file in enumerate(pending):
            dest = file.dest
            if not dest.parent.resolve().is_relative_to(root) or dest.is_symlink():
                raise ValueError("Unexpected model directory.")
            if dest.exists():
                raise FileExistsError(f"Move the existing {file.name} aside before retrying.")
            part = download_to_part(
                file.url, Path(temp) / str(index) / file.name,
                expected_size=file.expected_size, checksum=file.checksum,
                max_bytes=2 * 1024**2 if file.kind == "config" else 8 * 1024**3,
                file_index=index, file_count=len(pending),
                progress=lambda sample: report(
                    "download", asset=sample.file_name, downloaded=sample.bytes_done,
                    total=sample.bytes_total, speed=sample.speed_bps, eta=sample.eta_seconds,
                    file_number=index + 1, file_count=len(pending),
                ),
            )
            staged.append((part, dest))
        report("finalize")
        published = []
        try:
            for part, dest in staged:
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists() or dest.is_symlink():
                    raise FileExistsError(f"The file {dest.name} appeared during download.")
                part.replace(dest)
                published.append(dest)
        except OSError:
            for dest in published:
                dest.unlink(missing_ok=True)
            raise


def main():
    root = Path(__file__).resolve().parents[1]
    os.environ.setdefault("UVR_MODELS_DIR", str(root / "models/uvr6"))
    os.environ.setdefault("UVR_USER_DATA_DIR", str(root / "runtime/uvr6"))
    paths = AppPaths()
    models = model_catalog.load_bundled(paths)
    release = catalog.build_catalog(
        catalog.BundledCatalogSource(catalog.bundled_catalog_file(paths)).fetch(),
        paths,
        models,
    )
    metadata = MetadataTables(paths)
    if len(sys.argv) == 2:
        entry = next((entry for entry in release.entries if key_for(entry) == sys.argv[1]), None)
        if entry is None:
            return {"status": 404, "error": "Unknown UVR model."}
        try:
            install(entry, paths, metadata)
            catalog.register_catalog_installs(paths, metadata, models)
        except FileExistsError as exc:
            return {"status": 409, "error": str(exc)}
        except ValueError as exc:
            return {"status": 422, "error": str(exc)}
        except (DownloadError, OSError) as exc:
            return {"status": 502, "error": f"Model download failed. {exc}"}
    return {"models": list_models(release, metadata, ModelRegistry(paths))}


if __name__ == "__main__":
    print(json.dumps(main()))
