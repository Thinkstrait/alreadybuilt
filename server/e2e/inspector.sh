#!/bin/sh
# Checks the built server with the official MCP Inspector: it lists the tools and calls each one.
set -eu
cd "$(dirname "$0")/.."
target=$(mktemp -d)/app
inspect() {
  npx --yes @modelcontextprotocol/inspector@2.20.0 --cli node dist/alreadybuilt.mjs "$@" 2>/dev/null
}
expect() {
  if grep -q "$2"; then echo "ok   $1"; else echo "FAIL $1"; exit 1; fi
}
inspect --method tools/list | expect "tools/list" '"name": "use_app"'
inspect --method tools/call --tool-name search_apps --tool-arg query="link shortener" --tool-arg limit=2 | expect search_apps "id: adhocore--go-urlsh"
inspect --method tools/call --tool-name get_app --tool-arg id=adhocore--go-urlsh | expect get_app "not_included:"
inspect --method tools/call --tool-name use_app --tool-arg id=adhocore--go-urlsh --tool-arg target_dir="$target" | expect use_app "Copied .* files"
test -f "$target/ATTRIBUTION.md"
rm -rf "$(dirname "$target")"
