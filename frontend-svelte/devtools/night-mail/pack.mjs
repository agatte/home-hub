// Make a single HTML file from the hosted pages and their original art.
// No external requests, input books, credentials or personal data at build time.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { build } from 'vite'

const post = new URL('../../build/night-mail/post/', import.meta.url)
const read = async name => (await readFile(new URL(name, post), 'utf8')).replaceAll('\r\n', '\n')
const data = name => readFile(new URL(name, post), 'base64')
const [source, css, crossing, voyage, paper, chart, mark, logo, score, answer, watch, starling, album, harbor, sky, letter, carriage, globe] = await Promise.all([
  read('index.html'), read('post.css'), read('../ferry/knocks.css'),
  read('../index.html'), read('../stationery.css'), data('chart.gz'),
  data('../mark.svg'), data('../wordmark.svg'), data('../crossing.mp3'), data('../ferry/knocks.mp3'),
  read('../watch/keeper.css'), read('../flight/starling.css'), read('../album/album.css'), read('../harbor/wharf.css'), read('../same-sky/sky.css'), read('../home/letter.css'), read('../sort/car.css'), read('../globe/room.css')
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
  "default-src 'none'", "base-uri 'none'", "form-action 'none'", "img-src data:", "media-src data:",
  "style-src 'unsafe-inline'", "script-src 'sha256-" + hash + "'",
  'connect-src https://sscweb.gsfc.nasa.gov/WS/sscr/2/locations/iss/ https://services.swpc.noaa.gov/json/goes/primary/magnetometers-6-hour.json'
].join('; ')

// Move this template into the document only while the captain is in
// the islands. In the field, Home goes back to the very same open book.
const isles = voyage.slice(voyage.indexOf('<body>')+6, voyage.indexOf('<script type="module"'))
  .replace('href="/quiet-atlas/household" aria-label="HomeHub"', 'href="#desk" aria-label="Listening Post"')
  .replace('<span>HomeHub</span>', '<span>Listening Post</span>')
  .replace('href="./post/index.html"', 'href="#two-knocks"')
  .replace('href="./post/index.html#two-knocks"', 'href="#two-knocks"')
  .replace('        Listening Post\n', '        Two Knocks\n')
  .replace('The game saves in this browser at each dock.', 'The postbook lasts until you close this tab.')
  .replace('./crossing.mp3', 'data:audio/mpeg;base64,' + score)
  .replace('./wordmark.svg', 'data:image/svg+xml;base64,' + logo)
assert(isles.includes('id="view"') && isles.includes('id="score"') && !isles.includes('HomeHub'))
assert(!isles.includes('<script') && !isles.includes('saves in this browser'))

const standalone = source
  .replace('There’s no GPS or microphone access.', 'In a saved file, Use my location requests one position. Your device may use the network. Microphone access stays off.')
  .replace('<title>', '<meta http-equiv="Content-Security-Policy" content="' + policy + '">\n  <title>')
  .replace('href="../index.html" aria-label="Night Mail"', 'href="#isles" aria-label="Lantern Isles" hidden')
  .replace('<span>Night Mail</span>', '<span>Lantern Isles</span>')
  .replace(/<a id="kit".*?<\/a>/, '')
  .replace('../mark.svg', 'data:image/svg+xml;base64,' + mark)
  .replace('../ferry/knocks.mp3', 'data:audio/mpeg;base64,' + answer)
  .replace('<link rel="stylesheet" href="./post.css">', () =>
    '<style id="desk-sheet">\n' + css + '\n' + crossing + '\n' + watch + '\n' + starling + '\n' + album + '\n' + harbor + '\n' + sky + '\n' + letter + '\n' + carriage + '\n' + globe + '\n</style>')
  .replace('<link rel="stylesheet" href="../watch/keeper.css">', '')
  .replace('<link rel="stylesheet" href="../flight/starling.css">', '')
  .replace('<link rel="stylesheet" href="../album/album.css">', '')
  .replace('<link rel="stylesheet" href="../harbor/wharf.css">', '')
  .replace('<link rel="stylesheet" href="../same-sky/sky.css">', '')
  .replace('<link rel="stylesheet" href="../home/letter.css">', '')
  .replace('<link rel="stylesheet" href="../sort/car.css">', '')
  .replace('<link rel="stylesheet" href="../globe/room.css">', '')
  .replace('<link rel="stylesheet" href="../ferry/knocks.css">', () =>
    '<style id="island-sheet" media="not all">\n' + paper + '\n</style>')
  .replace('<script type="module" src="./open.js"></script>', () =>
    '<template id="island-page">' + isles + '</template>\n' +
    '<script type="application/octet-stream" id="edition">' + chart + '</script>\n<script>' + js + '</script>')

assert(standalone.includes(policy) && standalone.includes('id="edition"'))
assert(!standalone.includes('type="module"') && !/(src|href)="\.{1,2}\//.test(standalone))
assert(standalone.includes('id="desk-sheet"') && standalone.includes('id="island-sheet"'))
assert.equal(standalone.match(/data:audio\/mpeg;base64,/g)?.length, 2)
assert.equal(standalone.match(/data:image\/svg\+xml;base64,/g)?.length, 2)
assert(!/\b(?:src|href)="\//.test(standalone))
assert(!/localStorage|sessionStorage|indexedDB|getUserMedia|watchPosition|sendBeacon/.test(js))
assert.equal(js.match(/\.getCurrentPosition\(/g)?.length, 1)
assert(js.includes('file:') && standalone.includes('In a saved file, Use my location requests one position.'))

// Only the built site offers this download. The development page has no broken link.
const anchor = 'download="Night Mail - Field Edition.html"'
assert(source.includes(anchor))
const linked = source.replace(anchor + ' hidden', anchor)
await writeFile(new URL('field-edition.html', post), standalone)
if (source !== linked) await writeFile(new URL('index.html', post), linked)
console.log('Night Mail field edition built locally, ' + Buffer.byteLength(standalone) + ' bytes')

// Only the built home site offers the optional 3D voyage. Use the same pinned
// local Three.js runtime as the dashboard. Nothing is loaded from a CDN.
const runtime = new URL('../../node_modules/three/', import.meta.url)
const license = await readFile(new URL('LICENSE', runtime), 'utf8')
const three = await readFile(new URL('build/three.module.min.js', runtime), 'utf8')
await writeFile(new URL('../travels/wheelhouse/three.module.min.js', post), '/*!\n' + license + '\n*/\n' + three)
