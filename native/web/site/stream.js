'use strict';

// Only the game worker blocks on a cold read. A separate worker can continue
// fetching, verifying, caching and issuing read-ahead requests during callMain
// and synchronous map loads. Neither worker has access to the save mount here.
async function mountStream({FS, WORKERFS}) {
    if (!self.crossOriginIsolated || !self.SharedArrayBuffer)
        throw Error('Streaming requires cross-origin isolation. Choose a local folder instead.');
    const fetcher = new Worker('fetch-media.js');
    const shared = new SharedArrayBuffer(4 + 1024 * 1024);
    const state = new Int32Array(shared, 0, 1);
    const bytes = new Uint8Array(shared, 4);
    const manifest = await new Promise((resolve, reject) => {
        fetcher.onerror = () => reject(Error('Could not start the download worker.'));
        fetcher.onmessage = ({data}) => {
            if (data.type === 'manifest') resolve(data.manifest);
            else if (data.type === 'error') reject(Error(data.message));
            else postMessage(data);
        };
        fetcher.postMessage({type: 'start', shared});
    });

    const hot = new Map();
    let memory = 0;
    function readChunk(index) {
        let chunk = hot.get(index);
        if (chunk) {
            hot.delete(index);
        } else {
            Atomics.store(state, 0, 0);
            fetcher.postMessage({type: 'read', index});
            if (Atomics.wait(state, 0, 0, 250) === 'timed-out') {
                postMessage({type: 'buffering', busy: true});
                const result = Atomics.wait(state, 0, 0, 60000);
                postMessage({type: 'buffering', busy: false});
                if (result === 'timed-out') {
                    console.error('Timed out reading media chunk', index);
                    throw Error('Media download timed out. Reload to retry or choose a local folder.');
                }
            }
            const length = Atomics.load(state, 0);
            if (length < 0) throw Error(new TextDecoder().decode(Uint8Array.from(bytes.subarray(0, -length))));
            if (length !== manifest.chunks[index][1]) throw Error('Incomplete media chunk.');
            chunk = bytes.slice(0, length);
            memory += length;
            while (memory > 16 * 1024 * 1024) {
                const oldest = hot.keys().next().value;
                memory -= hot.get(oldest).length;
                hot.delete(oldest);
            }
        }
        hot.set(index, chunk);
        return chunk;
    }

    const blobs = Object.entries(manifest.files).map(([name, ids]) => {
        let size = 0;
        const parts = ids.map(index => {
            size += manifest.chunks[index][1];
            return {index, end: size};
        });
        return {name: 'base/' + name, data: {size, parts}};
    });
    WORKERFS.stream_ops.read = (stream, buffer, offset, length, position) => {
        const {parts, size} = stream.node.contents;
        const total = Math.min(length, size - position);
        if (total <= 0) return 0;
        let i = parts.findIndex(part => part.end > position);
        let n = 0;
        while (n < total) {
            const start = i ? parts[i - 1].end : 0;
            const part = parts[i++];
            const chunk = readChunk(part.index);
            const count = Math.min(total - n, part.end - position - n);
            const from = position + n - start;
            buffer.set(chunk.subarray(from, from + count), offset + n);
            n += count;
        }
        return n;
    };
    FS.mkdir('/game');
    FS.mount(WORKERFS, {blobs}, '/game');
    return target => fetcher.postMessage({type: 'map', target});
}
