'use strict';
const byId = id => document.getElementById(id);
const files = byId('files');
const choose = byId('choose');
const archive = byId('archive');
const chooseArchive = byId('choose-archive');
const play = byId('play');
const stream = byId('stream');
const remote = byId('remote');
const progress = byId('progress');
const canStream = document.documentElement.hasAttribute('data-stream') && window.crossOriginIsolated;
const language = byId('language');
const canvas = document.querySelector('canvas');
const view = byId('screen');
const sound = byId('sound');
const notice = byId('notice');
const storage = byId('storage');
const recovery = byId('recovery');
const result = byId('recovery-status');
let worker, blobs, ready = false, saving = false, mode = 'loading';
let padState, padActive = false, padDisabled = false;
let freeLook = false, lastPointer;

function message(text) { byId('message').textContent = text; }
function send(type, fields) { worker.postMessage({type, ...fields}); }

if (!('webkitdirectory' in files) || !canvas.transferControlToOffscreen || !window.Worker) {
    choose.disabled = true;
    message('This player needs a desktop browser with folder selection, workers and OffscreenCanvas.');
}

function selection() {
    byId('intro').hidden = !!blobs || canStream;
    byId('selection').hidden = !blobs;
    remote.hidden = !!blobs || !canStream;
    choose.textContent = blobs ? 'Change folder' : 'Choose game folder';
    choose.classList.toggle('primary', !blobs && !canStream);
}
selection();
stream.disabled = chooseArchive.disabled = choose.disabled;
chooseArchive.onclick = () => archive.click();
archive.onchange = () => {
    const file = archive.files[0];
    if (file) selectMedia(() => bundleFiles(file));
    archive.value = '';
};
choose.onclick = () => files.click();
files.onchange = () => {
    if (!files.files.length) return;
    selectMedia(() => mediaFiles(files.files));
    files.value = '';
};

function canDrop() {
    return !choose.disabled && !play.disabled;
}

window.addEventListener('dragover', event => {
    if (!event.dataTransfer.types.includes('Files')) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = canDrop() ? 'copy' : 'none';
    document.body.classList.toggle('dragging', canDrop());
});
window.addEventListener('dragleave', event => {
    if (!event.relatedTarget) document.body.classList.remove('dragging');
});
window.addEventListener('drop', event => {
    document.body.classList.remove('dragging');
    if (!event.dataTransfer.types.includes('Files')) return;
    event.preventDefault();
    if (canDrop()) selectMedia(() => droppedMedia(event.dataTransfer.items));
});

async function selectMedia(read) {
    stream.disabled = chooseArchive.disabled = choose.disabled = play.disabled = true;
    message('Reading game files…');
    try {
        blobs = await read();
        const names = new Set(blobs.map(blob => blob.name));
        const packs = {de: ['g', 'DEU'], fr: ['f', 'FRA'], es: ['s', 'ESN']};
        for (const option of language.options) {
            const pack = packs[option.value];
            option.disabled = !!pack && !names.has('base/loc/base_' + pack[0] + '.pk3') &&
                !blobs.some(blob => blob.name.startsWith('base/loc/' + pack[1] + '/'));
        }
        language.value = 'en';
        byId('locale').hidden = ![...language.options].some(o => o.value !== 'en' && !o.disabled);
        byId('edition').textContent = names.has('base/alice-web-v2.txt') ? '2011 release · Compact English bundle' :
            names.has('base/alice-web-v1.txt') ? '2011 release · English web bundle' :
            names.has('base/pak5_mod.pk3') ? '2011 release' : '2000 release';
        message('');
    } catch (error) {
        blobs = null;
        message(error.message);
    }
    stream.disabled = chooseArchive.disabled = choose.disabled = play.disabled = false;
    selection();
    if (blobs) play.focus();
}

// The audio device belongs to the page. Queue the worker's stereo PCM on a
// continuous clock, leaving a little headroom for irregular animation frames.
let audio, gain, scheduled = 0;
function openAudio() {
    try {
        audio = new AudioContext();
        gain = audio.createGain();
        gain.connect(audio.destination);
        audio.resume();
    } catch {
        sound.textContent = 'Audio unavailable';
        sound.disabled = true;
    }
}

