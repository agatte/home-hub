// LP1 is a portable postmark, not an account ID or a proof of reception.
// The 32 × 5 windows visible under the harbor are the actual bits in the WAV.
// A fixed layout per channel makes the text and the picture interchangeable.
export const kinds = ['station', 'air', 'water', 'rail', 'orbit', 'sun']
const alphabet = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'
const names = '_0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
const magic = '1010001110'
const day = 86400000
const start = Date.UTC(2000, 0, 1)
const valid = ok => { if (!ok) throw new Error('Check the Night Mail code and try again.') }

function checksum(bits) {
  // CRC-16 for mistyped characters and damaged pictures. This is not a signature.
  let crc = 0xffff
  for (const x of bits) {
    const feedback = (crc >> 15) ^ Number(x)
    crc = ((crc << 1) ^ (feedback ? 0x1021 : 0)) & 65535
  }
  return crc
}

function toDay(s) {
  if (!s) return 0
  const d = Date.parse(s + 'T00:00:00Z')
  valid(d >= 0 && d < Date.UTC(2100, 0, 1) && new Date(d).toISOString().slice(0, 10) === s)
  return d / day + 1
}

function compact(s,prefix='LP1',limit=30) {
  valid(typeof s === 'string' && s.length <= 60)
  const value = s.toUpperCase().replace(/[\s-]/g, '')
  valid(value.startsWith(prefix) && value.length <= 3+limit)
  const list = [...value.slice(3)].map(c => alphabet.indexOf(c))
  valid(list.every(i => i >= 0))
  return list.map(i => i.toString(2).padStart(5, '0')).join('')
}

function printable(bits,prefix='LP1') {
  let s = ''
  for (let i = 0; i < bits.length; i += 5) s += alphabet[parseInt(bits.slice(i, i + 5), 2)]
  return prefix+'-' + s.replace(/(.{5})(?=.)/g, '$1-')
}

// Use a common schema in both directions. Times are UTC minutes, independent
// of the optional local day of the visit. Only normalized scalar values enter a book.
function transfer(take, record = {}) {
  const k = take(3, kinds.indexOf(record.kind))
  const kind = kinds[k]
  valid(kind)
  const site = take(23, record.site)
  const d = take(16, toDay(record.date))
  const date = d ? new Date((d - 1) * day).toISOString().slice(0, 10) : ''
  valid(toDay(date) === d && site > 0)
  const base = { kind, site, date }
  const identifier = (width, value) => {
    let n = 0
    for (const letter of value ?? '') {
      const i = names.indexOf(letter)
      valid(i > 0)
      n = n * 37 + i
    }
    let encoded = take(width, n), result = ''
    while (encoded) {
      result = names[encoded % 37] + result
      encoded = Math.floor(encoded / 37)
    }
    valid(/^[A-Z0-9]+$/.test(result))
    return result
  }
  if (kind === 'station') {
    const id = identifier(32, record.id)
    const channel = take(3, record.channel)
    valid(id.length >= 4 && id.length <= 6 && channel <= 6)
    return { ...base, id, channel }
  }
  if (kind === 'rail') {
    const tapped = take(1, Number(!!record.tapped))
    const length = take(3, record.beats?.length - 1) + 1
    const beats = Array.from({length}, (_, i) => take(1, record.beats?.[i] === '-' ? 1 : 0) ? '-' : '.').join('')
    valid(tapped || beats === '--.-')
    return { ...base, tapped: !!tapped, beats }
  }
  const time = start + take(26, Math.floor((record.time - start) / 60000)) * 60000
  valid(time < Date.UTC(2100, 0, 1))
  if (kind === 'orbit') {
    const elevation = take(10, Math.round(record.elevation * 10)) / 10
    const azimuth = take(9, Math.round(record.azimuth) % 360)
    const range = take(12, Math.round(record.range))
    valid(elevation <= 90 && azimuth < 360 && range >= 150 && range <= 3600)
    return { ...base, time, elevation, azimuth, range }
  }
  if (kind === 'sun') {
    const satellite = take(6, record.satellite)
    const total = take(13, Math.round(record.total * 10)) / 10
    const trace = Array.from({length:8}, (_, i) => take(5, record.trace?.[i]))
    valid(satellite >= 1 && total > 0)
    return { ...base, time, satellite, total, trace }
  }
  const id = identifier(27, record.id)
  const heat = take(11, record.temp == null ? 2047 : Math.round(record.temp * 10) + 950)
  const wind = take(11, record.speed == null ? 2047 : Math.round(record.speed * 10))
  const direction = take(9, record.dir == null ? 511 : Math.round(record.dir))
  const km = take(8, Math.round(record.km))
  const temp = heat === 2047 ? null : (heat - 950) / 10
  const speed = wind === 2047 ? null : wind / 10
  const dir = direction === 511 ? null : direction
  valid(id.length === 4 || (kind === 'water' && id.length === 5))
  valid(km <= 150 && (temp !== null || speed !== null))
  valid(temp === null || (kind === 'water' ? temp >= -5 && temp <= 50 : temp >= -95 && temp <= 65))
  valid((speed === null || speed <= 120) && (dir === null || (speed !== null && dir <= 360)))
  return { ...base, time, id, temp, speed, dir, km }
}

