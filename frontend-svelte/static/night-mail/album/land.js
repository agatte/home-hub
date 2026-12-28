import { line, oval, star } from '../ink.js'
import { colorado, idaho } from './land-alpine.js'
import { utah, newMexico, nevada } from './land-west.js'
import { hawaii, oklahoma, texas } from './land-range.js'

function lake(c,t) {
  c.save()
  for(let j=0;j<4;j++){
    const u = t*.38+j*.25
    const x = 370+j*39+10*Math.sin(u*5)
    c.globalAlpha = .5+.42*Math.cos(u*5)
    line(c,'#fff9cd',2,[x,326+j*14,x+21,326+j*14])
  }
  c.restore()
}

function marquee(c,t) {
  c.save()
  for(let j=0;j<15;j++){
    const x = 493+j*18.1
    const y = 302+14*Math.cos((x-599)*.012)
    c.globalAlpha = .86*((1+Math.cos(j*.58+2*t))/2)**5
    oval(c,'#ffbc4a',x,y,7.8)
    oval(c,'#fff9cb',x,y,5.6)
  }
  c.restore()
}

function spray(c,t) {
  c.save()
  for(let i=0;i<11;i++){
    const u = (i*.391 + t*.57)%1
    const x = 281+i*6 + 49*u
    const y = 136+i*5 + 51*u - (39+i*2)*Math.sin(u*Math.PI)
    c.globalAlpha = Math.sin(u*Math.PI)
    oval(c,'#fff7d7',x,y,3,2+i%4,.53)
  }
  c.restore()
}

function starlight(c,t) {
  c.save()
  for(const [x,y,i] of [[82,46,1],[173,140,4],[294,44,3],[534,78,2],[670,45,1]]){
    const f = .5+.5*Math.sin(t*1.45+i)
    c.globalAlpha = f*.88
    star(c,x,y,9+8*f,'#fff6bd')
  }
  c.restore()
}

export const land = {
  CO: {
    draw:colorado, live:lake, x:267, y:390, name:'Columbine Lake',
    alt:'Blue columbines frame a turquoise lake and a snowy pink summit.',
    hint:'Check the flat rock by the lake.',
    note:'I rang a columbine for breakfast and woke the whole valley.'
  },
  UT: {
    draw:utah, x:140, y:392, name:'A Moon That Fits',
    alt:'A full moon rises inside a glowing sandstone arch under trails of stars.',
    hint:'Look at the left foot of the arch.',
    note:'I found a window big enough to let the whole moon in.'
  },
  NM: {
    draw:newMexico, x:305, y:402, name:'Up Before Breakfast',
    alt:'Five bright hot air balloons float over adobe rooftops at sunrise.',
    hint:'Find the biggest wicker basket.',
    note:'I rose so early the sun had to catch up.'
  },
  HI: {
    draw:hawaii, live:spray, x:342, y:350, name:'One More Wave',
    alt:'A curling turquoise wave frames a little surfboard, red hibiscus and a volcano.',
    hint:'Follow the curl down to the board.',
    note:'I asked the volcano to keep my towel warm.'
  },
  NV: {
    draw:nevada, live:marquee, x:306, y:361, name:'The Pink Detour',
    alt:'A red coupe passes a neon flamingo and a big arrow in the desert twilight.',
    hint:'Try the golden window on wheels.',
    note:'I rode shotgun while the flamingo gave directions.'
  },
  ID: {
    draw:idaho, x:664, y:464, name:'Over the Rapids',
    alt:'A kayaker in a red helmet cuts through white water between steep wooded banks.',
    hint:'Check the foam below the paddle blade.',
    note:'The river put a different bend in each whisker.'
  },
  OK: {
    draw:oklahoma, x:594, y:347, name:'A Loft of Thunder',
    alt:'A windmill towers over a red barn and gold wheat as lightning forks in the distance.',
    hint:'There is a light in the hayloft.',
    note:'I tucked the thunder into a bale of hay.'
  },
  TX: {
    draw:texas, live:starlight, x:401, y:145, name:'Under One Star',
    alt:'A chestnut longhorn with a white blaze stands among bluebonnets beneath a single gold star.',
    hint:'Find the gap between the horns.',
    note:'I borrowed a saddle with two excellent handlebars.'
  }
}
