import { frameSearch } from './frame-search.js'
import * as radio from '../post/radio.js'

self.onmessage = ({data}) => {
  try {
    const frame = frameSearch(data, radio)
    postMessage(frame, [frame.pixels.buffer])
  } catch {
    postMessage(null)
  }
}
