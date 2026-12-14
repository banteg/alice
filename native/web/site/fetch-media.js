'use strict';

// The manifest selects immutable objects in one same-origin R2 binding.
// Only the owner of the player Web Lock starts this worker.
const root = '/media/';
const MiB = 1024 * 1024;
let manifest, state, bytes, directory;
let resident = 0, budget = 0;
const cache = new Map();
const pending = new Map();
const queue = new Set();
const seen = new Set();
let active = 0;

function validate(value) {
    const {chunks, files, groups, ahead, route} = value;
    const id = n => Number.isInteger(n) && n >= 0 && n < chunks.length;
    const list = ids => Array.isArray(ids) && ids.length && ids.every(id);
    const packs = ['0', '1_large', '2', '3', '4_english', '5_mod'];
    const path = /^(?:pak(?:0|1_large|2|3|4_english|5_mod)\.pk3|music\/\d+\.mp3|(?:INT\/)?[\w-]+\.(?:cfg|scr|urc|tga))$/;
    if (value.version !== 1 || !Array.isArray(chunks) || chunks.length > 8192 ||
        !chunks.every(([hash, n]) => /^[a-f0-9]{64}$/.test(hash) && Number.isInteger(n) && n > 0 && n <= MiB) ||
        !packs.every(suffix => files['pak' + suffix + '.pk3']) ||
        !Object.entries(files).every(([key, ids]) => path.test(key) && list(ids)) ||
        !groups.menu || !Object.values(groups).every(list) ||
        !Object.entries(ahead).every(([i, j]) => id(+i) && id(j)) ||
        !Array.isArray(route) || route[0] !== 'gvillage' ||
        !route.every(target => typeof target === 'string' && Object.hasOwn(groups, target.split('$')[0])))
        throw Error('Incompatible media release. Choose a local game folder.');
    return value;
}

async function valid(data, hash, size) {
    if (data.byteLength !== size) return false;
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', data));
    return Array.from(digest, byte => byte.toString(16).padStart(2, '0')).join('') === hash;
}

async function disk(hash, size, data) {
    if (!directory) return;
    if (data) {
        if (size > budget) return;
        budget -= size;
    }
    let handle;
    try {
        const file = await directory.getFileHandle(hash, {create: !!data});
        handle = await file.createSyncAccessHandle();
        if (data) {
            handle.truncate(0);
            if (handle.write(data, {at: 0}) !== size) directory = null;
        } else if (handle.getSize() === size) {
            const result = new Uint8Array(size);
            if (handle.read(result, {at: 0}) === size) return result;
        }
    } catch (error) {
        // A full or unavailable cache must never prevent playing or saving.
        if (error.name !== 'NotFoundError') directory = null;
    } finally {
        try { handle?.close(); } catch { directory = null; }
    }
}

async function load(index) {
    const [hash, size] = manifest.chunks[index];
    let data = await disk(hash, size);
    if (!data || !await valid(data, hash, size)) {
        for (let attempt = 0; ; attempt++) {
            try {
                const response = await fetch(root + hash, {
                    cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(20000),
                });
                if (!response.ok) throw Error('Media request failed (' + response.status + ').');
                data = new Uint8Array(await response.arrayBuffer());
                if (!await valid(data, hash, size)) throw Error('Media integrity check failed.');
                break;
            } catch (error) {
                if (attempt) throw error;
            }
        }
        await disk(hash, size, data);
    }
    resident += size;
    cache.set(hash, data);
    seen.add(hash);
    while (resident > 48 * MiB) {
        const oldest = cache.keys().next().value;
        resident -= cache.get(oldest).length;
        cache.delete(oldest);
    }
    return data;
}

function get(index) {
    const [hash] = manifest.chunks[index];
    const data = cache.get(hash);
    if (data) {
        cache.delete(hash);
        cache.set(hash, data);
        return Promise.resolve(data);
    }
    if (!pending.has(hash))
        pending.set(hash, load(index).finally(() => pending.delete(hash)));
    return pending.get(hash);
}

// Foreground and sequential reads bypass the speculative queue.
function pump() {
    while (active < 4 && queue.size) {
        const id = queue.values().next().value;
        queue.delete(id);
        active++;
        get(id).catch(() => {}).finally(() => { active--; pump(); });
    }
}

function warm(target, replace = true) {
    if (replace) queue.clear();
    for (const id of manifest.groups[target.split('$')[0]] || []) {
        if (!seen.has(manifest.chunks[id][0])) queue.add(id);
    }
    pump();
}

let nextMap;
function advance(target) {
    clearTimeout(nextMap);
    warm(target);
    const i = manifest.route.indexOf(target);
    if (i >= 0 && i + 1 < manifest.route.length) {
        // On a slow connection, finish this map's queue before the next one.
        nextMap = setTimeout(() => warm(manifest.route[i + 1], false), 5000);
    }
}

async function read(index) {
    let length;
    try {
        // Only follow a bounded distance beyond an actual read. Skipping a
        // movie or switching music stops the chain automatically.
        const current = get(index);
        let next = index;
        for (let i = 0; i < 2; ++i) {
            next = manifest.ahead[next];
            if (next === undefined) break;
            get(next).catch(() => {});
        }
        const data = await current;
        bytes.set(data);
        length = data.length;
    } catch (error) {
        const message = new TextEncoder().encode(error.message + ' Reload to retry or choose a local folder.');
        bytes.set(message);
        length = -message.length;
    }
    Atomics.store(state, 0, length);
    Atomics.notify(state, 0);
}

async function start(shared) {
    state = new Int32Array(shared, 0, 1);
    bytes = new Uint8Array(shared, 4);
    const response = await fetch(root + 'manifest.json', {
        cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(15000),
    });
    if (!response.ok) throw Error('Streaming is unavailable. Choose a local game folder.');
    manifest = validate(await response.json());
    try {
        // Leave room for saves and settings on the same origin.
        const {quota, usage} = await navigator.storage.estimate();
        budget = Math.max(0, quota - usage - 64 * MiB) || 0;
        const storage = await navigator.storage.getDirectory();
        directory = await storage.getDirectoryHandle('alice-media-v1', {create: true});
    } catch { /* Continue with the in-memory cache. */ }
    const ids = manifest.groups.menu;
    const total = ids.reduce((n, i) => n + manifest.chunks[i][1], 0);
    let loaded = 0, cursor = 0;
    async function fetchMenu() {
        while (cursor < ids.length) {
            const data = await get(ids[cursor++]);
            loaded += data.length;
            postMessage({type: 'progress', loaded, total});
        }
    }
    await Promise.all(Array.from({length: 6}, fetchMenu));
    postMessage({type: 'manifest', manifest});
}

onmessage = ({data}) => {
    switch (data.type) {
    case 'start':
        start(data.shared).catch(error => postMessage({type: 'error', message: error.message}));
        break;
    case 'read': read(data.index); break;
    case 'map':
        if (data.target) advance(data.target);
        else warm(manifest.route[0]);
        break;
    }
};
