// Serve the current production build. Never forward cookies, query strings or bodies.
export default {
    fetch(request) {
        const {method} = request;
        if (method !== 'GET' && method !== 'HEAD') {
            return new Response(null, {status: 405, headers: {Allow: 'GET, HEAD'}});
        }
        const origin = new URL('https://alice-5gz.pages.dev/');
        origin.pathname = new URL(request.url).pathname;
        const headers = new Headers();
        for (const key of ['If-None-Match', 'If-Modified-Since']) {
            if (request.headers.has(key)) headers.set(key, request.headers.get(key));
        }
        return fetch(origin, {method, headers, redirect: 'manual'});
    }
};
