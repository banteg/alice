'use strict';

// Compact movies use a 30 Hz, 512 x 256 IVF sequence, with one displayed
// picture per packet. Keep only one movie and a short decode queue alive.
function moviePackets(bytes) {
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const u32 = i => view.getUint32(i, true);
    const count = u32(24);
    if (u32(0) !== 0x46494b44 || u32(4) !== 32 << 16 || u32(8) !== 0x31305641 ||
        u32(12) !== (256 << 16 | 512) || u32(16) !== 30 || u32(20) !== 1 ||
        !count || count > 10000) throw Error('Unsupported compact movie.');
    const packets = [];
    let pos = 32;
    for (let i = 0; i < count; ++i) {
        if (pos + 12 > bytes.length || u32(pos + 4) !== i || u32(pos + 8))
            throw Error('Invalid movie timestamp.');
        const size = u32(pos);
        pos += 12;
        if (!size || size > 512 * 256 || pos + size > bytes.length)
            throw Error('Invalid movie packet.');
        packets.push(bytes.subarray(pos, pos + size));
        pos += size;
    }
    if (pos !== bytes.length) throw Error('Unexpected data after movie.');
    return packets;
}

let software;
function loadAV1() {
    if (!software) {
        importScripts('av1.js');
        software = AliceAV1();
    }
    return software;
}

async function moviePlayer() {
    const config = {codec: 'av01.0.00M.08', codedWidth: 512, codedHeight: 256};
    let native = false;
    try { native = (await VideoDecoder.isConfigSupported(config)).supported; }
    catch { /* WebCodecs is optional. */ }
    const fallback = native ? null : await loadAV1();
    return bytes => new Movie(moviePackets(bytes), config, fallback);
}

class Movie {
    frames = [];
    sent = 0;
    shown = 0;
    closed = false;

    constructor(packets, config, fallback) {
        this.packets = packets;
        if (fallback) return this.useSoftware(fallback);
        try {
            this.surface = new OffscreenCanvas(512, 256).getContext('2d', {willReadFrequently: true});
            this.decoder = new VideoDecoder({
                output: frame => {
                    if (this.decoder) this.frames.push(frame);
                    else frame.close();
                },
                error: error => this.retry(error)
            });
            this.decoder.configure(config);
            this.feed();
        } catch (error) { this.retry(error); }
    }

    feed() {
        while (this.sent < this.packets.length && this.sent - this.shown < 20) {
            const i = this.sent++;
            this.decoder.decode(new EncodedVideoChunk({
                type: i % 60 === 0 ? 'key' : 'delta',
                timestamp: Math.round(i * 1000000 / 30), data: this.packets[i]
            }));
            if (this.sent === this.packets.length)
                this.decoder.flush().catch(error => this.retry(error));
        }
    }

    release() {
        if (this.decoder && this.decoder.state !== 'closed') this.decoder.close();
        this.decoder = null;
        for (const frame of this.frames) frame.close();
        this.frames.length = 0;
    }

    retry(error) {
        if (this.closed || this.retrying) return;
        this.retrying = true;
        console.warn('Switching AV1 decoder', error);
        this.release();
        loadAV1().then(module => {
            if (!this.closed) this.useSoftware(module);
        }).catch(e => { this.error = e; });
    }

    useSoftware(module) {
        this.module = module;
        this.input = module._beginMovie();
        if (!this.input) throw Error('Could not start the AV1 decoder.');
        // Resume at the preceding keyframe after a browser decoder failure.
        for (let i = this.shown - this.shown % 60; i < this.shown; ++i) this.decode(i);
    }

    decode(i) {
        const packet = this.packets[i];
        this.module.HEAPU8.set(packet, this.input);
        const ptr = this.module._decodeMovie(packet.length);
        if (!ptr) throw Error('Invalid AV1 movie frame.');
        return this.module.HEAPU8.subarray(ptr, ptr + 512 * 256 * 4);
    }

    // Return null while decoding and undefined at EOF. Never block the
    // worker event loop, which delivers video output and skip requests.
    next() {
        if (this.error) throw this.error;
        if (this.shown === this.packets.length) return;
        if (this.module) return this.decode(this.shown++);
        if (!this.frames.length) {
            this.waiting ??= performance.now();
            if (performance.now() - this.waiting > 2000) this.retry('No video output');
            return null;
        }
        this.waiting = null;
        const frame = this.frames.shift();
        try {
            this.surface.drawImage(frame, 0, 0);
            const pixels = this.surface.getImageData(0, 0, 512, 256).data;
            this.shown++;
            this.feed();
            return pixels;
        } catch (error) {
            this.retry(error);
            return null;
        } finally { frame.close(); }
    }

    close() {
        this.closed = true;
        this.release();
        this.module?._endMovie();
        console.log('AV1', this.module ? 'Wasm' : 'WebCodecs', this.shown, 'of', this.packets.length);
    }
}
