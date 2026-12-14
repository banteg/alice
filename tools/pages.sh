#!/usr/bin/env bash
# Cloudflare Pages runs this from a clean checkout on Linux.
set -eo pipefail

python3 -m venv build/tools
# shellcheck disable=SC1091
source build/tools/bin/activate
python -m pip install cmake==3.31.6 ninja==1.11.1.4
python tools/fetch_source.py

# Pin the installer as well as the compiler (emsdk 6.0.13).
git init -q build/emsdk
git -C build/emsdk fetch --depth=1 https://github.com/emscripten-core/emsdk.git 35659964bc2762fffec0d257997fb61475f765b7
git -C build/emsdk checkout -q --detach FETCH_HEAD
build/emsdk/emsdk install 6.0.13
build/emsdk/emsdk activate 6.0.13
# shellcheck disable=SC1091
source build/emsdk/emsdk_env.sh

emcmake cmake -S native -B build/wasm -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/wasm --parallel 3

# Only publish the player and dependency notices, even if the build tree changes.
mkdir -p build/pages
cp build/wasm/site/{index.html,style.css,Alice.svg,media.js,player.js,worker.js,alice.js,alice.wasm,client.wasm,game.wasm,LICENSE-sdl3.txt,LICENSE-sdl3_mixer.txt} build/pages/
