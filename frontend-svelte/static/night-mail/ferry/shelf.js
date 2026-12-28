// Hosted edition only. No card, route, location or time is a checkpoint.
import { readProgress, remember } from './passages.js'

export const key='night-mail.knocks.v1'
export function loadFinds() {
  try {
    const raw=localStorage.getItem(key)
    if(raw && raw.length<=64)return readProgress(JSON.parse(raw))
  }catch { /* A private window may deny storage. */ }
  return null
}
export function keepFinds(data) {
  try {
    const current=remember(loadFinds(),data)
    localStorage.setItem(key,JSON.stringify(current))
    return current
  }catch { return null }
}