function mix(samples) {
    if (!gain || audio.state !== 'running' || document.hidden) return;
    const now = audio.currentTime;
    if (scheduled > now + 0.25) return;
    const buffer = audio.createBuffer(2, samples.length / 2, 48000);
    const left = buffer.getChannelData(0), right = buffer.getChannelData(1);
    for (let i = 0; i < left.length; ++i) {
        left[i] = samples[2*i] / 32768;
        right[i] = samples[2*i + 1] / 32768;
    }
    const source = audio.createBufferSource();
    source.buffer = buffer;
    source.connect(gain);
    if (scheduled <= now) scheduled = now + 0.06;
    source.start(scheduled);
    scheduled += buffer.duration;
}

sound.onclick = () => {
    audio.resume();
    gain.gain.value = gain.gain.value ? 0 : 1;
    sound.textContent = gain.gain.value ? 'Mute' : 'Unmute';
    canvas.focus();
};

function finish(error) {
    heldKeys.clear();
    heldButtons.clear();
    ready = false;
    saving = false;
    worker?.terminate();
    if (audio && audio.state !== 'closed') audio.close();
    if (!error) return location.reload();
    if (document.pointerLockElement) document.exitPointerLock();
    if (document.fullscreenElement) document.exitFullscreen();
    byId('player').hidden = true;
    recovery.hidden = true;
    byId('launcher').hidden = false;
    byId('selection').hidden = true;
    byId('intro').hidden = true;
    remote.hidden = true;
    message(error);
    choose.disabled = false;
    chooseArchive.hidden = true;
    choose.textContent = 'Back to game selection';
    choose.onclick = () => location.reload();
    choose.focus();
}

function recoveryBusy(busy) {
    for (const button of recovery.querySelectorAll('button')) button.disabled = busy;
}

function recover() {
    ready = false;
    saving = true;
    if (document.pointerLockElement) document.exitPointerLock();
    if (document.fullscreenElement) document.exitFullscreen();
    if (audio && audio.state !== 'closed') audio.close();
    byId('player').hidden = true;
    result.textContent = recovery.hidden ? '' : 'Still unable to save. Keep this tab open.';
    recovery.hidden = false;
    recoveryBusy(false);
    byId('retry-quit').focus();
}

byId('retry').onclick = () => {
    canvas.focus();
    send('retry');
};
byId('retry-quit').onclick = () => {
    recoveryBusy(true);
    result.textContent = 'Saving…';
    send('retry');
};
byId('export').onclick = () => {
    recoveryBusy(true);
    result.textContent = 'Preparing download…';
    send('export');
};
byId('discard').onclick = () => {
    if (confirm('Quit without saving? Changes since the last successful save will be lost.')) finish();
};

function downloadSaves({file, year, error}) {
    recoveryBusy(false);
    if (error) {
        result.textContent = error;
        return;
    }
    const link = document.createElement('a');
    link.href = URL.createObjectURL(file);
    link.download = 'Alice-' + year + '-saves.zip';
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    result.textContent = 'Check your downloads before leaving this page.';
}

function showMode(next) {
    mode = next;
    view.dataset.mode = mode;
    const locked = document.pointerLockElement === canvas;
    if (locked && mode !== 'play') document.exitPointerLock();
    if (locked || mode !== 'play') {
        freeLook = false;
        lastPointer = null;
    }
    notice.hidden = mode !== 'play' || locked || padActive;
    notice.textContent = freeLook ? 'Mouse capture unavailable · Move inside the game to look · Esc to pause'
                                  : 'Click to capture the mouse · Esc to release';
}

