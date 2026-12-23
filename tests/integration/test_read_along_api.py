from __future__ import annotations

import wave
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.main import app
from app.services import read_along_service, registry_service

client = TestClient(app)

UNIT_ID = "ps001.v001.a"


@pytest.fixture
def fake_voice(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Stand in for the GPU worker: write silent WAVs and evenly spaced word timings."""
    requests: list[dict[str, Any]] = []

    def synthesize(payload: dict[str, Any]) -> dict[str, Any]:
        requests.append(payload)
        for name in ("flow.wav", "words.wav"):
            with wave.open(str(Path(payload["out_dir"]) / name), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(16000)
                out.writeframes(b"\0\0" * 1600)
        spans = [[i * 0.5, i * 0.5 + 0.4] for i in range(len(payload["words"]))]
        ipa = ["x"] * len(spans) if payload["voice"] == "phonikud-piper" else None
        return {"ok": True, "flow": spans, "words": spans, "ipa": ipa}

    monkeypatch.setattr(read_along_service, "_synthesize", synthesize)
    return requests


def test_voices_list_both_languages() -> None:
    body = client.get("/read-along/voices").json()
    by_lang = {(v["lang"], v["voice_id"]) for v in body["voices"]}
    assert ("he", "phonikud-piper") in by_lang and ("grc", "mms-grc") in by_lang
    assert "available" in body["runtime"]


def test_a_verse_is_generated_once_then_served_from_the_cache(
    fake_voice: list[dict[str, Any]],
) -> None:
    tokens = registry_service.load_unit(UNIT_ID)["tokens"]
    url = f"/read-along/units/{UNIT_ID}?lang=he&voice=phonikud-piper"

    first = client.post(url)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["cached"] is False and body["dir"] == "rtl"
    assert [w["token_id"] for w in body["words"]] == [t["token_id"] for t in tokens]
    assert len(body["modes"]["flow"]["spans"]) == len(tokens)
    assert body["words"][0]["ipa"] == "x"
    # Phonikud gets pointed text: niqqud kept, cantillation gone.
    assert all("֑" not in word for word in fake_voice[0]["words"])

    again = client.post(url).json()
    assert again["cached"] is True and len(fake_voice) == 1

    audio = client.get(body["modes"]["words"]["audio_url"])
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/wav"


def test_each_voice_gets_its_own_audio(fake_voice: list[dict[str, Any]]) -> None:
    mms = client.post(f"/read-along/units/{UNIT_ID}?lang=he&voice=mms-heb").json()
    piper = client.post(f"/read-along/units/{UNIT_ID}?lang=he&voice=phonikud-piper").json()
    assert mms["modes"]["flow"]["audio_url"] != piper["modes"]["flow"]["audio_url"]


def test_a_voice_must_speak_the_language_asked_for() -> None:
    response = client.post(f"/read-along/units/{UNIT_ID}?lang=he&voice=mms-grc")
    assert response.status_code == 400


def test_audio_paths_cannot_leave_the_cache() -> None:
    bad = "/read-along/audio/mms-heb/ps001.v001.a/..%2F..%2F..%2Fcontent/flow.wav"
    assert client.get(bad).status_code == 404
    wrong_file = "/read-along/audio/mms-heb/ps001.v001.a/0123456789abcdef/x.txt"
    assert client.get(wrong_file).status_code == 404


def test_without_a_tts_python_generation_explains_the_setup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(read_along_service, "tts_python", lambda: None)
    response = client.post(f"/read-along/units/{UNIT_ID}?lang=he&voice=chatterbox-he")
    # A cached verse would still play; this voice was never generated in the tests.
    assert response.status_code == 400
    assert "setup_tts" in response.json()["detail"]
