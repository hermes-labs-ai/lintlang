#!/bin/bash
set -euo pipefail

readonly requested_version="${VERSION:-0.9.0}"

if [ "$(id -u)" -ne 0 ]; then
    echo "LintLang Feature must run as root during container build." >&2
    exit 1
fi

# Accept only an exact public release version, such as 0.9.0 or 1.0.0rc1.
# Ranges, extras, URLs, local versions, and pip options are rejected before the
# value is used in a path or package requirement.
if ! [[ "${requested_version}" =~ ^[0-9]+(\.[0-9]+)*((a|b|rc)[0-9]+)?(\.post[0-9]+)?(\.dev[0-9]+)?$ ]]; then
    echo "LintLang version must be an exact release version such as 0.9.0; found '${requested_version}'." >&2
    exit 1
fi
readonly install_root="/opt/lintlang-${requested_version}"

case "$(uname -m)" in
    x86_64|amd64|aarch64|arm64)
        ;;
    *)
        echo "LintLang Feature supports amd64 and arm64 only; found $(uname -m)." >&2
        exit 1
        ;;
esac

if [ ! -r /etc/os-release ]; then
    echo "LintLang Feature supports Debian/Ubuntu images; /etc/os-release is missing." >&2
    exit 1
fi

# Keep the support boundary aligned with the Feature documentation.  Merely
# having apt-get is not sufficient: several non-Debian images provide it as a
# compatibility tool while having incompatible package/runtime semantics.
# shellcheck disable=SC1091
. /etc/os-release
case "${ID:-}" in
    debian|ubuntu)
        ;;
    *)
        echo "LintLang Feature supports Debian/Ubuntu images; found '${ID:-unknown}'." >&2
        exit 1
        ;;
esac

# Build the isolated environment from the distribution interpreter, never from
# whichever python3 an image or user puts first on PATH.  Only missing
# distribution packages are installed; no Python package is added outside the
# LintLang virtual environment.
readonly system_python=/usr/bin/python3
missing_packages=()
for package in ca-certificates python3 python3-venv; do
    if ! dpkg-query -W -f='${Status}' "${package}" 2>/dev/null | grep -Fqx 'install ok installed'; then
        missing_packages+=("${package}")
    fi
done
if [ "${#missing_packages[@]}" -gt 0 ]; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    apt-get install --no-install-recommends -y "${missing_packages[@]}"
    rm -rf /var/lib/apt/lists/*
fi

if ! "${system_python}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
    echo "LintLang ${requested_version} requires Python 3.10 or newer; found $("${system_python}" --version)." >&2
    exit 1
fi

"${system_python}" -m venv "${install_root}"
# Wheels only: installing LintLang never runs a package build backend.
"${install_root}/bin/python" -m pip install \
    --disable-pip-version-check \
    --no-cache-dir \
    --no-input \
    --only-binary=:all: \
    "lintlang==${requested_version}"

ln -sfn "${install_root}/bin/lintlang" /usr/local/bin/lintlang
ln -sfn "${install_root}/bin/python" /usr/local/bin/lintlang-python

echo "Installed lintlang ${requested_version} in ${install_root}."
