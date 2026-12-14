// Test the actual download worker without game files, a browser or an R2 account.
const assert = require('node:assert/strict');
const {createHash, webcrypto} = require('node:crypto');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const vm = require('node:vm');

const source = readFileSync(join(__dirname, '../../native/web/site/fetch-media.js'), 'utf8');
const data = Uint8Array.of(1, 2, 3, 4);
const bad = Uint8Array.of(4, 3, 2, 1);
const hash = createHash('sha256').update(data).digest('hex');
const packs = ['0', '1_large', '2', '3', '4_english', '5_mod'];
function release() {
    return {
        version: 1, chunks: [[hash, data.length]],
        files: Object.fromEntries(packs.map(suffix => ['pak' + suffix + '.pk3', [0]])),
        groups: {menu: [0], gvillage: [0]}, route: ['gvillage'], ahead: {},
    };
}

function worker({cached, replies = [], quota = 128, manifest = release()} = {}) {
    const requests = [], writes = [], messages = [];
    const handle = {
        getSize: () => cached?.length,
        read: out => { out.set(cached); return cached.length; },
        write: buffer => { writes.push([...buffer]); return buffer.length; },
        truncate() {}, close() {},
    };
    const storage = {
        estimate: async () => ({quota: quota * 2**20, usage: 0}),
        getDirectory: async () => ({
            getDirectoryHandle: async () => ({
                getFileHandle: async () => ({createSyncAccessHandle: async () => handle}),
            }),
        }),
    };
    const ctx = vm.createContext({
        crypto: webcrypto, AbortSignal, TextEncoder, onmessage: null,
        navigator: {storage}, postMessage: message => messages.push(message),
        fetch: async path => {
            if (path === '/media/manifest.json') return Response.json(manifest);
            requests.push(path);
            return new Response(replies.shift() ?? bad);
        },
    });
    vm.runInContext(source, ctx);
    return {ctx, requests, writes, messages, start: () => ctx.start(new SharedArrayBuffer(1024))};
}

test('only verified bytes enter the cache, failed checks get one retry', async () => {
    const w = worker({cached: bad, replies: [bad, data]});
    await w.start();
    assert.deepEqual(w.requests, ['/media/' + hash, '/media/' + hash]);
    assert.deepEqual(w.writes, [[...data]]);
    assert.equal(w.messages.at(-1).type, 'manifest');
    const broken = worker();
    await assert.rejects(broken.start, /integrity/);
    assert.equal(broken.requests.length, 2);
    assert.equal(broken.writes.length, 0);
});

test('read a verified cached object without making a download', async () => {
    const w = worker({cached: data});
    await w.start();
    assert.deepEqual(w.requests, []);
    assert.deepEqual(w.writes, []);
});

test('under storage pressure, share one memory-only download by hash', async () => {
    const manifest = release();
    manifest.chunks.push([hash, data.length]);
    manifest.groups.menu.push(1);
    const w = worker({quota: 32, replies: [data], manifest});
    await w.start();
    assert.equal(w.requests.length, 1);
    assert.deepEqual(w.writes, []);
    assert.deepEqual([...(await w.ctx.get(1))], [...data]);
    assert.equal(w.requests.length, 1);
});

test('reject invalid release paths, references and sizes before any chunk request', async () => {
    for (const modify of [
        m => { m.files['../profiles/config.cfg'] = [0]; },
        m => { m.chunks[0][1] = 1024 * 1024 + 1; },
        m => { m.chunks[0][0] = 'bogus'; },
        m => { m.groups.menu.push(2); },
        m => { delete m.files['pak0.pk3']; },
        m => { m.ahead[0] = -1; },
    ]) {
        const manifest = release();
        modify(manifest);
        const w = worker({manifest});
        await assert.rejects(w.start, /Incompatible/);
        assert.deepEqual(w.requests, []);
    }
});

test('R2 serves only the index and content-addressed objects through GET and HEAD', async () => {
    const {default: handler} = await import('../../deploy/stream.js');
    const object = {size: data.length, body: data, httpEtag: '"test"'};
    const env = {MEDIA: {get: async () => object, head: async () => object}};
    const request = (key, method = 'GET') =>
        handler.fetch(new Request('https://localhost/media/' + key, {method}), env);
    assert.equal((await request('manifest.json')).headers.get('Content-Type'), 'application/json');
    assert.deepEqual(new Uint8Array(await (await request(hash)).arrayBuffer()), data);
    assert.equal((await request(hash, 'HEAD')).body, null);
    assert.equal((await request('pak0.pk3')).status, 404);
    assert.equal((await request(hash, 'POST')).status, 405);
});

test('the filesystem reads across uneven chunk boundaries and respects EOF', async () => {
    const pieces = [Uint8Array.of(10, 11, 12), Uint8Array.of(13), Uint8Array.of(14, 15)];
    const requests = [];
    class Fetcher {
        postMessage({type, shared, index}) {
            if (type === 'start') {
                this.shared = shared;
                this.onmessage({data: {type: 'manifest', manifest: {
                    files: {'pak0.pk3': [0, 1, 2]},
                    chunks: pieces.map(piece => [null, piece.length]),
                }}});
            } else {
                requests.push(index);
                new Uint8Array(this.shared, 4).set(pieces[index]);
                Atomics.store(new Int32Array(this.shared, 0, 1), 0, pieces[index].length);
            }
        }
    }
    const ctx = vm.createContext({self: {crossOriginIsolated: true, SharedArrayBuffer}, Worker: Fetcher});
    vm.runInContext(readFileSync(join(__dirname, '../../native/web/site/stream.js'), 'utf8'), ctx);
    let stream;
    const FS = {
        mkdir() {},
        mount(fs, {blobs}) { stream = {node: {contents: blobs[0].data}}; },
    };
    const WORKERFS = {stream_ops: {}};
    await ctx.mountStream({FS, WORKERFS});
    const output = new Uint8Array(8);
    const {read} = WORKERFS.stream_ops;
    assert.equal(read(stream, output, 1, 7, 2), 4);
    assert.deepEqual([...output], [0, 12, 13, 14, 15, 0, 0, 0]);
    assert.equal(read(stream, output, 0, 1, 6), 0);
    assert.equal(read(stream, output, 0, 1, 0), 1);
    assert.equal(output[0], 10);
    assert.deepEqual(requests, [0, 1, 2]);
});
