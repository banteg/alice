# Private streaming

The [streaming Worker](stream.js) serves a media-free player and a private R2 binding on one origin. **Play in English** starts the 2011 edition. Picking or dropping a folder selects that installation exclusively. It keeps the original codecs, 2000 or 2011 edition and available languages. The launcher makes no media requests until the player chooses streaming.

The ordinary [public site](site.js) and `just web-serve` only offer local play. Keep retail files, converted objects, traces, emulator state and captures out of Git and Pages. The release is still game data. Only use a private source you are allowed to serve.

## Try it locally

Start with the [WebAssembly prerequisites](../DEVELOPING.md#webassembly), desktop Chrome and the [2011 reference set](../DEVELOPING.md#prepare-private-references). Packaging needs a C compiler, pkg-config, SDL3, libwebp and libopus. The preview uses Node with Wrangler 4 installed via npm. The tested versions were SDL 3.4.18, libwebp 1.6.0, Opus 1.6.1 and Wrangler 4.151.3.

Run these from the repository root. If you already have the Easy journal under `build/campaign/win-2011/input/easy`, skip the campaign command. Reuse a completed trace under `build/trace` until file access or campaign routing changes.

```sh
just setup
just campaign --edition win-2011 --difficulty easy
just stream-trace
just stream-pack
just stream-serve
```

Open [127.0.0.1:8787](http://127.0.0.1:8787/). The [seeder](../tools/stream_seed.cjs) uses Wrangler's [local bindings](https://developers.cloudflare.com/workers/wrangler/api/#getplatformproxy) in `build/local-r2`. It never contacts a remote bucket. To change the port, pass it to both `stream-serve` and `stream-check`. As with the folder player, saves are per origin and edition. The 2011 folder and stream use the same profile on the same origin.

Run the checks in a second terminal.

```sh
just test
just stream-test
just stream-check
just stream-check 8787 --campaign
just web-check
```

The first two commands work without retail data. The [browser checks](../tools/web_test.py) use a fresh profile, start a local folder on the streaming host, measure media requests, restart with a warm cache, exercise normal gameplay and verify saves. The campaign check replays 125,192 ticks, compares 11,670 player samples against the Easy journal and reloads the last checkpoint. `just web-check` covers both local editions and the 2011 language packs.

## Local web bundle

After `just stream-pack`, choose a local ZIP. The [packager](../tools/web_bundle.py) checks the size and SHA-256 of every source object. Both options work offline without R2.

| Command | Output | Size | Movies | Music |
| --- | --- | ---: | --- | --- |
| `just web-bundle` | `build/Alice-Web.zip` | 405.97 MiB | Original RoQ | Original MP3 |
| `just web-compact` | `build/Alice-Web-Compact.zip` | 298.33 MiB | AV1 | Stereo Opus at 96 kbit/s |

The [compact encoder](../tools/compact.py) also requires FFmpeg with SVT-AV1 and libopus. The smaller ZIP trades some quality for space. It keeps all four movies at 512 × 256 and 30 fps, all 33 music tracks and all textures. It uses lossy WebP at quality 98 for 808 opaque scenery textures where the result is smaller and passes a 40 dB RGB PSNR threshold. Interface, character and transparent textures retain the original bundle's encoding. Sizes and counts are from the English reference build.

Drop either ZIP or its extracted folder onto the web player. Stored entries let the player read slices without unpacking. Recompressing the ZIP changes that layout. Keep each extracted folder separate from other bundles and desktop installations. Both versions share the browser's 2011 save profile.

Run `just web-check --bundle build/Alice-Web-Compact.zip` or pass the original bundle or an extracted folder. The check opens a bundle autosave with the reference installation and a reference quicksave with the bundle. Add `--campaign` to replay the full Easy journal. For a separate check of all four compact movies, use `--compact-movies` with the compact bundle. The test compares frame counts against the retail RoQs and checks cinematic audio and exit.

## Transfer sizes

On the pinned 2011 installation, the multilingual base directory is 945.74 MiB and the English input is 640.12 MiB. The packed release has 1,145 distinct objects totaling 405.69 MiB plus a 107,434-byte index.

| Milestone | Cumulative media requested in Chrome |
| --- | ---: |
| Open the launcher or choose a local folder | 0 |
| Cold menu, frame 300 | 10.30 MiB |
| Player control after skipping the opening, frame 620 | 25.29 MiB |
| Restart at the menu with a warm disk cache | Index only |

These are object sizes for all media GETs through each sample in a loopback run, including the manifest, music read-ahead and any prefetch. Timing can change the amount of speculative work. HTTP overhead and the player are separate. The player files total 4.56 MiB uncompressed, excluding notices. The streamed gameplay and save checks ran in Chrome 158, Firefox 162 and WebKit 27.2. The transfer and local override assertions run in Chromium, where Playwright reports the nested worker requests.

## How reads work

- The [packer](../tools/stream_pack.py) checks hashes against the 2011 allowlist and uses file opens from the real browser campaign to group data. It keeps the search path, names, central directory order and alternate skin names. Unvisited assets stay available on demand. The trace guides prefetching and never limits what can be read.
- The release stores lossless WebP for 2,974 FTX and 293 interface textures. The encoder checks every RGBA byte, including hidden RGB under transparent pixels. The 1,896 mono PCM clips use Opus at a target 48 kbit/s. The decoder removes encoder delay and restores the original sample count, rate and RIFF metadata. The original 33 MP3s stream separately so the mixer need not read a whole song to determine its duration.
- The [game worker](../native/web/site/stream.js) mounts a read-only file view backed by a 16 MiB cache. A second [download worker](../native/web/site/fetch-media.js) verifies SHA-256 and byte counts before serving reads. A cold synchronous read waits on a shared buffer in the game worker. The page remains responsive. Streaming requires a secure, cross-origin isolated origin. The Worker sets the isolation headers and enables the button.
- The menu preloads 27 objects totaling 9.70 MiB. New Game starts warming the village during the opening movie. On map entry the loader warms shared assets for that map, then queues the next recorded destination after five seconds. Demand reads bypass this queue. Regular objects are at most 1 MiB. Movies and songs use 256 KiB chunks with two chunks of read-ahead, so skipping a movie stops further reads.
- A 48 MiB memory cache backs the downloader. Where available, verified objects persist under `alice-media-v1` in the origin private file system. The worker budgets space for new objects after reserving 64 MiB for saves and settings. On cache failure, it continues in memory. The mutable manifest is fetched on every launch. Saves remain in IndexedDB.

## Video evaluation

Run `just stream-video` with FFmpeg built with libx264, libvpx and SVT-AV1. The [benchmark](../tools/stream_video.py) decoded all 6,045 frames from the four movies, checked each frame count and aligned both inputs by frame number. It used 512 × 256 at 30 fps, 8-bit 4:2:0 video, two-second keyframes and Matroska output. Audio is separate. The comparison below used FFmpeg 9.0.2.

| Video | Four movies | Opening | Opening SSIM | Ending SSIM |
| --- | ---: | ---: | ---: | ---: |
| Original RoQ in retail PK3 | 85.76 MiB | 54.91 MiB | Reference | Reference |
| H.264, slow CRF 18 | 33.33 MiB | 20.07 MiB | 0.9786 | 0.9769 |
| VP9, cpu-used 3 CRF 24 | 39.77 MiB | 24.09 MiB | 0.9783 | 0.9750 |
| AV1, preset 5 CRF 24 | 20.80 MiB | 13.06 MiB | 0.9752 | 0.9706 |

AV1 saved the most bytes at these settings. H.264 retained slightly higher measured similarity for the longer movies. This compares specific encodes at different quality levels. The stream, original web ZIP and retail folders keep RoQ. The compact ZIP uses IVF packets with the same AV1 settings. The game still controls timing, audio and skipping. Its worker tries WebCodecs first and loads a separate libaom Wasm decoder if AV1 is unavailable or decoding fails.

## Connect a private bucket

The [example configuration](stream.toml) has no public route, workers.dev endpoint or preview URLs. Use a dedicated private bucket and protect the entire hostname, including `/media/*`, with an access policy before routing traffic. The Worker itself does not authenticate visitors. It serves only GET and HEAD requests for the manifest and lowercase SHA-256 keys through the [R2 binding](https://developers.cloudflare.com/r2/api/workers/workers-api-reference/). The browser needs no bucket credentials.

For an authorized private deployment, set the `MEDIA` bucket name and protected hostname in your deployment configuration. From the repository root, prepare the same static file allowlist as Pages and check the bindings without publishing.

```sh
just web
bash tools/web_assets.sh
wrangler deploy --config deploy/stream.toml --dry-run
```

Keep the player and media release compatible. Upload only objects referenced by the new manifest. Publish the index last and retain old objects while older clients may still be playing. For example, with a [configured rclone remote](https://developers.cloudflare.com/r2/examples/rclone/) named `r2` and a private bucket named `alice-media`, use the following upload sequence.

```sh
set -eu
jq -r '.chunks[][0]' build/stream/manifest.json | sort -u > build/stream-keys.txt
rclone copy build/stream r2:alice-media --files-from build/stream-keys.txt --immutable
rclone check build/stream r2:alice-media --files-from build/stream-keys.txt --one-way
rclone copyto build/stream/manifest.json r2:alice-media/manifest.json
```

Deploy the private Worker with `wrangler deploy --config deploy/stream.toml` once the protected route is ready. Verify the access policy for the launcher and the manifest. Leave the public Pages and `alice-site` configuration unchanged.
