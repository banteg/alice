// Test worker served by the Playwright harness only. Run the production
// images with the same bounded input journals as the desktop player.
'use strict';
importScripts('worker.js');

async function replay(data) {
    await initialize(data);
    const fs = game.FS;
    fs.writeFile('/input.txt', data.script);
    const status = game.callMain(['--data', '/game', '--user-dir', '/profiles',
        '--language', data.language,
        '--hidden', '--size', '640x480', '--frames', String(data.frames), '--step', '50',
        '--script', '/input.txt', '+set', 'r_mode', '0', '+set', 's_initsound', '1',
        ...data.args]);
    if (status) throw Error('Startup failed');
    try {
        for (let i = 1; i <= data.frames; ++i) {
            game._AliceFrame();
            if (i % 12 === 0) await new Promise(resolve => setTimeout(resolve, 0));
        }
        throw Error('The frame limit did not exit the game');
    } catch (e) {
        if (e.status !== 0) throw e;
    }
    if (!await persist()) throw Error('Profile sync failed');
    const files = data.paths.map(path => {
        if (!fs.analyzePath(path).exists) throw Error('Missing output ' + path);
        const blob = new Blob([fs.readFile(path)]);
        return new FileReaderSync().readAsDataURL(blob).split(',')[1];
    });
    postMessage({type: 'complete', files});
}

onmessage = ({data}) => replay(data).catch(fail);
