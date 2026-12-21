#!/usr/bin/env bash
# Build release artifacts: dist/vX.Y.Z/unity-perf-playbook-X.Y.Z.{zip,skill}
# .skill is byte-identical (renamed). Excludes hidden files (macOS .DS_Store).
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION=$(cat VERSION | tr -d '[:space:]')
OUT="dist/v${VERSION}"
mkdir -p "$OUT"
rm -f "$OUT"/unity-perf-playbook-*
( cd skills && zip -r -X "../$OUT/unity-perf-playbook-$VERSION.zip" unity-perf-playbook \
    -x "*.DS_Store" -x "*/.DS_Store" ) > /dev/null
cp "$OUT/unity-perf-playbook-$VERSION.zip" "$OUT/unity-perf-playbook-$VERSION.skill"
shasum -a 256 "$OUT"/unity-perf-playbook-$VERSION.* 
echo "built: $OUT/"
python3 tools/qa.py --zip "$OUT/unity-perf-playbook-$VERSION.zip"