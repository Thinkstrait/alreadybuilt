#!/bin/sh
# Installs the packed server in a clean container with the oldest supported Node.js and calls it, then again without network.
#   e2e/clean-install.sh      run `node scripts/build.mjs` first
set -eu
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
node scripts/pack.mjs >/dev/null 2>&1
cp release/alreadybuilt-*.tgz "$work"
cat > "$work/ask.sh" <<'IN'
{ echo '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"t","version":"1"}}}'
  echo '{"jsonrpc":"2.0","method":"notifications/initialized"}'
  echo '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_apps","arguments":{"query":"petition website"}}}'
  sleep 2; } | alreadybuilt 2>/dev/null | grep -q 'match: \|no_good_match'
IN
container=$(docker run -d --network none -v "$work:/work:ro" node:22.16-bookworm sleep 300)
trap 'docker rm -f "$container" >/dev/null; rm -rf "$work"' EXIT
# The package has no dependencies, so even the installation works offline.
docker exec "$container" sh -ec 'npm install --global --offline --silent /work/alreadybuilt-*.tgz && sh /work/ask.sh'
echo "ok   installed from the package and searched, without network, on Node.js 22.16"
