import http from 'node:http'
import fs from 'node:fs'
import path from 'node:path'
import zlib from 'node:zlib'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const DIST_DIR = path.resolve(__dirname, 'dist')
const INDEX_HTML = path.join(DIST_DIR, 'index.html')
const PORT = Number(process.env.PORT || 4173)
const HOST = '0.0.0.0'

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.txt': 'text/plain; charset=utf-8',
}

const COMPRESSIBLE_EXTS = new Set(['.html', '.js', '.mjs', '.css', '.json', '.svg', '.txt'])

function sendFile(res, filePath, method = 'GET', statusCode = 200, acceptEncoding = '') {
  const ext = path.extname(filePath).toLowerCase()
  const contentType = MIME_TYPES[ext] || 'application/octet-stream'
  const isHtml = ext === '.html'
  const isHashedAsset = filePath.includes(`${path.sep}assets${path.sep}`)
  const canCompress = COMPRESSIBLE_EXTS.has(ext)
  const encoding = canCompress
    ? acceptEncoding.includes('br')
      ? 'br'
      : acceptEncoding.includes('gzip')
        ? 'gzip'
        : null
    : null

  const headers = {
    'Content-Type': contentType,
    Vary: 'Accept-Encoding',
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'SAMEORIGIN',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
    'Permissions-Policy': 'camera=(), microphone=(), geolocation=(self)',
    'Cache-Control': isHtml
      ? 'no-cache, no-store, must-revalidate'
      : isHashedAsset
        ? 'public, max-age=31536000, immutable'
        : 'public, max-age=3600',
  }
  if (encoding) {
    headers['Content-Encoding'] = encoding
  }

  res.writeHead(statusCode, headers)

  if (method === 'HEAD') {
    res.end()
    return
  }

  const stream = fs.createReadStream(filePath)
  stream.on('error', () => {
    if (!res.headersSent) {
      res.writeHead(500, { 'Content-Type': 'text/plain; charset=utf-8' })
    }
    res.end('Internal Server Error')
  })
  if (encoding === 'br') {
    stream.pipe(zlib.createBrotliCompress()).pipe(res)
  } else if (encoding === 'gzip') {
    stream.pipe(zlib.createGzip()).pipe(res)
  } else {
    stream.pipe(res)
  }
}

const server = http.createServer((req, res) => {
  const reqUrl = new URL(req.url || '/', `http://${req.headers.host || 'localhost'}`)
  const pathname = decodeURIComponent(reqUrl.pathname)

  if (pathname === '/health') {
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' })
    res.end(JSON.stringify({ status: 'ok', service: 'frontend' }))
    return
  }

  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.writeHead(405, { 'Content-Type': 'text/plain; charset=utf-8' })
    res.end('Method Not Allowed')
    return
  }

  const safeRelative = path.normalize(pathname).replace(/^(\.\.(\/|\\|$))+/, '')
  const candidatePath = path.join(DIST_DIR, safeRelative)

  if (
    candidatePath.startsWith(DIST_DIR) &&
    fs.existsSync(candidatePath) &&
    fs.statSync(candidatePath).isFile()
  ) {
    sendFile(res, candidatePath, req.method, 200, req.headers['accept-encoding'] || '')
    return
  }

  // Missing static asset files (images/js/css) return 404; SPA routes fall back to index.html.
  const ext = path.extname(pathname)
  if (ext && pathname !== '/index.html') {
    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' })
    res.end('Not Found')
    return
  }

  if (!fs.existsSync(INDEX_HTML)) {
    res.writeHead(500, { 'Content-Type': 'text/plain; charset=utf-8' })
    res.end('Build output missing. Run "npm run build" first.')
    return
  }

  sendFile(res, INDEX_HTML, req.method, 200, req.headers['accept-encoding'] || '')
})

server.listen(PORT, HOST, () => {
  console.log(`Frontend production server listening on http://${HOST}:${PORT}`)
})
