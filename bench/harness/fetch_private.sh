#!/bin/bash
# Gets the private benchmark repository into DIR/bench and its results branch into DIR/results. Usage: fetch_private.sh DIR
# Prints nothing but its status, because the log of the workflow is public.
set -euo pipefail
dir=$1 url=${BENCH_REPO_URL:-https://github.com/thinkstrait/alreadybuilt-bench}
mkdir -p "$dir"
exec 3>&1 > "$dir/fetch.log" 2>&1
trap 'echo "private repository: failed" >&3' ERR
git clone -q --depth 1 --branch "${BENCH_REF:-main}" "$url" "$dir/bench"
if git ls-remote --exit-code --heads "$url" results; then
  # Raw logs are large, so only the small result files are downloaded.
  git clone -q --depth 1 --filter=blob:none --no-checkout --branch results "$url" "$dir/results"
  git -C "$dir/results" sparse-checkout set --no-cone '/results/**/*.json'
  git -C "$dir/results" checkout -q results
else
  git init -q -b results "$dir/results"
  git -C "$dir/results" remote add origin "$url"
fi
echo "private repository: ok" >&3
