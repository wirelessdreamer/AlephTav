"""Build .venv-tts, the Python the read-along voices run in, and download the voice models.

setup.ps1 and setup.sh run this on every start. It does the work only when .venv-tts is
missing or requirements-tts.txt (or this script's pins) changed since the last success, so
an up-to-date setup costs one file read. The first run installs about 4 GB of packages and
downloads about 4 GB of models into the Hugging Face cache; later runs are instant.

Run it with any Python 3.11+, usually the app's .venv: the new venv is made from that
Python's base interpreter. `--force` rebuilds even when it looks up to date.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv-tts"
REQUIREMENTS = ROOT / "requirements-tts.txt"
WORKER = ROOT / "scripts" / "tts_worker.py"
STAMP = VENV / "alephtav-voices.json"
# Installed apart with --no-deps: its own pins (torch 2.6) would replace the CUDA build.
CHATTERBOX = "chatterbox-tts==0.1.7"
# Bump to make every checkout redo the setup (e.g. when the prefetch changes).
VERSION = "1"


def venv_python() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def fingerprint() -> str:
    parts = [VERSION, CHATTERBOX, REQUIREMENTS.read_text(encoding="utf-8")]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def up_to_date() -> bool:
    if not venv_python().exists() or not STAMP.exists():
        return False
    try:
        return json.loads(STAMP.read_text(encoding="utf-8")).get("fingerprint") == fingerprint()
    except (OSError, ValueError):
        return False


def run(description: str, *args: str | Path) -> None:
    print(f"[voices] {description}", flush=True)
    env = {**os.environ, "PYTHONUTF8": "1"}
    if subprocess.run([str(a) for a in args], cwd=ROOT, env=env).returncode != 0:
        raise SystemExit(f"[voices] {description} failed.")


def prefetch(python: Path) -> str:
    """Load every voice once (downloads the models); return the device they run on."""
    print("[voices] Downloading the voice models and testing each voice", flush=True)
    env = {**os.environ, "PYTHONUTF8": "1"}
    result = subprocess.run(
        [str(python), "-X", "utf8", str(WORKER), "--prefetch"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    reply = json.loads(lines[-1]) if lines else {}
    if result.returncode != 0 or not reply.get("ok"):
        raise SystemExit("[voices] A voice failed to load; see the messages above.")
    return str(reply.get("device", "cpu"))


def main() -> None:
    if "--force" not in sys.argv[1:] and up_to_date():
        print("[voices] Read-along voices are up to date.", flush=True)
        return

    python = venv_python()
    if not python.exists():
        run(
            "Creating .venv-tts (first run: about 8 GB to download)",
            sys.executable,
            "-m",
            "venv",
            VENV,
        )
    run("Upgrading pip in .venv-tts", python, "-m", "pip", "install", "--upgrade", "pip")
    run("Installing the voice packages", python, "-m", "pip", "install", "-r", REQUIREMENTS)
    run("Installing Chatterbox", python, "-m", "pip", "install", "--no-deps", CHATTERBOX)
    device = prefetch(python)

    STAMP.write_text(
        json.dumps({"fingerprint": fingerprint(), "device": device}, indent=2) + "\n",
        encoding="utf-8",
    )
    note = "" if device == "cuda" else " No NVIDIA GPU was found, so new verses generate slowly."
    print(f"[voices] Read-along voices are ready on {device}.{note}", flush=True)


if __name__ == "__main__":
    main()
