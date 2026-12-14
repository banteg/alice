// Only forward game data under base/. A directory picker returns File
// objects with relative names, including the name of the selected folder.
function mediaFiles(files) {
    const paths = Array.from(files, file => {
        const path = file.webkitRelativePath.split('/').slice(1).join('/').toLowerCase();
        return {path, file};
    });
    return filterMedia(paths);
}

async function droppedMedia(items) {
    if (items.length !== 1) throw Error('Drop one game folder at a time.');
    if (!items[0].webkitGetAsEntry) throw Error('Use Choose game folder in this browser.');
    const folder = items[0].webkitGetAsEntry();
    if (!folder?.isDirectory) throw Error('Drop a folder, not an individual file.');

    function gameDirectory(path) {
        if (['bin', 'base', 'bin/base'].includes(path)) return true;
        const relative = path.replace(/^(bin\/)?base\//, '');
        return relative === 'loc' || /^(loc\/)?(int|deu|fra|esn)$/.test(relative);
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
    const blobs = new Map();
    for (const {path, file} of paths) {
        if (!path.startsWith(root)) continue;
        let name = path.slice(root.length);
        if (/^(int|deu|fra|esn)\/[\w-]+\.(urc|tga)$/.test(name)) {
            name = name.slice(0, 3).toUpperCase() + name.slice(3);
        } else if (/^loc\/(int|deu|fra|esn)\/[\w.-]+\.pk3$/.test(name)) {
            name = 'loc/' + name.slice(4, 7).toUpperCase() + name.slice(7);
        } else if (/^zone[0-8]\.tga$/.test(name)) {
            name = 'Z' + name.slice(1);
        } else if (!/^(pak(0|1_large|1_small|2|3|4_english|5_mod)|loc\/base_[dfgs])\.pk3$/.test(name)
                   && !/^[\w-]+\.(cfg|scr|urc|tga)$/.test(name)) continue;
        if (blobs.has(name)) throw Error('Two files have the same name in base. Check ' + name + '.');
        blobs.set(name, {name: 'base/' + name, data: file});
    }
    if (blobs.has('pak1_large.pk3')) blobs.delete('pak1_small.pk3');
    return [...blobs.values()];
}