function gamepad() {
    if (!ready || padDisabled || !navigator.getGamepads) return;
    let pads;
    try { pads = navigator.getGamepads(); }
    catch { return; } // A browser policy may block the Gamepad API.
    const pad = Array.from(pads).find(p => p?.connected && p.mapping === 'standard' &&
        p.buttons.length >= 16 && p.axes.length >= 4);
    if (pad) {
        const axis = v => Math.round(v * (v < 0 ? 32768 : 32767));
        const trigger = i => Math.round(pad.buttons[i].value * 65535) - 32768;
        const buttons = pad.buttons.reduce((mask, b, i) =>
            i < 17 && b.pressed ? mask | (1 << i) : mask, 0);
        const values = [buttons, ...pad.axes.slice(0, 4).map(axis), trigger(6), trigger(7)];
        if (!padState || values.some((v, i) => v !== padState[i])) {
            send('pad', {values});
            padState = values;
            if (!padActive && (buttons || pad.axes.some(v => Math.abs(v) > 0.2))) {
                padActive = true;
                notice.hidden = true;
            }
        }
    } else if (padState) {
        send('pad', {values: [-1]});
        padState = null;
        padActive = false;
        showMode(mode);
    }
    requestAnimationFrame(gamepad);
}

function receive({data}) {
    switch (data.type) {
    case 'progress':
        progress.hidden = false;
        progress.max = data.total;
        progress.value = data.loaded;
        message('Loading menu · ' + Math.round(100 * data.loaded / data.total) + '%');
        break;
    case 'buffering': byId('buffering').hidden = !data.busy; break;
    case 'ready':
        ready = true;
        byId('launcher').hidden = true;
        byId('player').hidden = false;
        canvas.focus();
        requestAnimationFrame(gamepad);
        break;
    case 'size': canvas.style.setProperty('--ratio', data.width / data.height); break;
    case 'mode': showMode(data.mode); break;
    case 'no-pad':
        padDisabled = true;
        padActive = false;
        showMode(mode);
        console.warn('Gamepad input is unavailable.');
        break;
    case 'audio': mix(data.samples); break;
    case 'storage':
        saving = !!(data.busy || data.failed);
        byId('retry').hidden = !data.failed;
        storage.textContent = data.message;
        break;
    case 'recovery': recover(); break;
    case 'export': downloadSaves(data); break;
    case 'error': finish(data.message); break;
    case 'quit': finish(); break;
    }
}

play.onclick = stream.onclick = () => {
    const streaming = !blobs && canStream;
    if (!streaming && !blobs) return;
    play.disabled = stream.disabled = chooseArchive.disabled = choose.disabled = language.disabled = true;
    message(streaming ? 'Connecting…' : 'Opening game files…');
    openAudio();
    try {
        worker = new Worker('worker.js');
        worker.onmessage = receive;
        worker.onerror = event => finish(event.message || 'Could not load the game worker.');
        const surface = canvas.transferControlToOffscreen();
        worker.postMessage({type: 'start', canvas: surface, blobs, streaming,
            language: streaming ? 'en' : language.value}, [surface]);
        blobs = null;
    } catch (error) { finish(error.message); }
};
byId('quit').onclick = () => {
    byId('quit').disabled = true;
    saving = true;
    send('quit');
};
window.addEventListener('beforeunload', event => {
    if (saving) {
        event.preventDefault();
        event.returnValue = true;
    }
});

async function fullscreen() {
    canvas.focus();
    if (document.fullscreenElement) await document.exitFullscreen();
    else await view.requestFullscreen();
}
byId('fullscreen').hidden = !document.fullscreenEnabled;
byId('fullscreen').onclick = fullscreen;

const keys = {
    ArrowUp: 'Up', ArrowDown: 'Down', ArrowLeft: 'Left', ArrowRight: 'Right',
    Enter: 'Return', NumpadEnter: 'Keypad Enter', PageUp: 'PageUp', PageDown: 'PageDown',
    ShiftLeft: 'Left Shift', ShiftRight: 'Right Shift', ControlLeft: 'Left Ctrl',
    ControlRight: 'Right Ctrl', AltLeft: 'Left Alt', AltRight: 'Right Alt',
    Backquote: '\x60', Minus: '-', Equal: '=', BracketLeft: '[', BracketRight: ']',
    Backslash: '\\', Semicolon: ';', Quote: "'", Comma: ',', Period: '.', Slash: '/',
};
// Key-up can arrive with a shortcut modifier held or after a footer
// button took focus. Only the initial press belongs to the focused canvas.
const heldKeys = new Map();
const heldButtons = new Set();

