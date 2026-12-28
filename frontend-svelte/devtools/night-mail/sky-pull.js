import { limited } from '../../static/night-mail/post/sheets.js'
import { field } from '../../static/night-mail/post/directory.js'
import { parseOrbit } from '../../static/night-mail/post/orbit.js'

// Optional global fetch for the portable edition. The only input is the
// current clock. No atlas selection or postmark ever reaches this function.
const stamp = ms => new Date(ms).toISOString().replace(/[-:]/g,'').replace('.000','')
async function getJSON(url, signal) {
  const response=await fetch(url, {
    signal, credentials:'omit', referrerPolicy:'no-referrer', redirect:'error',
    cache:'no-store', headers:{Accept:'application/json'}
  })
  if(!response.ok || !response.body)throw new Error('Could not fetch readings.')
  return JSON.parse(await limited(response.body,580000))
}

export async function refreshSky(signal) {
  const now=Date.now()
  const end=Math.floor(now/60000)*60000
  const start=end-86400000
  const track='https://sscweb.gsfc.nasa.gov/WS/sscr/2/locations/iss/'+stamp(start)+','+stamp(end)+'/geo/'
  const sun='https://services.swpc.noaa.gov/json/goes/primary/magnetometers-6-hour.json'
  // Partial success is useful. Do not replace a working plate on a bad response.
  const [orbit,sky]=await Promise.all([
    getJSON(track,signal).then(parseOrbit).catch(()=>null),
    getJSON(sun,signal).catch(()=>null)
  ])
  const reading=field(sky)
  return {
    orbit:orbit?.start===start?orbit:null,
    sky:reading && reading.time<=now && reading.time>now-45*60000?sky:null
  }
}
