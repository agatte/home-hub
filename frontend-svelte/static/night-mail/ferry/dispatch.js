import { paper } from '../ink.js'
import { encode, paintThread, paintWindows, readThread, readWindows } from '../post/code.js'
import { encode36, decode36 } from '../post/radio.js'
import { crossings, follows } from './crossing.js'
import { cardPattern } from './passages.js'

// Three moorings, five marks. One byte can hold the entire port-hand path.
// The mark on the chart fixes the sum, so the other side is determined.
const number = course => course.reduce((value,[a])=>value*3+a,0)

export function readCourse(pixels,record) {
  const mark=readWindows(pixels)
  if(!mark || encode(mark)!==encode(record))return null
  const id=readThread(pixels,encode(mark))
  if(id===null)return null
  const trip=crossings(cardPattern(record)).find(r=>number(r.course)===id)
  return trip?.course??null
}

export function sendCourse(image,record,course) {
  if(course.length!==5 || !crossings(cardPattern(record)).some(r=>follows(r.course,course))){
    throw new Error('The crossing doesn’t match the card.')
  }
  const code=encode(record)
  const c=paper(320,240)
  c.imageSmoothingQuality='high'
  c.drawImage(image,0,0,320,182)
  paintThread(c,code,number(course))
  paintWindows(c,code)
  const wav=encode36(c.getImageData(0,0,320,240).data)
  // Read back the actual sound before offering it for download.
  const pixels=decode36(wav.buffer)
  const recovered=readWindows(pixels)
  const path=recovered && readCourse(pixels,recovered)
  if(!path || encode(recovered)!==code || !follows(path,course))throw new Error('The signal lost a light.')
  return wav
}
