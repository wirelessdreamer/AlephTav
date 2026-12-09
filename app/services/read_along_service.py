"""Read-along: a local voice speaks a verse's Hebrew or Greek, with word timings to highlight.

The voices need CUDA torch, transformers and Chatterbox, which the app's venv does not carry.
They run in scripts/tts_worker.py under a separate Python (`.venv-tts`, or the settings'
`tts.python`), kept running so the models load once. Audio is a rebuildable cache under
data/derived/read_along/, keyed by the exact text each voice was given: it is not content, so
writing it needs no audit record.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, TextIO

from app.core.config import get_settings
from app.core.errors import GenerationError, NotFoundError, ValidationError
from app.services import briefing_source_service, registry_service, settings_service
from app.services import read_along_text as text

VOICES: list[dict[str, str]] = [
    {
        "voice_id": "mms-heb",
        "lang": "he",
        "label": "MMS",
        "note": "Reads consonants only, so the model guesses the vowels.",
    },
    {
        "voice_id": "phonikud-piper",
        "lang": "he",
        "label": "Phonikud + Piper",
        "note": "Reads the niqqud with the Masoretic stress; modern Israeli pronunciation.",
    },
    {
        "voice_id": "chatterbox-he",
        "lang": "he",
        "label": "Chatterbox",
        "note": "The most natural voice; can drop words in a long verse.",
    },
    {
        "voice_id": "mms-grc",
        "lang": "grc",
        "label": "MMS (Ancient)",
        "note": "Reads the polytonic Greek as written.",
    },
    {
        "voice_id": "chatterbox-el",
        "lang": "grc",
        "label": "Chatterbox (Modern)",
        "note": "Modern Greek pronunciation of the LXX.",
    },
]
VOICE_IDS = {voice["voice_id"]: voice for voice in VOICES}
# Bump when the worker's output for the same text changes, so cached audio is regenerated.
AUDIO_VERSION = "1"
AUDIO_FILES = ("flow.wav", "words.wav")
WORKER_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "tts_worker.py"
START_TIMEOUT_S = 180
REQUEST_TIMEOUT_S = 900
SETUP_HINT = (
    "Read-along voices need their own Python environment: run scripts/setup_tts.ps1, "
    "or set tts.python in the assistant settings to a Python that has them."
)


def _cache_dir() -> Path:
    return get_settings().derived_dir / "read_along"


# ----------------------------------------------------------------------------- words


def _hebrew_words(unit_id: str) -> tuple[str, list[dict[str, Any]]]:
    unit = registry_service.load_unit(unit_id)
    words = [
        {
            "token_id": token["token_id"],
            "display": token["surface"],
            "transliteration": token.get("transliteration"),
            "gloss": token.get("display_gloss"),
            "divine_name": bool((token.get("compiler_features") or {}).get("divine_name"))
            or token.get("strong") == "H3068",
        }
        for token in unit["tokens"]
    ]
    return unit["ref"], words


def _in_spans(token: dict[str, Any], spans: list[dict[str, int]]) -> bool:
    span = token.get("text_span")
    if not spans or not span:
        return True
    return any(span["start"] < s["end"] and s["start"] < span["end"] for s in spans)


def _greek_words(unit_id: str) -> tuple[str, list[dict[str, Any]]]:
    evidence = briefing_source_service.greek_evidence(unit_id.split(".")[0])
    units = evidence.get("by_mt_unit", {}).get(unit_id, {}).get("units", [])
    if not units:
        raise NotFoundError(evidence.get("message") or f"No Greek text is mapped to {unit_id}")
    words = [
        {
            "token_id": token["token_id"],
            "display": token["surface"],
            "lemma": next((a["lemma"] for a in token.get("analyses", []) if a.get("lemma")), None),
            "gloss": token.get("gloss"),
        }
        for unit in units
        for token in unit["tokens"]
        if _in_spans(token, unit.get("mapped_spans", []))
    ]
    return " + ".join(unit["ref"] for unit in units), words


def _voice(voice_id: str, lang: str) -> dict[str, str]:
    voice = VOICE_IDS.get(voice_id)
    if voice is None:
        raise ValidationError(f"Unknown read-along voice: {voice_id}")
    if voice["lang"] != lang:
        raise ValidationError(f"Voice {voice_id} does not speak {lang}")
    return voice


def _default_voice(lang: str) -> str:
    if lang not in {"he", "grc"}:
        raise ValidationError("Read-along language must be 'he' or 'grc'")
    return next(v["voice_id"] for v in VOICES if v["lang"] == lang)


def _spoken(voice_id: str, lang: str, words: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """What the voice is given per word, and the a-z form the aligner times it with."""
    if lang == "he":
        speak = [text.speak_hebrew(voice_id, w["display"], w["divine_name"]) for w in words]
        roman = [
            text.ADONAI_ROMAN if w["divine_name"] else text.roman_hebrew(w["display"])
            for w in words
        ]
    else:
        speak = [text.speak_greek(voice_id, w["display"]) for w in words]
        roman = [text.roman_greek(s) for s in speak]
    return speak, roman


# ----------------------------------------------------------------------------- worker


class _Worker:
    def __init__(self, python: Path) -> None:
        log_path = get_settings().caches_dir / "read_along_worker.log"
        self.log: TextIO = log_path.open("a", encoding="utf-8")
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        self.process = subprocess.Popen(
            [str(python), "-X", "utf8", str(WORKER_SCRIPT)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.log,
            text=True,
            encoding="utf-8",
            env=env,
            cwd=str(WORKER_SCRIPT.parents[1]),
        )
        self.lines: queue.Queue[str | None] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        ready = self.receive(START_TIMEOUT_S)
        if not ready.get("ready"):
            raise GenerationError(f"Read-along worker did not start: {ready}")

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def receive(self, timeout: float) -> dict[str, Any]:
        try:
            line = self.lines.get(timeout=timeout)
        except queue.Empty as error:
            self.stop()
            raise GenerationError("Read-along worker timed out") from error
        if line is None:
            self.stop()
            raise GenerationError(
                "Read-along worker stopped; see data/derived/caches/read_along_worker.log"
            )
        return dict(json.loads(line))

    def request(self, payload: dict[str, Any]) -> dict[str, Any]:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.process.stdin.flush()
        return self.receive(REQUEST_TIMEOUT_S)

    def alive(self) -> bool:
        return self.process.poll() is None

    def stop(self) -> None:
        if self.alive():
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:  # pragma: no cover
                self.process.kill()
        self.log.close()


_LOCK = threading.Lock()
_WORKER: _Worker | None = None


def tts_python() -> Path | None:
    """The Python that runs the voices: settings `tts.python`, else the repo's `.venv-tts`."""
    configured = str(settings_service.load_settings().get("tts", {}).get("python") or "")
    if configured:
        path = Path(configured)
    else:
        venv = Path(__file__).resolve().parents[2] / ".venv-tts"
        path = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    return path if path.exists() else None


