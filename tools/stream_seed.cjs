// Seed only the local R2 emulator. A release becomes visible after its last chunk.
const {getPlatformProxy} = require('wrangler');
const {readFile} = require('node:fs/promises');
const {createHash} = require('node:crypto');

async function seed() {
    const manifest = await readFile('build/stream/manifest.json');
    const {chunks} = JSON.parse(manifest);
    const platform = await getPlatformProxy({
        configPath: 'deploy/stream.toml', remoteBindings: false,
        persist: {path: 'build/local-r2/v3'},
    });
    try {
        const bucket = platform.env.MEDIA;
        for (const [hash, size] of chunks) {
            if (!/^[a-f0-9]{64}$/.test(hash)) throw Error('Invalid object name');
            if ((await bucket.head(hash))?.size === size) continue;
            const data = await readFile('build/stream/' + hash);
            if (data.length !== size || createHash('sha256').update(data).digest('hex') !== hash)
                throw Error('Corrupt object ' + hash);
            await bucket.put(hash, data);
        }
        await bucket.put('manifest.json', manifest);
        console.log('Ready in local R2 · ' + chunks.length + ' chunks');
    } finally {
        await platform.dispose();
    }
}
seed().catch(error => { console.error(error); process.exitCode = 1; });
