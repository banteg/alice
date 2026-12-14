// Deploy only behind an access policy covering this entire origin. Keep the
// bucket private. No object listing, arbitrary keys, uploads or forwarding.
async function media(request, bucket, key) {
    const manifest = key === 'manifest.json';
    if (!manifest && !/^[a-f0-9]{64}$/.test(key)) return new Response(null, {status: 404});
    const head = request.method === 'HEAD';
    const object = head ? await bucket.head(key) : await bucket.get(key);
    if (!object) return new Response(null, {status: 404});
    return new Response(head ? null : object.body, {headers: {
        'Content-Type': manifest ? 'application/json' : 'application/octet-stream',
        'Content-Length': String(object.size),
        'Cache-Control': 'private, no-store',
        'Cross-Origin-Resource-Policy': 'same-origin',
        'X-Content-Type-Options': 'nosniff',
        'ETag': object.httpEtag,
    }});
}

export default {
    async fetch(request, env) {
        if (!['GET', 'HEAD'].includes(request.method))
            return new Response(null, {status: 405, headers: {Allow: 'GET, HEAD'}});
        const path = new URL(request.url).pathname;
        if (path.startsWith('/media/')) return media(request, env.MEDIA, path.slice(7));

        const source = await env.PLAYER.fetch(request);
        const response = new Response(source.body, source);
        response.headers.set('Cross-Origin-Opener-Policy', 'same-origin');
        response.headers.set('Cross-Origin-Embedder-Policy', 'require-corp');
        if (source.headers.get('Content-Type')?.startsWith('text/html') && request.method === 'GET') {
            return new HTMLRewriter().on('html', {
                element(el) { el.setAttribute('data-stream', ''); },
            }).transform(response);
        }
        return response;
    },
};
