const value = process.env.BACKEND_ORIGIN;
if (!value) throw new Error('Set BACKEND_ORIGIN to the running HTTPS backend origin.');
const backend = new URL(value);
if (
    backend.protocol !== 'https:' ||
    backend.username ||
    backend.password ||
    backend.pathname !== '/' ||
    backend.search ||
    backend.hash
) {
    throw new Error('BACKEND_ORIGIN must be an HTTPS origin without credentials or a path.');
}

export const config = {
    framework: 'vite',
    installCommand: 'npm ci',
    buildCommand: 'npm run build',
    outputDirectory: 'dist',
    rewrites: [
        { source: '/api/:path*', destination: `${backend.origin}/api/:path*` },
        { source: '/(.*)', destination: '/index.html' },
    ],
    headers: [
        {
            source: '/api/:path*',
            headers: [
                { key: 'Cache-Control', value: 'private, no-store' },
                { key: 'x-vercel-enable-rewrite-caching', value: '0' },
            ],
        },
        {
            source: '/(.*)',
            headers: [
                { key: 'X-Content-Type-Options', value: 'nosniff' },
                { key: 'X-Frame-Options', value: 'DENY' },
                { key: 'Referrer-Policy', value: 'same-origin' },
            ],
        },
    ],
};
