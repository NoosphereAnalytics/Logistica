#!/usr/bin/env bash
set -euo pipefail

# System packages needed for scraping and PDF processing
COMMON_PACKAGES="chromium ffmpeg tesseract poppler curl git imagemagick yt-dlp"

install_system_packages() {
  if [[ "$OSTYPE" == "darwin"* ]]; then
    echo "Detected macOS, installing dependencies with Homebrew..."
    brew install ${COMMON_PACKAGES}
  elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
    echo "Detected Linux, installing dependencies with apt..."
    sudo apt-get update
    sudo apt-get install -y --no-install-recommends \
      ${COMMON_PACKAGES} \
      chromium-driver
  else
    echo "Unsupported operating system: $OSTYPE"; exit 1
  fi
}

install_python_deps_with_uv() {
  if ! command -v uv >/dev/null 2>&1; then
    echo "uv not found; attempting to install (https://astral.sh/uv)."
    # Best-effort install; may require manual step in locked-down environments
    curl -LsSf https://astral.sh/uv/install.sh | sh || {
      echo "Failed to install uv automatically; falling back to pip."; return 1; }
    export PATH="$HOME/.local/bin:$PATH"
  fi
  uv sync
}

install_system_packages
if ! install_python_deps_with_uv; then
  echo "Using pip fallback for Python dependencies..."
  install_python_deps_with_pip
fi

echo "All dependencies installed."
