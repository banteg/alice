'use strict';
importScripts('alice.js', 'saves.js');

// Minizip does many short seeks around each central directory. Share a
// bounded cache across all opens, including independent handles to one PK3.
function mountMedia({FS, WORKERFS}, blobs) {
    const size = 128 * 1024;
    const pages = new Map();
    const read = WORKERFS.stream_ops.read;
    WORKERFS.stream_ops.read = (stream, buffer, offset, length, position) => {
        const node = stream.node;
        const total = Math.max(0, Math.min(length, node.size - position));
        let n = 0;
        while (n < total) {
            const start = Math.floor((position + n) / size) * size;
            const key = node.id + ':' + start;
            let page = pages.get(key);
            if (page) {
                pages.delete(key);
            } else {
                page = new Uint8Array(Math.min(size, node.size - start));
                if (read(stream, page, 0, page.length, start) !== page.length)
                    throw Error('Could not read ' + node.name + '. Select the installation again.');
                if (pages.size >= 128) pages.delete(pages.keys().next().value);
            }
            pages.set(key, page);
            const index = position + n - start;
            const count = Math.min(total - n, page.length - index);
            buffer.set(page.subarray(index, index + count), offset + n);
            n += count;
        }
        return total;
    };
    FS.mkdir('/game');
    FS.mount(WORKERFS, {blobs}, '/game');
}

let game, prefetch, done = false, lastError = '', mode, year;
function fail(error) {
    if (done) return;
    done = true;
    console.error(error);
    postMessage({type: 'error', message: lastError || error.message || String(error)});
}

function sync(populate) {
    return new Promise((resolve, reject) =>
        game.FS.syncfs(populate, error => error ? reject(error) : resolve()));
}

// IDBFS marks writes on close. Batch a frame's changes, serialize commits,
// and make quit wait for the last transaction, including changes made while
// a previous transaction was in flight. Never write back a partial restore.
let dirty = false, pending;
function persist() {
    dirty = true;
    if (!pending) {
        postMessage({type: 'storage', busy: true, message: 'Saving…'});
        pending = Promise.resolve().then(async () => {
            try {
                while (dirty) {
                    dirty = false;
                    await sync(false);
                }
                postMessage({type: 'storage', busy: false, message: 'Saved locally'});
                return true;
            } catch (error) {
                console.error(error);
                dirty = true;
                postMessage({type: 'storage', failed: true, message: 'Save failed. Check browser storage.'});
                return false;
            } finally {
                pending = null;
            }
        });
    }
    return pending;
}

async function initialize({canvas, blobs, streaming = false}) {
    // A local session never opens the network media cache.
    streaming = streaming && !blobs;
    year = streaming || blobs.some(b => b.name === 'base/pak5_mod.pk3') ? '2011' : '2000';
    if (!self.FileReaderSync || !self.requestAnimationFrame)
        throw Error('This browser cannot run the game in a worker. Try desktop Chrome.');
    // The local web bundle uses the same codecs, but stays on WORKERFS.
    const compact = blobs?.some(b => b.name === 'base/alice-web-v2.txt');
    const packed = streaming || compact || blobs.some(b => b.name === 'base/alice-web-v1.txt');
    if (compact) importScripts('movie.js');
    game = await Alice({
        canvas, streaming: packed, openMovie: compact ? await moviePlayer() : null,
        print: line => {
            console.log(line);
            // Start the first map only once New Game starts the opening.
            if (prefetch && line.endsWith('playing opening.roq')) prefetch();
            if (prefetch && line.startsWith('Server: ')) prefetch(line.slice(8).toLowerCase());
        },
        printErr: line => {
            if (line.startsWith('FATAL:')) lastError = line.slice(6).trim();
            else if (lastError && line && !line.startsWith('program exited')) lastError += ' ' + line;
            console.error(line);
        },
        onAbort: fail,
    });
    if (streaming) {
        importScripts('stream.js');
        prefetch = await mountStream(game);
    } else {
        mountMedia(game, blobs);
    }
    const {FS, IDBFS, GL} = game;
    FS.mkdir('/profiles');
    IDBFS.queuePersist = () => {};
    FS.mount(IDBFS, {autoPersist: true}, '/profiles');
    try { await sync(true); }
    catch { throw Error('Could not open saved games. Allow site storage and try again.'); }
    IDBFS.queuePersist = persist;
    const estimate = await navigator.storage?.estimate?.().catch(() => null);
    game.freeKB = estimate?.quota ? Math.max(0, Math.min(2147483647,
        Math.floor((estimate.quota - estimate.usage) / 1024))) : 2147483647;
    const context = GL.createContext(canvas, {
        majorVersion: 2, alpha: false, depth: true, stencil: true,
        antialias: false, enableExtensionsByDefault: false,
    });
    if (!context || !GL.makeContextCurrent(context)) throw Error('WebGL 2 is unavailable.');
    canvas.addEventListener('webglcontextlost', () => fail(Error('WebGL context lost. Reload the game.')));
}