export function encode(record) {
  let bits = ''
  function put(n, v) {
    valid(Number.isInteger(v) && v >= 0 && v < 2 ** n)
    bits += v.toString(2).padStart(n, '0')
    return v
  }
  transfer(put, record)
  while ((bits.length + 16) % 5) bits += '0'
  put(16, checksum(magic + bits))
  valid(bits.length <= 150)
  return printable(bits)
}

function unpack(bits, picture) {
  let offset = 0
  const out = transfer(n => {
    offset += n
    valid(offset <= bits.length)
    return parseInt(bits.slice(offset - n, offset), 2)
  })
  const code = encode(out)
  const canonical = compact(code)
  valid(bits === (picture ? canonical.padEnd(150, '0') : canonical))
  return out
}

export const decode = text => unpack(compact(text), false)

function row(c, bits, y, on) {
  for(let i=0;i<32;i++) {
    c.fillStyle=bits[i]==='1'?on:'#274358'
    c.fillRect(17+i*9,y,7,6)
  }
}

function scan(rgba, y) {
  let bits=''
  for(let i=0;i<32;i++) {
    const x=20+i*9
    let sum=0
    for(let r=y-1;r<=y+1;r++) {
      for(let col=x-1;col<=x+1;col++) {
        const p=4*(320*r+col)
        sum+=rgba[p]+2*rgba[p+1]+rgba[p+2]
      }
    }
    bits+=sum>140*36?'1':'0'
  }
  return bits
}

// These are the same 160 panes in a radio picture and a picture book.
export function windowBits(code) {
  return magic + compact(code).padEnd(150,'0')
}

export function fromWindows(bits) {
  if(bits.length!==160 || !bits.startsWith(magic))return null
  try { return unpack(bits.slice(magic.length),true) }
  catch { return null }
}

export function paintWindows(c,code) {
  const bits=windowBits(code)
  c.fillStyle='#0d2033'
  c.fillRect(0,196,320,44)
  for(let i=0;i<5;i++)row(c,bits.slice(i*32),199+i*8,'#ffe7a6')
}

export function readWindows(rgba) {
  if (rgba?.length !== 320 * 240 * 4) return null
  let bits=''
  for(let i=0;i<5;i++)bits+=scan(rgba,202+i*8)
  return fromWindows(bits)
}

// Optional sixth row, above LP1 so a previous receiver can still open
// the postcard. Its check covers the matching card as well as the course.
function thread(code,id) {
  const bits='10110100'+id.toString(2).padStart(8,'0')
  // Exclude the old CRC. Appending it to its own payload already
  // brings the register to zero, losing all influence from the place.
  return bits+checksum(compact(code).slice(0,-16)+bits).toString(2).padStart(16,'0')
}

export function paintThread(c,code,id) {
  valid(Number.isInteger(id) && id>=0 && id<243)
  c.fillStyle='#09283c'
  c.fillRect(0,182,320,14)
  row(c,thread(code,id),186,'#afffed')
}

export function readThread(rgba,code) {
  if(rgba?.length!==320*240*4)return null
  const bits=scan(rgba,189)
  const id=parseInt(bits.slice(8,16),2)
  return id<243 && bits===thread(code,id)?id:null
}

// LH1 adds one destination to a postcard. The same 40 bits follow the
// LP1 data in a typed code or occupy two extra rows in a radio picture.
// The second row starts with '1' in ASCII, distinct from a ferry course.
const lh='0100110001001000', one='00110001'
function addressBits(code,site) {
  valid(Number.isInteger(site)&&site>0&&site<2**23)
  const to=site.toString(2).padStart(24,'0')
  const check=checksum(lh+one+compact(code).slice(0,-16)+to)
  return to+check.toString(2).padStart(16,'0')
}

export function letterCode(code,site) {
  return printable(compact(code)+addressBits(code,site),'LH1')
}

export function decodeLetter(text) {
  const bits=compact(text,'LH1',38)
  const record=unpack(bits.slice(0,-40),false)
  const site=parseInt(bits.slice(-40,-16),2)
  valid(bits.slice(-40)===addressBits(encode(record),site))
  return {record,site}
}

export function paintLetter(c,code,site) {
  const bits=addressBits(code,site)
  paintWindows(c,code)
  c.fillStyle='#0d2033'
  c.fillRect(0,175,320,21)
  row(c,lh+bits.slice(0,16),178,'#afffed')
  row(c,one+bits.slice(16),186,'#afffed')
}

export function readAddress(rgba,code) {
  if(rgba?.length!==320*240*4)return null
  const a=scan(rgba,181), b=scan(rgba,189)
  if(!a.startsWith(lh)||!b.startsWith(one))return null
  const bits=a.slice(16)+b.slice(8)
  const site=parseInt(bits.slice(0,24),2)
  try { return bits===addressBits(code,site)?site:null }
  catch { return null }
}
