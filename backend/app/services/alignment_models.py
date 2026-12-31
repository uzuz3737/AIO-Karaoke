"""Pinned local MFA acoustic models and their compatible pronunciation dictionaries."""

import asyncio
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import is_zipfile

import httpx

from .errors import CancellationRequested, PipelineError
from .storage import ROOT_DIR

_RELEASES = "https://github.com/MontrealCorpusTools/mfa-models/releases/download"
AUTO_ALIGNMENT_MODEL = "auto"
FAST_ALIGNMENT_MODEL = "fast"


@dataclass(frozen=True)
class AlignmentPreset:
    language: str
    label: str
    acoustic: str
    acoustic_release: str
    dictionary_release: str

    def assets(self, key: str):
        return (
            ("acoustic", self.acoustic, self.acoustic_release, ".zip"),
            ("dictionary", key, self.dictionary_release, ".dict"),
        )


PRESETS = {
    "abkhaz_cv": AlignmentPreset("abk", "Abkhaz", "abkhaz_cv", "v2.0.0", "v2.0.0"),
    "armenian_cv": AlignmentPreset("hy", "Armenian", "armenian_cv", "v2.0.0", "v2.0.0"),
    "bashkir_cv": AlignmentPreset("ba", "Bashkir", "bashkir_cv", "v2.0.0", "v2.0.0"),
    "basque_cv": AlignmentPreset("eu", "Basque", "basque_cv", "v2.0.0", "v2.0.0"),
    "belarusian_cv": AlignmentPreset("be", "Belarusian", "belarusian_cv", "v2.0.0", "v2.0.0"),
    "bulgarian_mfa": AlignmentPreset("bg", "Bulgarian", "bulgarian_mfa", "v3.0.0", "v3.0.0"),
    "chuvash_cv": AlignmentPreset("cv", "Chuvash", "chuvash_cv", "v2.0.0", "v2.0.0"),
    "serbocroatian_mfa": AlignmentPreset("hr", "Croatian", "serbocroatian_mfa", "v3.3.0", "v3.3.0"),
    "czech_mfa": AlignmentPreset("cs", "Czech", "czech_mfa", "v3.3.0", "v3.3.0"),
    "dutch_cv": AlignmentPreset("nl", "Dutch", "dutch_cv", "v2.0.0", "v2.0.0"),
    "english_india_mfa": AlignmentPreset("en", "English (India)", "english_mfa", "v3.1.0", "v3.1.0"),
    "english_nigeria_mfa": AlignmentPreset("en", "English (Nigeria)", "english_mfa", "v3.1.0", "v3.1.0"),
    "english_uk_mfa": AlignmentPreset("en", "English (UK)", "english_mfa", "v3.1.0", "v3.1.0"),
    "english_us_arpa": AlignmentPreset("en", "English (US)", "english_us_arpa", "v3.0.0", "v3.0.0"),
    "french_mfa": AlignmentPreset("fr", "French", "french_mfa", "v3.0.0", "v3.0.0"),
    "georgian_cv": AlignmentPreset("ka", "Georgian", "georgian_cv", "v2.0.0", "v2.0.0"),
    "german_mfa": AlignmentPreset("de", "German", "german_mfa", "v3.0.0", "v3.0.0"),
    "greek_cv": AlignmentPreset("el", "Greek", "greek_cv", "v2.0.0", "v2.0.0"),
    "guarani_cv": AlignmentPreset("gn", "Guarani", "guarani_cv", "v2.0.0", "v2.0.0"),
    "hausa_mfa": AlignmentPreset("ha", "Hausa", "hausa_mfa", "v3.0.0", "v3.0.0"),
    "hungarian_cv": AlignmentPreset("hu", "Hungarian", "hungarian_cv", "v2.0.0", "v2.0.0"),
    "italian_cv": AlignmentPreset("it", "Italian", "italian_cv", "v2.0.0", "v2.0.0"),
    "japanese_mfa": AlignmentPreset("ja", "Japanese", "japanese_mfa", "v3.0.0", "v3.0.0"),
    "kazakh_cv": AlignmentPreset("kk", "Kazakh", "kazakh_cv", "v2.0.0", "v2.0.0"),
    "korean_mfa": AlignmentPreset("ko", "Korean", "korean_mfa", "v3.0.0", "v3.0.0"),
    "kyrgyz_cv": AlignmentPreset("ky", "Kyrgyz", "kyrgyz_cv", "v2.0.0", "v2.0.0"),
    "mandarin_china_mfa": AlignmentPreset("zh", "Mandarin (Mainland China)", "mandarin_mfa", "v3.0.0", "v3.0.0"),
    "mandarin_taiwan_mfa": AlignmentPreset("zh", "Mandarin (Taiwan)", "mandarin_mfa", "v3.0.0", "v3.0.0"),
    "polish_mfa": AlignmentPreset("pl", "Polish", "polish_mfa", "v2.0.0a", "v2.0.0a"),
    "portuguese_brazil_mfa": AlignmentPreset("pt", "Portuguese (Brazil)", "portuguese_mfa", "v2.0.0a", "v2.0.0a"),
    "portuguese_portugal_mfa": AlignmentPreset("pt", "Portuguese (Portugal)", "portuguese_mfa", "v2.0.0a", "v2.0.0a"),
    "romanian_cv": AlignmentPreset("ro", "Romanian", "romanian_cv", "v2.0.0", "v2.0.0"),
    "russian_mfa": AlignmentPreset("ru", "Russian", "russian_mfa", "v3.1.0", "v3.1.0"),
    "spanish_latin_america_mfa": AlignmentPreset("es", "Spanish (Latin America)", "spanish_mfa", "v3.3.0", "v3.3.0"),
    "spanish_spain_mfa": AlignmentPreset("es", "Spanish (Spain)", "spanish_mfa", "v3.3.0", "v3.3.0"),
    "swahili_mfa": AlignmentPreset("sw", "Swahili", "swahili_mfa", "v2.0.0a", "v2.0.0a"),
    "swedish_mfa": AlignmentPreset("sv", "Swedish", "swedish_mfa", "v3.0.0", "v3.0.0"),
    "tamil_cv": AlignmentPreset("ta", "Tamil", "tamil_cv", "v2.0.0", "v2.0.0"),
    "tatar_cv": AlignmentPreset("tt", "Tatar", "tatar_cv", "v2.0.0", "v2.0.0"),
    "thai_mfa": AlignmentPreset("th", "Thai", "thai_mfa", "v3.0.0", "v3.0.0"),
    "turkish_mfa": AlignmentPreset("tr", "Turkish", "turkish_mfa", "v3.0.0", "v3.0.0"),
    "ukrainian_mfa": AlignmentPreset("uk", "Ukrainian", "ukrainian_mfa", "v3.0.0", "v3.0.0"),
    "vietnamese_hanoi_mfa": AlignmentPreset("vi", "Vietnamese (Hanoi)", "vietnamese_mfa", "v3.0.0", "v3.0.0"),
    "vietnamese_ho_chi_minh_city_mfa": AlignmentPreset("vi", "Vietnamese (Ho Chi Minh City)", "vietnamese_mfa", "v3.0.0", "v3.0.0"),
}

