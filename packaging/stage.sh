#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
target="${1:?pass an empty destination directory}"
mkdir -p "$target"
if [ -n "$(ls -A "$target")" ]; then echo "Destination must be empty" >&2; exit 1; fi
mkdir -p "$target/.github/workflows" "$target/packaging" "$target/tests/fixtures" "$target/release"
cp .gitignore LICENSE pyproject.toml check.py brief.py "$target/"
cp packaging/README.zh-CN.md "$target/README.md"
cp packaging/desktop-ci.yml "$target/.github/workflows/desktop.yml"
cp packaging/{build.py,notices.py,test_loopback.py,README.zh-CN.md,desktop-ci.yml,dmg.sh,stage.sh,applemusic-mcp.LICENSE,xlsxwriter.LICENSE} "$target/packaging/"
cp tests/{test_*.py,py01.py,2021-spring.sha256} "$target/tests/"
cp tests/fixtures/2021-spring{,-review,-catalog}.json "$target/tests/fixtures/"
find src/animemusicsync -type f -name '*.py' | while read -r file; do
    mkdir -p "$target/$(dirname "$file")"
    cp "$file" "$target/$file"
done
cp .cache/py08/SHA256SUMS "$target/release/"
