#!/usr/bin/env bash
set -euo pipefail

# Enclave includes Python and venv in its base image.
venv="$HOME/.local/share/enclave-lintlang/venv"
python3 -m venv "$venv"
"$venv/bin/python" -m pip install --disable-pip-version-check --no-input \
    --no-cache-dir --only-binary=:all: 'lintlang==0.10.0'
mkdir -p "$HOME/.local/bin"
ln -s "$venv/bin/lintlang" "$HOME/.local/bin/lintlang"