# Use the catalog's first regional preset by default, with US English for auto detection.
AUTO_PRESETS = {preset.language: key for key, preset in reversed(PRESETS.items())}
AUTO_PRESETS["en"] = "english_us_arpa"


def model_paths(key: str, root: Path):
    return tuple(
        root / "pretrained_models" / kind / (name + suffix)
        for kind, name, _, suffix in PRESETS[key].assets(key)
    )


def _present(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def model_options():
    root = ROOT_DIR / "models/mfa"
    return [
        {"id": key, "language": preset.language, "label": preset.label,
         "installed": all(_present(path) for path in model_paths(key, root))}
        for key, preset in PRESETS.items()
    ]


async def ensure_model(key: str, root: Path, should_cancel):
    preset = PRESETS[key]
    paths = model_paths(key, root)
    if should_cancel():
        raise CancellationRequested("Alignment cancelled")
    if all(_present(path) for path in paths):
        return paths
    try:
        async with asyncio.timeout(600), httpx.AsyncClient(follow_redirects=True, timeout=45) as client:
            for (kind, name, release, suffix), path in zip(preset.assets(key), paths):
                if should_cancel():
                    raise CancellationRequested("Alignment cancelled")
                if _present(path):
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                url = f"{_RELEASES}/{kind}-{name}-{release}/{name}{suffix}"
                with TemporaryDirectory(dir=path.parent, prefix=".mfa-") as folder:
                    download = Path(folder) / path.name
                    async with client.stream("GET", url) as response:
                        response.raise_for_status()
                        with download.open("wb") as stream:
                            async for chunk in response.aiter_bytes(1024 * 1024):
                                if should_cancel():
                                    raise CancellationRequested("Alignment cancelled")
                                stream.write(chunk)
                                if stream.tell() > 1024**3:
                                    raise ValueError("Alignment asset exceeded the size limit.")
                    if not _present(download) or (kind == "acoustic" and not is_zipfile(download)):
                        raise ValueError("Alignment asset could not be read.")
                    if kind == "dictionary":
                        with download.open("r", encoding="utf-8") as stream:
                            if not any(len(line.split()) >= 2 for _, line in zip(range(20), stream)):
                                raise ValueError("Pronunciation dictionary could not be read.")
                    if should_cancel():
                        raise CancellationRequested("Alignment cancelled")
                    download.replace(path)
    except (httpx.HTTPError, OSError, ValueError, TimeoutError, ImportError) as exc:
        raise PipelineError(f"Could not download the {preset.label} alignment model. Retry from Processing.") from exc
    return paths
