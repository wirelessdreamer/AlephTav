"""Read-along text-to-speech worker.

Run by the TTS Python (`.venv-tts`, built by scripts/setup_tts.py), never by the app's own
venv: it needs CUDA torch, transformers and Chatterbox. app/services/read_along_service.py
starts it and keeps it running so the models load once. With --prefetch it loads every
voice once, downloading the models, writes {"ok": true, "device": ...} and exits.

Protocol: one JSON object per line. On start it writes {"ready": true, "device": ...}.
Each request {"voice": id, "words": [text per word], "roman": [a-z per word], "out_dir": path}
gets {"ok": true, "flow": [[start, end], ...], "words": [[start, end], ...], "ipa": [...] | null}
or {"ok": false, "error": message}. It writes out_dir/flow.wav (the verse in one pass, word
times from forced alignment) and out_dir/words.wav (each word alone, joined with a gap).
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from typing import Any

# The protocol owns stdout. Libraries print freely, so fd 1 is pointed at stderr (the log).
PROTOCOL = os.fdopen(os.dup(1), "w", encoding="utf-8")
os.dup2(2, 1)
sys.stdout = sys.stderr
os.environ.setdefault("USE_TF", "0")
os.environ.setdefault("USE_FLAX", "0")

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import torch  # noqa: E402
import torchaudio  # noqa: E402

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
WORD_GAP_S = 0.28


def send(payload: dict[str, Any]) -> None:
    PROTOCOL.write(json.dumps(payload, ensure_ascii=False) + "\n")
    PROTOCOL.flush()


# ---------------------------------------------------------------------------- voices


class Mms:
    """Meta MMS-TTS (VITS): `heb` reads consonants, `grc` polytonic Greek."""

    def __init__(self, lang: str) -> None:
        from transformers import AutoTokenizer, VitsModel

        self.tok = AutoTokenizer.from_pretrained(f"facebook/mms-tts-{lang}")
        self.model = VitsModel.from_pretrained(f"facebook/mms-tts-{lang}").to(DEVICE).eval()
        self.sr = self.model.config.sampling_rate

    @torch.inference_mode()
    def say(self, text: str) -> np.ndarray:
        torch.manual_seed(7)
        ids = self.tok(text, return_tensors="pt").to(DEVICE)
        return self.model(**ids).waveform[0].float().cpu().numpy()


_CHATTERBOX: Any = None


def _chatterbox_model() -> Any:
    global _CHATTERBOX
    if _CHATTERBOX is None:
        from chatterbox.models.t3.inference.alignment_stream_analyzer import (
            AlignmentStreamAnalyzer,
        )
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS

        # Its repetition check slices off the last 5 text tokens: empty for a word like με.
        step = AlignmentStreamAnalyzer.step

        def safe_step(self: Any, logits: Any, *args: Any, **kwargs: Any) -> Any:
            try:
                return step(self, logits, *args, **kwargs)
            except IndexError:
                return logits

        AlignmentStreamAnalyzer.step = safe_step  # type: ignore[method-assign]
        _CHATTERBOX = ChatterboxMultilingualTTS.from_pretrained(device=torch.device(DEVICE))
    return _CHATTERBOX


class Chatterbox:
    """Chatterbox Multilingual: `he` reads pointed Hebrew, `el` monotonic (Modern) Greek."""

    def __init__(self, lang: str) -> None:
        self.model, self.lang = _chatterbox_model(), lang
        self.sr = self.model.sr

    @torch.inference_mode()
    def say(self, text: str) -> np.ndarray:
        torch.manual_seed(7)
        wav = self.model.generate(text, language_id=self.lang, cfg_weight=0.5, exaggeration=0.4)
        return wav[0].float().cpu().numpy()


class PhonikudPiper:
    """Phonikud turns pointed Hebrew (with stress marks) into IPA; a Piper voice speaks it."""

    def __init__(self) -> None:
        from huggingface_hub import hf_hub_download
        from phonikud import phonemize
        from piper_onnx import Piper

        repo = "Phonikud/phonikud-tts-checkpoints"
        model = hf_hub_download(repo, "shaul.onnx")
        config = hf_hub_download(repo, "model.config.json")
        self.piper = Piper(model, config)
        self.ipa = phonemize
        with open(config, encoding="utf-8") as fh:
            self.sr = json.load(fh)["audio"]["sample_rate"]

    def say(self, text: str) -> np.ndarray:
        samples, _ = self.piper.create(self.ipa(text), is_phonemes=True)
        return np.asarray(samples, dtype=np.float32)


FACTORIES = {
    "mms-heb": lambda: Mms("heb"),
    "mms-grc": lambda: Mms("grc"),
    "phonikud-piper": PhonikudPiper,
    "chatterbox-he": lambda: Chatterbox("he"),
    "chatterbox-el": lambda: Chatterbox("el"),
}
_VOICES: dict[str, Any] = {}


def voice(voice_id: str) -> Any:
    if voice_id not in _VOICES:
        _VOICES[voice_id] = FACTORIES[voice_id]()
    return _VOICES[voice_id]


# ------------------------------------------------------------------------- alignment

FA = torchaudio.pipelines.MMS_FA
_ALIGNER: tuple[Any, Any, Any] | None = None


@torch.inference_mode()
def align(wav: np.ndarray, sr: int, roman: list[str]) -> list[list[float]]:
    global _ALIGNER
    if _ALIGNER is None:
        _ALIGNER = (FA.get_model(with_star=False).eval(), FA.get_tokenizer(), FA.get_aligner())
    model, tokenizer, aligner = _ALIGNER
    w = torch.from_numpy(wav).unsqueeze(0)
    if sr != FA.sample_rate:
        w = torchaudio.functional.resample(w, sr, FA.sample_rate)
    emission, _ = model(w)
    spans = aligner(emission[0], tokenizer(roman))
    ratio = w.size(1) / emission.size(1) / FA.sample_rate
    return [[round(s[0].start * ratio, 3), round(s[-1].end * ratio, 3)] for s in spans]


def trim(wav: np.ndarray, sr: int, thresh: float = 0.01) -> np.ndarray:
    idx = np.where(np.abs(wav) > thresh * np.abs(wav).max())[0]
    if len(idx) == 0:
        return wav
    pad = int(0.03 * sr)
    return wav[max(0, idx[0] - pad) : idx[-1] + pad]


# ------------------------------------------------------------------------------ main


def handle(req: dict[str, Any]) -> dict[str, Any]:
    engine = voice(req["voice"])
    words, roman, out = req["words"], req["roman"], req["out_dir"]
    sr = engine.sr

    flow = engine.say(" ".join(words))
    sf.write(os.path.join(out, "flow.wav"), flow, sr)
    flow_spans = align(flow, sr, roman)

    pieces, word_spans, t = [], [], 0.0
    gap = np.zeros(int(WORD_GAP_S * sr), dtype=np.float32)
    for text in words:
        clip = trim(engine.say(text), sr)
        word_spans.append([round(t, 3), round(t + len(clip) / sr, 3)])
        pieces += [clip, gap]
        t += (len(clip) + len(gap)) / sr
    sf.write(os.path.join(out, "words.wav"), np.concatenate(pieces), sr)

    ipa = [engine.ipa(text) for text in words] if isinstance(engine, PhonikudPiper) else None
    return {"ok": True, "flow": flow_spans, "words": word_spans, "ipa": ipa}


#: One word per voice for --prefetch: (text as the voice is given it, romanized for alignment).
PREFETCH = {
    "mms-heb": ("שלום", "shalom"),
    "phonikud-piper": ("שָׁלוֹם", "shalom"),
    "chatterbox-he": ("שָׁלוֹם", "shalom"),
    "mms-grc": ("κύριος", "kurios"),
    "chatterbox-el": ("κύριος", "kurios"),
}


def prefetch() -> None:
    """Download every voice's model and the aligner, and have each voice say a word."""
    for voice_id, (text, roman) in PREFETCH.items():
        engine = voice(voice_id)
        align(engine.say(text), engine.sr, [roman])
        print(f"[voices] {voice_id} ready ({DEVICE})", flush=True)
    send({"ok": True, "device": DEVICE})


def main() -> None:
    if "--prefetch" in sys.argv[1:]:
        prefetch()
        return
    send({"ready": True, "device": DEVICE})
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            send(handle(json.loads(line)))
        except Exception as error:  # the app shows the message; the log keeps the trace
            traceback.print_exc()
            send({"ok": False, "error": f"{type(error).__name__}: {error}"})


if __name__ == "__main__":
    main()
