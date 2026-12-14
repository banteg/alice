'use strict';

// On a failed IndexedDB write the worker can still read its in-memory profile.
// Store the current edition's slot files in a ZIP without a network dependency.
function exportSaves(FS, year) {
    const folder = '/profiles/' + year + '/base/save';
    if (!FS.analyzePath(folder).exists) throw Error('There are no saved games to download.');
    const names = FS.readdir(folder).filter(name =>
        /^[^/\\:]+[.](sav|ssv|spv|tga)$/i.test(name) && name !== 'current.spv');
    if (!names.length) throw Error('There are no saved games to download.');
    const tooLarge = () => Error('This profile is too large for a ZIP download.');
    if (names.length >= 65535) throw tooLarge();

    // ZIP32, method 0 (stored), UTF-8 names. Keep each file in its own Blob
    // part so exporting does not need a second contiguous copy of the profile.
    const crc = new Uint32Array(256);
    for (let i = 0; i < crc.length; ++i) {
        let c = i;
        for (let j = 0; j < 8; ++j) c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0);
        crc[i] = c;
    }
    const bodies = [], directory = [];
    let offset = 0, length = 0;
    for (const name of names.sort()) {
        const bytes = FS.readFile(folder + '/' + name);
        const path = new TextEncoder().encode(year + '/base/save/' + name);
        if (path.length > 65535 || offset + 30 + path.length + bytes.length >= 0xffffffff)
            throw tooLarge();
        let sum = -1;
        for (let i = 0; i < bytes.length; ++i) sum = (sum >>> 8) ^ crc[(sum ^ bytes[i]) & 255];
        const local = new DataView(new ArrayBuffer(30));
        local.setUint32(0, 0x04034b50, true);
        local.setUint16(4, 20, true);
        local.setUint16(6, 0x800, true);
        local.setUint16(12, 33, true); // earliest DOS date
        local.setUint32(14, ~sum, true);
        local.setUint32(18, bytes.length, true);
        local.setUint32(22, bytes.length, true);
        local.setUint16(26, path.length, true);
        bodies.push(local, path, new Blob([bytes]));

        const entry = new DataView(new ArrayBuffer(46));
        entry.setUint32(0, 0x02014b50, true);
        entry.setUint16(4, 20, true);
        new Uint8Array(entry.buffer, 6, 26).set(new Uint8Array(local.buffer, 4));
        entry.setUint32(42, offset, true);
        directory.push(entry, path);
        length += 46 + path.length;
        offset += 30 + path.length + bytes.length;
    }
    if (offset + length >= 0xffffffff) throw tooLarge();
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true);
    end.setUint16(8, names.length, true);
    end.setUint16(10, names.length, true);
    end.setUint32(12, length, true);
    end.setUint32(16, offset, true);
    return new Blob([...bodies, ...directory, end], {type: 'application/zip'});
}
