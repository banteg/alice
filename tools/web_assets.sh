#!/usr/bin/env bash
# Keep the media-free Pages build and private Worker's static assets identical.
set -euo pipefail
site=${1:-build/wasm/site}
out=${2:-build/pages}
mkdir -p "$out"
cp "$site"/{index.html,style.css,Alice.svg,media.js,player.js,worker.js,saves.js,stream.js,fetch-media.js,alice.js,alice.wasm,client.wasm,game.wasm,LICENSE-sdl3.txt,LICENSE-sdl3_mixer.txt,LICENSE-libwebp.txt,PATENTS-libwebp.txt,LICENSE-opus.txt} "$out/"
