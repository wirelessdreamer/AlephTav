from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.api.deps import raise_as_http
from app.services import read_along_service

router = APIRouter(tags=["read-along"])


@router.get("/read-along/voices")
def list_voices() -> dict:
    return read_along_service.voices()


@router.post("/read-along/units/{unit_id}")
def read_unit(unit_id: str, lang: str = "he", voice: str | None = None) -> dict:
    """Speak a verse (generating its audio the first time) and return its word timings."""
    try:
        return read_along_service.read_along(unit_id, lang, voice)
    except Exception as error:
        raise_as_http(error)


@router.get("/read-along/audio/{voice}/{unit_id}/{key}/{name}")
def get_audio(voice: str, unit_id: str, key: str, name: str) -> FileResponse:
    try:
        path = read_along_service.audio_path(voice, unit_id, key, name)
    except Exception as error:
        raise_as_http(error)
    return FileResponse(path, media_type="audio/wav")
