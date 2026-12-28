import { encode } from '../post/code.js'
import { town } from '../same-sky/picker.js'
import { instant, sample } from '../same-sky/clock.js'
import { sampler } from '../same-sky/loom.js'

export const legs = ['train','flight','sky']
export const band = step => '162.' + (400 + 25*step)

// The letter stays separate from the travel book. Keep the complete LP1 mark,
// including different signals made in the same place on the same day.
export function address(index,record,destination,source='atlas') {
  const code=encode(record)
  const sender=index.receive(code)
  const pair=[town(index,index.get(sender.site)),town(index,destination)]
  if(pair[0].site===pair[1].site)throw new Error('Choose another town at the other end.')
  const time=sender.date?instant(sender.date,'03:15'):sample
  const plan=time!=null&&sampler(pair,time)
  if(!plan)throw new Error('Try another pair of towns for the star route.')
  const station=index.tune(pair[1].site,'station')
  // Start well away from the printed frequency, including at the band edges.
  const offset=station.channel<3?4:-3
  return {
    code,record:sender,source,plan,station,step:station.channel+offset,
    progress:0,opened:false,session:{last:null}
  }
}

export function practice(index,samples) {
  return address(index,index.tune(samples[0].site,'station'),index.get(samples[samples.length-1].site),'sample')
}

export function retained(letter,cards) {
  return letter.source!=='book'||cards.some(r=>encode(r)===letter.code)
}

// An exit does not earn a stamp. A callback left over from an earlier
// delivery must never advance its replacement, even for an identical LP1.
export function ticket(bag) {
  const owner=bag.letter
  const leg=legs[owner.progress]
  const attempt=Symbol()
  bag.pending=attempt
  return (arrived,failed=false)=>{
    if(bag.pending!==attempt)return false
    bag.pending=null
    if(!leg||!arrived||failed||bag.letter!==owner||legs[owner.progress]!==leg)return false
    owner.progress++
    return true
  }
}

export function tune(letter,step) {
  if(letter.progress!==3||letter.opened||!Number.isInteger(step)||step<0||step>6)return
  letter.step=step
}

export function openLetter(letter) {
  if(letter.progress!==3||letter.opened||letter.step!==letter.station.channel)return false
  letter.opened=true
  return true
}

export function story(letter) {
  if(letter.opened)return [
    'I saved you the warm end.',
    'There are a thousand voices in this little box.',
    'I’d trade the lot for the sound of your key in the door.',
    'Fig'
  ]
  switch(letter.progress) {
    case 0:return [
      'Dear Captain,',
      'Fig has been sleeping on the wireless ever since you left. Tonight he tapped out a whole letter.',
      'It’s addressed to you.',
      'Nell, Gannet Light'
    ]
    case 1:return [
      'Dear Captain,',
      'I punched the ticket twice. Once for you and once for whatever’s purring in the envelope.',
      'The airship is waiting on the roof.',
      'The night conductor'
    ]
    case 2:return [
      'Dear Captain,',
      'A little white paw rubbed the address off somewhere above the clouds.',
      'Can you stitch the two towns back together?',
      'The pilot of the Starling'
    ]
    default:return [
      'A light in the window',
      'Tune the dial to the frequency on your envelope.',
      '',''
    ]
  }
}
