#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
base="$PWD/.cache/py08"
app="$base/dist/AnimeMusicSync.app"
stage=$(mktemp -d "$base/stage.XXXXXX")
trap 'rm -rf "$stage"' EXIT
codesign --verify --deep --strict "$app"
ditto --noextattr --norsrc "$app" "$stage/AnimeMusicSync.app"
cp packaging/README.zh-CN.md "$stage/使用说明.md"
cp LICENSE "$stage/LICENSE"
ln -s /Applications "$stage/Applications"
out="$base/AnimeMusicSync-macOS-$(uname -m).dmg"
hdiutil create -quiet -fs HFS+ -format UDZO -volname AnimeMusicSync -srcfolder "$stage" "$out"
hdiutil verify -quiet "$out"
(cd "$base" && shasum -a 256 "$(basename "$out")" >SHA256SUMS)