def _synthesize(payload: dict[str, Any]) -> dict[str, Any]:
    """Run one request in the worker, starting it first if needed."""
    global _WORKER
    python = tts_python()
    if python is None:
        raise GenerationError(SETUP_HINT)
    with _LOCK:
        if _WORKER is None or not _WORKER.alive():
            _WORKER = _Worker(python)
        reply = _WORKER.request(payload)
    if not reply.get("ok"):
        raise GenerationError(f"Read-along voice failed: {reply.get('error')}")
    return reply


def shutdown() -> None:
    global _WORKER
    with _LOCK:
        if _WORKER is not None:
            _WORKER.stop()
            _WORKER = None


atexit.register(shutdown)


# ------------------------------------------------------------------------------- API


def voices() -> dict[str, Any]:
    python = tts_python()
    return {
        "voices": VOICES,
        "runtime": {
            "available": python is not None,
            "python": str(python) if python else None,
            "message": None if python else SETUP_HINT,
        },
        "divine_name": "Voiced as Adonai",
    }


def read_along(unit_id: str, lang: str = "he", voice_id: str | None = None) -> dict[str, Any]:
    """A verse's words, audio and word timings for one voice; generated on first request."""
    voice_id = voice_id or _default_voice(lang)
    _voice(voice_id, lang)
    ref, words = _hebrew_words(unit_id) if lang == "he" else _greek_words(unit_id)
    speak, roman = _spoken(voice_id, lang, words)
    key = hashlib.sha256(
        json.dumps([AUDIO_VERSION, voice_id, speak, roman], ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]
    folder = _cache_dir() / voice_id / unit_id / key
    manifest_path = folder / "manifest.json"
    cached = manifest_path.exists()
    if cached:
        timing = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        folder.mkdir(parents=True, exist_ok=True)
        timing = _synthesize(
            {"voice": voice_id, "words": speak, "roman": roman, "out_dir": str(folder)}
        )
        timing = {k: timing[k] for k in ("flow", "words", "ipa")}
        manifest_path.write_text(json.dumps(timing, ensure_ascii=False), encoding="utf-8")
    base = f"/read-along/audio/{voice_id}/{unit_id}/{key}"
    ipa = timing.get("ipa") or [None] * len(words)
    return {
        "unit_id": unit_id,
        "lang": lang,
        "voice_id": voice_id,
        "ref": ref,
        "dir": "rtl" if lang == "he" else "ltr",
        "cached": cached,
        "words": [
            {**word, "roman": r, "ipa": i} for word, r, i in zip(words, roman, ipa, strict=True)
        ],
        "modes": {
            "flow": {"audio_url": f"{base}/flow.wav", "spans": timing["flow"]},
            "words": {"audio_url": f"{base}/words.wav", "spans": timing["words"]},
        },
    }


def audio_path(voice_id: str, unit_id: str, key: str, name: str) -> Path:
    if (
        voice_id not in VOICE_IDS
        or name not in AUDIO_FILES
        or not re.fullmatch(r"[0-9a-f]{16}", key)
        or not re.fullmatch(r"[a-z]{2,3}\d{3}\.v\d{3}\.[a-z]", unit_id)
    ):
        raise NotFoundError("No such read-along audio")
    path = _cache_dir() / voice_id / unit_id / key / name
    if not path.exists():
        raise NotFoundError("No such read-along audio")
    return path
