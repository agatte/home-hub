// 57 navigation stars and Polaris, in U.S. Naval Observatory numbering.
// Apparent coordinates at 2000-01-01 12 UT from aa.usno.navy.mil/data/celnav.
// RA from GHA Aries minus GHA of the star. The last column is display emphasis.
/** @type {Array<[string, number, number, number]>} */
const stars = [
  ["Polaris",38.19,89.267,1],
  ["Alpheratz",2.0934,29.0912,0],
  ["Ankaa",6.5658,-42.3119,0],
  ["Schedar",10.1254,56.5401,0],
  ["Diphda",10.8935,-17.9906,0],
  ["Achernar",24.4264,-57.2437,1],
  ["Hamal",31.7924,23.462,0],
  ["Acamar",44.566,-40.3103,0],
  ["Menkar",45.5697,4.0874,0],
  ["Mirfak",51.0829,49.862,0],
  ["Aldebaran",68.9815,16.5077,1],
  ["Rigel",78.6365,-8.2042,1],
  ["Capella",79.1753,45.9973,1],
  ["Bellatrix",81.2846,6.3477,0],
  ["Elnath",81.575,28.6061,0],
  ["Alnilam",84.0554,-1.2041,0],
  ["Betelgeuse",88.7949,7.4052,1],
  ["Canopus",95.9962,-52.6976,1],
  ["Sirius",101.2902,-16.7178,1],
  ["Adhara",104.6605,-28.9734,0],
  ["Procyon",114.8274,5.2236,1],
  ["Pollux",116.3306,28.0243,1],
  ["Avior",125.6389,-59.5079,0],
  ["Suhail",137.0039,-43.4304,0],
  ["Miaplacidus",138.3154,-69.7139,0],
  ["Alphard",141.898,-8.6582,0],
  ["Regulus",152.0926,11.9665,1],
  ["Dubhe",165.9297,61.7473,0],
  ["Denebola",177.2622,14.5717,0],
  ["Gienah",183.9491,-17.5389,0],
  ["Acrux",186.6495,-63.0924,1],
  ["Gacrux",187.7904,-57.1068,0],
  ["Alioth",193.5013,55.9567,0],
  ["Spica",201.2937,-11.1586,1],
  ["Alkaid",206.8781,49.3109,0],
  ["Hadar",210.9491,-60.3664,1],
  ["Menkent",211.6648,-36.365,0],
  ["Arcturus",213.9091,19.1825,1],
  ["Rigil Kentaurus",219.8933,-60.8276,1],
  ["Zubenelgenubi",222.7129,-16.0386,0],
  ["Kochab",222.6608,74.153,0],
  ["Alphecca",233.6641,26.7147,0],
  ["Antares",247.3425,-26.4289,1],
  ["Atria",252.1458,-69.0234,0],
  ["Sabik",257.5851,-15.7228,0],
  ["Shaula",263.3906,-37.1014,0],
  ["Rasalhague",263.7247,12.561,0],
  ["Eltanin",269.1408,51.4894,0],
  ["Kaus Australis",276.0313,-34.3833,0],
  ["Vega",279.2252,38.7847,1],
  ["Nunki",283.8055,-26.2961,0],
  ["Altair",297.687,8.8689,1],
  ["Peacock",306.3956,-56.7371,0],
  ["Deneb",310.3496,45.2824,1],
  ["Enif",326.0393,9.8749,0],
  ["Alnair",332.0473,-46.9652,0],
  ["Fomalhaut",344.4052,-29.6262,1],
  ["Markab",346.1848,15.2051,0]
]
const rad = Math.PI / 180
const {sin,cos,atan2,hypot} = Math
const wrap = n => (n % 360 + 360) % 360

// A souvenir planisphere. UTC approximates UT1. Apply IAU 1976 precession,
// omit proper motion, nutation, refraction, observer height and terrain.
export function navigators(time, lat, lon) {
  const d = (time - Date.UTC(2000,0,1,12)) / 86400000
  const T = d / 36525
  const gst = 280.46061837 + 360.98564736629 * d + .000387933 * T * T - T ** 3 / 38710000
  const sidereal = wrap(gst + lon) * rad
  const phi = lat * rad
  const unit = T * rad / 3600
  const za = unit * (2306.2181 + T * (.30188 + T * .017998))
  const z = unit * (2306.2181 + T * (1.09468 + T * .018203))
  const tilt = unit * (2004.3109 - T * (.42665 + T * .041833))
  return stars.map(([name,ra,dec,bright],n) => {
    const a = ra * rad + za
    const b = dec * rad
    const u = cos(b) * sin(a)
    const v = cos(tilt) * cos(b) * cos(a) - sin(tilt) * sin(b)
    const w = sin(tilt) * cos(b) * cos(a) + cos(tilt) * sin(b)
    const hour = sidereal - atan2(u,v) - z
    const across = hypot(u,v)
    const east = -across * sin(hour)
    const north = w * cos(phi) - across * cos(hour) * sin(phi)
    const up = w * sin(phi) + across * cos(hour) * cos(phi)
    const alt = atan2(up,hypot(east,north)) / rad
    const az = wrap(atan2(east,north) / rad)
    return { n, name, bright, alt, az }
  }).filter(p => p.alt > 0).sort((a,b) => b.alt - a.alt)
}

// A constant viewing time without a timezone database or DST assumptions.
// Eastern longitudes in this U.S. chart are on Alaska's side of the date line.
export function atNine(date,p) {
  const lon = p.lon > 0 ? p.lon - 360 : p.lon
  const time = Date.parse(date + 'T21:00:00Z') - lon * 240000
  return navigators(time,p.lat,p.lon)
}
