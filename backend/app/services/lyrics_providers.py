"""Opt-in lyrics providers. API keys stay on the Karaoke server."""

import asyncio
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

import httpx

from .errors import PipelineError
from .lyrics import MAX_TEXT, LyricsTrack, parse_timed_text

MUSIXMATCH_API = "https://api.musixmatch.com/ws/1.1/"
AUDIOSHAKE_API = "https://api.audioshake.ai/"


async def licensed_lyrics(title: str, artist: str):
    key = os.getenv("KARAOKE_MUSIXMATCH_API_KEY")
    if not key:
        raise PipelineError("Configure a licensed Musixmatch API key on the server.")

    async def lookup(client, method, **params):
        response = await client.get(method, params={**params, "apikey": key})
        response.raise_for_status()
        message = response.json()["message"]
        if message["header"]["status_code"] != 200:
            raise PipelineError("Musixmatch did not return a licensed result for this match.")
        return message["body"]

    try:
        async with httpx.AsyncClient(base_url=MUSIXMATCH_API, timeout=10) as client:
            match = (await lookup(client, "matcher.track.get", q_track=title, q_artist=artist))["track"]
            detail = (await lookup(client, "track.lyrics.get", track_id=match["track_id"]))["lyrics"]
        text = detail.get("lyrics_body", "").strip()
        if (detail.get("restricted") or not text or len(text) > MAX_TEXT
                or re.search(r"\*{3,}|this lyrics is not for commercial use", text, re.I)):
            raise PipelineError("This Musixmatch result is restricted or only includes a preview.")
        return {
            "title": match["track_name"], "artist": match["artist_name"], "text": text,
            "attribution": detail.get("lyrics_copyright"),
        }
    except (ValueError, KeyError, TypeError, httpx.HTTPError) as exc:
        raise PipelineError("Could not load licensed lyrics from Musixmatch.") from exc


async def cloud_captions(source: Path, text, language, checkpoint, task_id, update, check_cancel):
    key = os.getenv("KARAOKE_AUDIOSHAKE_API_KEY")
    if not key:
        raise PipelineError("Configure an AudioShake API key on the server.")
    try:
        async with asyncio.timeout(1200), httpx.AsyncClient(
            base_url=AUDIOSHAKE_API, headers={"x-api-key": key}, timeout=120,
        ) as api:
            if not task_id:
                check_cancel()
                update("uploading_vocals", 5)
                with source.open("rb") as file:
                    asset = await api.post("assets", files={"file": ("vocals.wav", file, "audio/wav")})
                asset.raise_for_status()
                check_cancel()
                target = {"model": "alignment", "formats": ["srt"]}
                if language:
                    target["language"] = language
                if text:
                    transcript = await api.post("assets", files={"file": ("lyrics.txt", text.encode(), "text/plain")})
                    transcript.raise_for_status()
                    check_cancel()
                    target["transcriptAssetId"] = transcript.json()["id"]
                created = await api.post("tasks", json={"assetId": asset.json()["id"], "targets": [target]})
                created.raise_for_status()
                task_id = created.json()["id"]
                checkpoint(task_id)
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", task_id):
                raise ValueError("Invalid task ID.")
            update("waiting_for_audioshake", 30)
            while True:
                check_cancel()
                response = await api.get(f"tasks/{task_id}")
                response.raise_for_status()
                target = response.json()["targets"][0]
                if target["status"] == "error":
                    raise PipelineError("AudioShake could not align this recording.")
                if target["status"] == "completed":
                    break
                await asyncio.sleep(3)
            files = target.get("output") or target.get("outputAssets") or []
            link = next(item["link"] for item in files if item.get("format") == "srt")
            url = urlsplit(link)
            if url.scheme != "https" or url.hostname != "cdn.audioshake.ai":
                raise ValueError("Unexpected AudioShake output host.")
            check_cancel()
            update("reading_audioshake_subtitles", 90)
            # Keep the API key off the downloadable asset request.
            async with httpx.AsyncClient(timeout=20) as reader:
                async with reader.stream("GET", link) as result:
                    result.raise_for_status()
                    body = bytearray()
                    async for chunk in result.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_TEXT * 4:
                            raise ValueError("Subtitle output is too large.")
            content = body.decode("utf-8-sig")
            if len(content) > MAX_TEXT:
                raise ValueError("Subtitle output is too large.")
            return LyricsTrack(provider="audioshake", language=language, cues=parse_timed_text(content))
    except TimeoutError as exc:
        raise PipelineError("AudioShake is still taking too long. Retry to check the existing task.") from exc
    except (OSError, ValueError, TypeError, KeyError, IndexError, StopIteration, httpx.HTTPError) as exc:
        raise PipelineError("Could not complete the AudioShake job. Check the provider key and account.") from exc