function releaseKey(code) {
    const name = heldKeys.get(code);
    if (!name) return;
    heldKeys.delete(code);
    send('key', {name, down: false});
}
function releaseInput() {
    for (const code of heldKeys.keys()) releaseKey(code);
    for (const button of heldButtons) send('button', {button, down: false});
    heldButtons.clear();
    lastPointer = null;
}
function keyboard(event) {
    if (!ready) return;
    if (event.type === 'keyup') {
        releaseKey(event.code);
        return;
    }
    if (document.activeElement !== canvas) return;
    if (event.code === 'F11' || (event.code === 'Enter' && (event.altKey || event.metaKey))) {
        event.preventDefault();
        if (!event.repeat && document.fullscreenEnabled) fullscreen();
        return;
    }
    if (event.metaKey) {
        // macOS can suppress the release of a key held through Command.
        releaseInput();
        return;
    }
    event.preventDefault();
    if (event.repeat && !heldKeys.has(event.code)) return;
    const name = keys[event.code] || event.code.replace(/^(Key|Digit)/, '');
    heldKeys.set(event.code, name);
    const text = event.key.length === 1 && !event.ctrlKey && !event.altKey ? event.key.charCodeAt(0) : 0;
    send('key', {name, down: true, repeat: event.repeat, text});
}
window.addEventListener('keydown', keyboard);
window.addEventListener('keyup', keyboard);
canvas.addEventListener('blur', releaseInput);
function updateFocus(event) {
    if (!ready) return;
    const focus = event.type !== 'blur' && !document.hidden && document.hasFocus();
    if (!focus) releaseInput();
    send('focus', {focus});
}
window.addEventListener('blur', updateFocus);
window.addEventListener('focus', updateFocus);
document.addEventListener('visibilitychange', updateFocus);

canvas.oncontextmenu = event => event.preventDefault();
canvas.onwheel = event => {
    event.preventDefault();
    send('wheel', {y: -event.deltaY / (event.deltaMode === 0 ? 100 : 1)});
};
function move(event) {
    if (document.pointerLockElement === canvas) {
        send('motion', {relative: true, x: event.movementX, y: event.movementY});
    } else if (freeLook) {
        if (lastPointer) {
            const x = event.clientX - lastPointer.x, y = event.clientY - lastPointer.y;
            if (x || y) {
                notice.hidden = true;
                send('motion', {relative: true, x, y});
            }
        }
        lastPointer = {x: event.clientX, y: event.clientY};
    } else if (mode === 'menu') {
        const rect = canvas.getBoundingClientRect();
        send('motion', {relative: false, x: (event.clientX - rect.left) / rect.width,
                        y: (event.clientY - rect.top) / rect.height});
    }
}
canvas.onmousemove = move;
canvas.onmouseleave = () => { lastPointer = null; };
canvas.onmousedown = event => {
    event.preventDefault();
    canvas.focus();
    padActive = false;
    if (mode === 'play' && !freeLook && !document.pointerLockElement) {
        if (!canvas.requestPointerLock) return captureError();
        canvas.requestPointerLock()?.catch(captureError);
        return;
    }
    move(event);
    heldButtons.add(event.button + 1);
    send('button', {button: event.button + 1, down: true});
};
window.addEventListener('mouseup', event => {
    if (heldButtons.delete(event.button + 1)) send('button', {button: event.button + 1, down: false});
});
document.addEventListener('pointerlockchange', () => {
    if (!ready) return;
    // Browsers consume Escape when releasing pointer lock. Forward one
    // press to open the pause menu unless the game already opened it.
    if (!document.pointerLockElement) releaseInput();
    if (!document.pointerLockElement && mode === 'play') {
        send('key', {name: 'Escape', down: true});
        send('key', {name: 'Escape', down: false});
    }
    showMode(mode);
});
function captureError() {
    // Keep movement and clicks usable when pointer lock is denied. Try
    // capture again on the next click after resuming from the menu.
    if (!ready || mode !== 'play' || document.pointerLockElement) return;
    freeLook = true;
    showMode(mode);
}
document.addEventListener('pointerlockerror', captureError);
