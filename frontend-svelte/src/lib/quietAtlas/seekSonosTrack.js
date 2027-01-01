import { apiPost } from '$lib/api.js'

/** @param {{track:string, artist:string, album:string, duration:number, position:number}} selection */
export function seekSonosTrack(selection) {
  return apiPost('/api/sonos/seek', selection, {timeout:10000})
}
