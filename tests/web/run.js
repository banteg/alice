options => new Promise((resolve, reject) => {
    const surface = canvas.transferControlToOffscreen();
    const runner = new Worker('replay.js');
    const timer = setTimeout(() => reject(Error('Playback timed out')), options.timeout);
    let audible = false;
    runner.onmessage = ({data}) => {
        if (data.type === 'audio' && !audible) audible = data.samples.some(x => Math.abs(x) > 32);
        if (data.type === 'error' || data.type === 'complete') {
            clearTimeout(timer);
            resolve({...data, audible});
            runner.terminate();
        }
    };
    runner.onerror = event => reject(Error(event.message));
    runner.postMessage({...options, language: language.value, canvas: surface, blobs, streaming: !blobs}, [surface]);
})
