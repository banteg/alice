// Only forward game data under base/. A directory picker returns File
// objects with relative names, including the name of the selected folder.
function mediaFiles(files) {
    const paths = Array.from(files, file => {
        const path = file.webkitRelativePath.split('/').slice(1).join('/').toLowerCase();
        return {path, file};
    });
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
