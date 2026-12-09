# Builds .venv-tts, the Python the read-along voices run in (see scripts/tts_worker.py).
# About 4 GB of packages; the voice models (about 4 GB more) download on first use.
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$venv = Join-Path $root ".venv-tts"
if (-not (Test-Path $venv)) { py -3.11 -m venv $venv }
$py = Join-Path $venv "Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r (Join-Path $root "requirements-tts.txt")
& $py -m pip install --no-deps chatterbox-tts==0.1.7
& $py -c "import torch; print('torch', torch.__version__, '| cuda', torch.cuda.is_available())"
& $py -c "import chatterbox.mtl_tts, phonikud, piper_onnx, transformers; print('read-along voices ready')"