async function start(data) {
    await initialize(data);
    const status = game.callMain(['--data', '/game', '--user-dir', '/profiles', '--language', data.language]);
    if (status) throw Error('Game startup failed.');
    postMessage({type: 'ready'});
    requestAnimationFrame(tick);
}

async function launch(data) {
    // An IDBFS sync reconciles the entire mount. A second writer with an
    // older view could otherwise erase saves created in the first tab.
    if (!navigator.locks) throw Error('Open this page on localhost or HTTPS to enable browser saves.');
    await navigator.locks.request('alice-profiles', {ifAvailable: true}, async lock => {
        if (!lock) throw Error('Alice is already running in another tab. Quit there before playing here.');
        await start(data);
        // The owner terminates this worker on quit or failure, releasing the lock.
        await new Promise(() => {});
    });
}

// Engine exit stops frames, but the profile and Web Lock belong to the worker.
// Keep both until the write succeeds or the player explicitly discards it.
let recovering = false;
async function finish() {
    quitting = true;
    recovering = false;
    if (await persist()) postMessage({type: 'quit'});
    else {
        recovering = true;
        postMessage({type: 'recovery'});
    }
}

let focused = true, quitting = false, padEnabled = true;
function tick() {
    if (done) return;
    try {
        if (focused || quitting) {
            const next = ['idle', 'menu', 'play'][game._AliceFrame()];
            if (mode !== next) {
                mode = next;
                postMessage({type: 'mode', mode});
            }
        }
        requestAnimationFrame(tick);
    } catch (error) {
        if (error.status !== 0) return fail(error);
        finish();
    }
}

onmessage = ({data}) => {
    if (done) return;
    if (recovering && data.type === 'export') {
        try { postMessage({type: 'export', year, file: exportSaves(game.FS, year)}); }
        catch (error) { postMessage({type: 'export', error: error.message}); }
        return;
    }
    if (recovering && data.type === 'retry') return finish();
    if (quitting) return;
    if (data.type === 'retry') return persist();
    if (data.type === 'start') {
        launch(data).catch(fail);
        return;
    }
    if (!game) return;
    try {
        switch (data.type) {
        case 'key':
            game.ccall('AliceKey', null, ['string', 'number', 'number', 'number'],
                [data.name, data.down, data.repeat, data.text]);
            break;
        case 'motion': game._AliceMotion(data.x, data.y, data.relative); break;
        case 'button': game._AliceButton(data.button, data.down); break;
        case 'wheel': game._AliceWheel(data.y); break;
        case 'pad':
            if (padEnabled && !game._AlicePad(...data.values)) {
                padEnabled = false;
                postMessage({type: 'no-pad'});
            }
            break;
        case 'focus':
            focused = data.focus;
            game._AliceFocus(focused);
            break;
        case 'quit':
            quitting = true;
            game._AliceQuit();
            break;
        }
    } catch (error) { fail(error); }
};
