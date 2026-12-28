// Make a single HTML file from the same map and drawing code as the hosted desk.
// No external requests, input books, credentials or personal data at build time.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { build } from 'vite'

const post = new URL('../../build/night-mail/post/', import.meta.url)
const read = async name => (await readFile(new URL(name, post), 'utf8')).replaceAll('\r\n', '\n')
const data = name => readFile(new URL(name, post), 'base64')
const [source, css, chart, mark] = await Promise.all([
  read('index.html'), read('post.css'), data('chart.gz'), data('../mark.svg')
])

const output = await build({
  configFile: false,
  publicDir: false,
  envFile: false,
  build: {
    lib: {
      entry: fileURLToPath(new URL('./field.js', import.meta.url)),
      name: 'ListeningPost',
      formats: ['iife']
    },
    write: false,
    target: 'es2020'
  }
})
const chunks = [output].flat().flatMap(item => item.output)
assert.equal(chunks.length, 1)
assert.equal(chunks[0].type, 'chunk')
const js = chunks[0].code.replaceAll('\r\n', '\n').replace(/<\/script/gi, '<\\/script')
const hash = createHash('sha256').update(js).digest('base64')
const policy = [
  "default-src 'none'", "base-uri 'none'", "form-action 'none'", "img-src data:",
  "style-src 'unsafe-inline'", "script-src 'sha256-" + hash + "'",
  'connect-src https://sscweb.gsfc.nasa.gov/WS/sscr/2/locations/iss/ https://services.swpc.noaa.gov/json/goes/primary/magnetometers-6-hour.json'
].join('; ')

const standalone = source
  .replace('<title>', '<meta http-equiv="Content-Security-Policy" content="' + policy + '">\n  <title>')
  .replace(/<a id="night-mail".*?<\/a>/, '<span hidden id="night-mail"></span>')
  .replace(/<a id="kit".*?<\/a>/, '')
  .replace('../mark.svg', 'data:image/svg+xml;base64,' + mark)
  .replace('<link rel="stylesheet" href="./post.css">', () => '<style>\n' + css + '\n</style>')
  .replace('<script type="module" src="./open.js"></script>', () =>
    '<script type="application/octet-stream" id="edition">' + chart + '</script>\n<script>' + js + '</script>')

assert(standalone.includes(policy) && standalone.includes('id="edition"'))
assert(!standalone.includes('type="module"') && !/(src|href)="\.{1,2}\//.test(standalone))
assert(standalone.includes('<style>') && standalone.includes('data:image/svg+xml;base64,'))
assert(!/localStorage|sessionStorage|indexedDB|getUserMedia|geolocation|sendBeacon/.test(js))

// Only the built site offers this download. The development page has no broken link.
const anchor = 'download="The Listening Post.html"'
assert(source.includes(anchor))
const linked = source.replace(anchor + ' hidden', anchor)
await writeFile(new URL('field-edition.html', post), standalone)
if (source !== linked) await writeFile(new URL('index.html', post), linked)
console.log('Night Mail field edition built locally, ' + Buffer.byteLength(standalone) + ' bytes')
