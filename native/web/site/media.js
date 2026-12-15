// Only forward game data under base/. A directory picker returns File
// objects with relative names, including the name of the selected folder.
function mediaFiles(files) {
    const paths = Array.from(files, file => {
        const path = file.webkitRelativePath.split('/').slice(1).join('/').toLowerCase();
        return {path, file};
    });
    return filterMedia(paths);
}

const bundleMarkers = ['alice-web-v1.txt', 'alice-web-v2.txt'];

// tools/web_bundle.py emits stored ZIP entries in order with no comments,
// extra fields or data descriptors. Only read the central directory. Each
// mounted file is a view of the original ZIP, including the large PK3s.
async function bundleFiles(file) {
    const invalid = Error('Choose the original Alice web ZIP or extract it and choose the folder.');
    const tail = new DataView(await file.slice(-65536).arrayBuffer());
    const end = tail.byteLength - 22;
    const word = i => tail.getUint16(i, true);
    const uint = i => tail.getUint32(i, true);
    if (end < 0 || uint(end) !== 0x06054b50 || word(end + 20)) throw invalid;
    const directory = uint(end + 16);
    let pos = end - uint(end + 12);
    if (pos < 0 || directory + uint(end + 12) + 22 !== file.size) throw invalid;
    let prefix;
    const paths = [];
    const decoder = new TextDecoder();
    let offset = 0;
    for (let i = 0; i < word(end + 10); ++i) {
        if (pos + 46 > end || uint(pos) !== 0x02014b50) throw invalid;
        // No flags, compression, extra fields or entry comments.
        if (word(pos + 8) || word(pos + 10) || word(pos + 30) || word(pos + 32) ||
            uint(pos + 42) !== offset) throw invalid;
        const size = uint(pos + 24);
        const length = word(pos + 28);
        const start = offset + 30 + length;
        offset = start + size;
        if (!size || uint(pos + 20) !== size || offset > directory || pos + 46 + length > end)
            throw invalid;
        const name = decoder.decode(new Uint8Array(tail.buffer, pos + 46, length));
        prefix ??= name.startsWith('Alice-Web-Compact/') ? 'Alice-Web-Compact/base/' : 'Alice-Web/base/';
        if (!name.startsWith(prefix)) throw invalid;
        paths.push({path: name.slice(prefix.length).toLowerCase(), file: file.slice(start, offset)});
        pos += 46 + length;
    }
    if (pos !== end || offset !== directory || !paths.some(p => bundleMarkers.includes(p.path)))
        throw invalid;
    return filterMedia(paths);
}

async function droppedMedia(items) {
    if (items.length !== 1) throw Error('Drop one game folder or web ZIP at a time.');
    const file = items[0].getAsFile();
    if (file?.name.toLowerCase().endsWith('.zip')) return bundleFiles(file);
    if (!items[0].webkitGetAsEntry) throw Error('Use Choose game folder in this browser.');
    const folder = items[0].webkitGetAsEntry();
    if (!folder?.isDirectory) throw Error('Drop a game folder or an Alice web ZIP.');

    function gameDirectory(path) {
        if (['bin', 'base', 'bin/base'].includes(path)) return true;
        const relative = path.replace(/^(bin\/)?base\//, '');
        return relative === 'music' || relative === 'loc' || /^(loc\/)?(int|deu|fra|esn)$/.test(relative);
    }

    const paths = [];
    async function visit(dir, prefix) {
        const reader = dir.createReader();
        // Browsers can split a single directory into multiple batches.
        for (;;) {
            const entries = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
            if (!entries.length) break;
            for (const entry of entries) {
                const path = prefix + entry.name.toLowerCase();
                if (entry.isFile) paths.push({path, file: entry});
                else if (entry.isDirectory && gameDirectory(path)) {
                    await visit(entry, path + '/');
                }
            }
        }
    }
    await visit(folder, '');
    return Promise.all(filterMedia(paths).map(async ({name, data}) => ({
        name, data: await new Promise((resolve, reject) => data.file(resolve, reject))
    })));
}

function filterMedia(paths) {
    const root = ['base/', 'bin/base/', ''].find(prefix =>
        paths.some(({path}) => path === prefix + 'pak0.pk3'));
    if (root === undefined) throw Error('Choose the installation, bin or base folder containing pak0.pk3.');
    const markers = bundleMarkers.filter(m => paths.some(p => p.path === root + m));
    if (markers.length > 1) throw Error('Keep the two web bundles in separate folders.');
    const [marker] = markers;
    const extension = marker === 'alice-web-v2.txt' ? '.opus' : '.mp3';
    const blobs = new Map();
    for (const {path, file} of paths) {
        if (!path.startsWith(root)) continue;
        let name = path.slice(root.length);
        const bundleFile = marker && (name === marker ||
            (/^music\/[1-9]\d?\.(mp3|opus)$/.test(name) && name.endsWith(extension)));
        if (/^(int|deu|fra|esn)\/[\w-]+\.(urc|tga)$/.test(name)) {
            name = name.slice(0, 3).toUpperCase() + name.slice(3);
        } else if (/^loc\/(int|deu|fra|esn)\/[\w.-]+\.pk3$/.test(name)) {
            name = 'loc/' + name.slice(4, 7).toUpperCase() + name.slice(7);
        } else if (/^zone[0-8]\.tga$/.test(name)) {
            name = 'Z' + name.slice(1);
        } else if (!bundleFile && !/^(pak(0|1_large|1_small|2|3|4_english|5_mod)|loc\/base_[dfgs])\.pk3$/.test(name)
                   && !/^[\w-]+\.(cfg|scr|urc|tga)$/.test(name)) continue;
        if (blobs.has(name)) throw Error('Two files have the same name in base. Check ' + name + '.');
        blobs.set(name, {name: 'base/' + name, data: file});
    }
    if (blobs.has('pak1_large.pk3')) blobs.delete('pak1_small.pk3');
    if (marker) {
        const required = ['0', '1_large', '2', '3', '4_english', '5_mod'].map(s => 'pak' + s + '.pk3');
        for (let i = 1; i <= 33; ++i) required.push('music/' + i + extension);
        if (!required.every(name => blobs.has(name)))
            throw Error('Incomplete Alice web bundle. Choose the original ZIP or extract it again.');
    }
    return [...blobs.values()];
}
