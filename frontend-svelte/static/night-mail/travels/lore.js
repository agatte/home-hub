'use strict';
// Only chart positions are used here. A sky match cannot establish visibility or reception.
const nightLore = (() => {
  const tailSource = 'https://skyandtelescope.org/astronomy-news/meet-the-constellations-leo-the-lion/'
  const heartSource = 'https://science.nasa.gov/solar-system/skywatching/the-next-full-moon-will-be-the-last-of-four-consecutive-supermoons/'
  const notes = {
    Denebola: {
      title: 'The tip of a tail',
      fact: 'Denebola marks the tip of Leo’s tail.',
      letter: 'I crouched so low that only my ears showed above the sill. That lion flicked the end of his tail just as I jumped.',
      reference: tailSource
    },
    Regulus: {
      title: 'The lion’s heart',
      fact: 'An old Arabic name for Regulus means “the lion’s heart.”',
      letter: 'I held very still and put my ear to the lion’s heart. You know what a little cat sounds like when he purrs. Imagine that, but the size of the sky.',
      reference: heartSource
    },
    Deneb: {
      title: 'A feather in the mail',
      fact: 'Deneb marks the tail of Cygnus, the swan.',
      letter: 'I thought I’d caught the end of a tail. A white feather slipped between my paws instead. I tucked it in your letter.',
      reference: 'https://science.nasa.gov/solar-system/skywatching/night-sky-network/summer-triangle-corner-deneb/'
    },
    Dubhe: {
      title: 'A little way north',
      fact: 'A line from Merak through Dubhe in the Big Dipper points toward the North Star.',
      letter: 'I marked north on your envelope with one claw. Now you can unfold it in any town and turn it the right way up.',
      reference: 'https://www.lpi.usra.edu/education/skytellers/polaris/'
    },
    Betelgeuse: {
      title: 'A place to rest',
      fact: 'The red star Betelgeuse marks Orion’s shoulder.',
      letter: 'I tried curling up on the hunter’s shoulder. Plenty of room, but I like yours better.',
      reference: 'https://science.nasa.gov/missions/hubble/what-is-betelgeuse-inside-the-strange-volatile-star/'
    }
  }
  const names = Object.keys(notes)

  // Local east, north and up in km. Interpolate positions before projecting back
  // onto the sky, so near-zenith motion and the 360° seam are both continuous.
  function vector(alt, az, range = 1) {
    const h = alt * rad, a = az * rad, horizontal = range * Math.cos(h)
    return [horizontal * Math.sin(a), horizontal * Math.cos(a), range * Math.sin(h)]
  }
  const positions = pass => pass.samples.map(s => vector(s.elevation, s.azimuth, s.range))
  const blend = (a,b,t) => a.map((v,k) => v + t * (b[k] - v))
  function position(x, u, linear = false) {
    const i = Math.min(x.length-2, Math.floor(u))
    if (linear) return blend(x[i], x[i+1], u-i)
    // Four-point Lagrange interpolation through the surrounding minute fixes.
    // At either end the nearest four fixes still bracket u.
    const j = Math.max(1, Math.min(x.length-3, i)), t = u-j
    const a = -t*(t-1)*(t-2)/6, b = (t+1)*(t-1)*(t-2)/2
    const d = (t+1)*t*(t-1)/6, c = 1-a-b-d
    return x[j].map((_,k) => a*x[j-1][k] + b*x[j][k] + c*x[j+1][k] + d*x[j+2][k])
  }
  function separation(x,y) {
    const dot = x[0]*y[0] + x[1]*y[1] + x[2]*y[2]
    return Math.acos(clamp(dot/(Math.hypot(...x)*Math.hypot(...y)), -1, 1))/rad
  }
  function at(pass,x,u,p,star) {
    const time = pass.samples[0].time + Math.round(u*MIN)
    const v = position(x,u)
    const s = sky.navigators(time,p.lat,p.lon).find(s => s.name === star)
    return {
      time, range: Math.hypot(...v),
      elevation: Math.atan2(v[2], Math.hypot(v[0], v[1]))/rad,
      azimuth: (Math.atan2(v[0], v[1])/rad + 360) % 360,
      gap: s ? separation(v,vector(s.alt,s.az)) : 180,
      starAltitude: s?.alt ?? -90
    }
  }
  function marker(pass, u, p, star) {
    return at(pass,positions(pass),clamp(u,0,pass.samples.length-1),p,star)
  }

  // The upstream grouper brackets each pass with below-horizon samples. Recheck
  // its boundaries, cadence, geometry and smoothness before trusting a match.
  function track(pass, start, end, until) {
    const a = pass?.samples
    if (!Array.isArray(a) || a.length < 5 || a.length > 14 || !a[0] || !a.at(-1)) return
    if (a[0].time <= start || a.at(-1).time >= end || a.at(-1).time + MIN > until ||
        a[0].elevation > 5 || a.at(-1).elevation > 5) return
    for (const s of a) {
      if (!s || !Number.isSafeInteger(s.time) || s.time % MIN !== 0 ||
          ![s.azimuth,s.elevation,s.range].every(Number.isFinite) ||
          s.azimuth < 0 || s.azimuth >= 360 || s.elevation <= 0 || s.elevation > 90 || s.range <= 0) return
    }
    const x = positions(pass)
    for (let i = 0; i < a.length; i++) {
      const [e,n,u] = x[i]
      const height = Math.hypot(e,n,6371+u) - 6371
      if (height < 250 || height > 600) return
      if (!i) continue
      if (a[i].time - a[i-1].time !== MIN) return
      const step = Math.hypot(...x[i].map((v,k) => v-x[i-1][k]))
      if (step < 405 || step > 480) return
      if (i >= 2) {
        const bend = Math.hypot(...x[i].map((v,k) => v-2*x[i-1][k]+x[i-2][k]))
        if (bend < 20 || bend > 38) return
      }
    }
    return x
  }

  // Search only short intervals that could contain a match. Linear interpolation
  // of the star's direction is used for the search alone. Recompute at the actual
  // candidate instant before accepting, including for after-midnight samples.
  function closest(pass, x, p, catalog, star) {
    const limit = star === 'Regulus' || star === 'Denebola' ? 5 : 0.5
    let best
    for (let i = 0; i < x.length-1; i++) {
      const a = catalog[i][star], b = catalog[i+1][star]
      if (!a || !b) continue
      const left = separation(x[i],a), right = separation(x[i+1],b)
      if (Math.min(left,right) > limit + separation(x[i],x[i+1])/2 + 2) continue
      function gap(t,linear) {
        return separation(position(x,i+t,linear),blend(a,b,t))
      }
      function minimum(linear) {
        let l=0, r=1
        for (let j=0; j<20; j++) {
          const m=(r-l)/3
          if (gap(l+m,linear) < gap(r-m,linear)) r-=m
          else l+=m
        }
        const mid=(l+r)/2, angle=gap(mid,linear)
        if (left <= angle && left <= right) return {t:0,angle:left}
        if (right <= angle) return {t:1,angle:right}
        return {t:mid,angle}
      }
      const fit=minimum(false)
      if (fit.angle > limit + 0.01) continue
      const check=minimum(true)
      if (Math.abs(check.t - fit.t) > 0.05 || Math.abs(check.angle - fit.angle) > 0.3) continue
      const sampleIndex=i+fit.t, m=at(pass,x,sampleIndex,p,star)
      if (m.elevation < 6 || m.starAltitude < 6 || moon.solarHeight(m.time,p) >= -6) continue
      const upper=Math.max(m.gap,check.angle)
      if (upper <= limit && (!best || m.gap < best.angle)) {
        best = {star,when:m.time,angle:m.gap,sampleIndex,upper}
      }
    }
    return best
  }

  function alignment(pass,passIndex,x,p) {
    const catalog=pass.samples.map(({time}) => {
      const points={}
      for (const s of sky.navigators(time,p.lat,p.lon)) {
        if (names.includes(s.name)) points[s.name]=vector(s.alt,s.az)
      }
      return points
    })
    const matches=names.map(s => closest(pass,x,p,catalog,s)).filter(Boolean)
    const tail=matches.find(m => m.star === 'Denebola')
    const heart=matches.find(m => m.star === 'Regulus')
    if (tail && heart) {
      const forward = heart.when < tail.when
      return {kind:'alignment',passIndex,...tail,companion:heart,
        title:forward ? 'From heart to tail' : 'From tail to heart',
        fact:forward
          ? 'One ISS path passed near Regulus, the lion’s heart, then Denebola at the tip of his tail.'
          : 'One ISS path passed near Denebola, the tip of the lion’s tail, then Regulus, his heart.',
        letter:forward
          ? 'I put one paw by the lion’s heart and followed that bright thread all the way to the tip of his tail. I left the other end with you.'
          : 'I chased the end of that lion’s tail and found my way to his heart. I stayed there a minute, just to feel it purr.',
        reference:heartSource,tailReference:tailSource}
    }
    const chosen=matches.filter(m => m.upper <= (m.star === 'Denebola' ? 3 : 0.5))
      .sort((a,b) => a.upper - b.upper)[0]
    if (chosen) return {kind:'alignment',passIndex,...chosen,...notes[chosen.star]}
  }

  function zenith(n,p,start,end,until) {
    const almanac=moon.almanac(n.date,p.lat,p.lon)
    if (almanac?.phase !== 'Near new moon' || almanac.fraction > 0.01) return null
    const t=local(n.date,22,n.tz)
    const stars=sky.navigators(t,p.lat,p.lon)
    const s=stars.find(s => s.bright && s.alt < 73 && s.alt > 23)
    if (!s || s.name !== n.focus?.name) return null
    const [east,north,up]=vector(s.alt,s.az), phi=p.lat*rad
    const H=Math.atan2(-east,up*Math.cos(phi) - north*Math.sin(phi))
    const when=Math.round((t - H*86164091/(2*Math.PI))/MIN)*MIN
    if (when < start || when >= end || when > until || moon.solarHeight(when,p) >= -6) return null
    const peak=sky.navigators(when,p.lat,p.lon).find(a => a.name === s.name)
    if (!peak || peak.alt < 89) return null
    return {kind:'zenith',when,star:s.name,angle:90-peak.alt,
      title:'Right above us',
      fact:s.name+' passed almost directly overhead on a night near new moon.',
      letter:'I tipped my head back to follow '+s.name+' until I had to sit down. I’m glad it was only you and me at the window.',
      reference:'https://aa.usno.navy.mil/data/siderealtime'}
  }

  function discover(n,until) {
    const p=n?.p
    if (n?.valid !== true || n.day || !p || p.region || !Number.isSafeInteger(p.site) || p.site <= 0 ||
        !Number.isFinite(p.lat) || Math.abs(p.lat)>90 || !Number.isFinite(p.lon) || Math.abs(p.lon)>180 ||
        !Number.isFinite(until) || typeof n.tz !== 'string' || !n.tz ||
        !/^\d{4}-\d\d-\d\d$/.test(n.date)) return null
    const town=locations?.get(p.site)
    if (!town || town.lat !== p.lat || town.lon !== p.lon) return null
    const stamp=Date.parse(n.date)
    if (!Number.isFinite(stamp) || new Date(stamp).toISOString().slice(0,10)!==n.date) return null
    let start,end
    try { start=local(n.date,18,n.tz); end=local(n.date,30,n.tz) }
    catch { return null }
    until=Math.min(until,Date.now())
    if (start >= until || !Number.isFinite(start) || !Number.isFinite(end)) return null
    const passes=n.passes ?? (n.pass ? [n.pass] : [])
    if (!Array.isArray(passes)) return null
    if (!passes.length) return n.pass ? null : zenith(n,p,start,end,until)
    let best=null
    for (let i=0; i<passes.length; i++) {
      const x=track(passes[i],start,end,until)
      if (!x) continue
      const m=alignment(passes[i],i,x,p)
      if (!m) continue
      if (!best || (m.companion && !best.companion) ||
          (!!m.companion === !!best.companion && m.upper < best.upper)) best=m
    }
    return best
  }
  return {discover,marker}
})()

function discoverNight(n, until = Date.now()) {
  return nightLore.discover(n, until)
}
function loreMarker(pass, sampleIndex, p, star) {
  return nightLore.marker(pass, sampleIndex, p, star)
}
