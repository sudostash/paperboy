#!/usr/bin/env bash
# Build Paperboy.app, the desktop app as a Mac app you open from the Finder or the Dock.
#
#   packaging/macos/build.sh
#
# Writes dist/Paperboy.app and dist/Paperboy-<version>-macOS-<arch>.zip (the app for
# another Mac of the same kind: Apple silicon or Intel, whichever builds it). The app
# carries its own Python and every Python part of Paperboy, the scan extra included;
# qpdf, Tesseract, LibreOffice, ClamAV and veraPDF stay outside programs that the app
# finds if they are installed. It isn't signed by a developer, so macOS asks before
# opening a copy downloaded from elsewhere (see the README).
#
# The build happens in its own virtualenv under build/ (git-ignored), made with uv, and
# ends by running the app's self-check (Paperboy --check) on the app it built.
#
# Needs: macOS and uv (https://docs.astral.sh/uv/).
set -euo pipefail

cd "$(dirname "$0")/../.."
if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "Paperboy.app can only be built on macOS" >&2
  exit 2
fi
UV="${UV:-$(command -v uv || true)}"
if [[ -z "$UV" ]]; then
  echo "uv is required: https://docs.astral.sh/uv/getting-started/installation/" >&2
  exit 2
fi

PYTHON=3.13
PYINSTALLER=6.22.3
ENV=build/mac-env

[[ -x "$ENV/bin/python" ]] || "$UV" venv -q --python "$PYTHON" "$ENV"
VIRTUAL_ENV="$ENV" "$UV" pip install -q --python "$ENV/bin/python" \
  ".[app,scan]" "pyinstaller==$PYINSTALLER"

"$ENV/bin/python" packaging/macos/make_icon.py build/Paperboy.icns >/dev/null
rm -rf dist/Paperboy dist/Paperboy.app
"$ENV/bin/pyinstaller" --noconfirm --clean --log-level WARN \
  --distpath dist --workpath build/pyinstaller packaging/macos/paperboy.spec
rm -rf dist/Paperboy          # the folder the .app was made from

echo "Checking the app:"
dist/Paperboy.app/Contents/MacOS/Paperboy --check

VERSION=$("$ENV/bin/python" -c "import paperboy; print(paperboy.__version__)")
ZIP="dist/Paperboy-$VERSION-macOS-$(uname -m).zip"
rm -f "$ZIP"
ditto -c -k --sequesterRsrc --keepParent dist/Paperboy.app "$ZIP"
echo "Built dist/Paperboy.app and $ZIP ($(du -sh dist/Paperboy.app | cut -f1) unzipped)"
