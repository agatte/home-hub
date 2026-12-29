import { line, oval, path, wash } from './ink.js'

// The press sometimes has only a dozen pixels for a face. Keep the
// gold-green eyes and the three stripes legible even on a moving boat.
// Origin on the eye line. Chin +15, ear tips -22, cheeks ±20.
const ink = '#141422', moon = '#fff1cf', stripe = '#332d37'

export function tabby(c, open = 1, gaze = 0) {
  c.save()
  c.lineJoin = c.lineCap = 'round'
  path(c, 'M-17-7Q-21-24-17-22Q-13-20-7-13Q0-15 7-13Q15-22 18-22Q20-21 17-7L20 2L21 1Q20 11 7 14L1 16L-8 14Q-18 11-21 2L-18 3L-20-1Z',
    wash(c,-14,15,'#998e86','#5c5660','#51434a','#d5b797'),ink,1.65)
  path(c,'M-9-12Q-5-9-5-4L-11-10M-5-13L-1-8L1-13L4-13L3-7L7-11L5-4L1-7L0-4L-3-7L-5-5Z',stripe)
  for (const side of [-1,1]) {
    c.save()
    c.scale(side,1)
    path(c,'M10-12Q15-19 17-19L15-8L14-13L13-10Z','#de9172')
    path(c,'M8-13L17-21L12-15L15-16L10-11M3-2Q5-8 10-8L6-5L9-6Z','#ffe2a5')
    path(c,'M12-1L17-6L18-3L14 0L19-1L19 1L13 3L17 4L12 5L16 7L7 5L5 1Z',stripe)
    path(c,'M0 6Q5 3 8 7L14 7L11 9L14 9L6 13L3 13L0 15L-1 14Z',moon)
    path(c,'M7 8Q18 6 24 6M7 10Q18 10 22 13',null,moon,.92)
    c.translate(8,-.25)
    if (open > .15) {
      c.scale(1,open)
      oval(c,ink,0,0,6,6.2)
      oval(c,'#ece493',0,.1,4.85,5)
      oval(c,ink,gaze*side,0,2.83,4.65)
      oval(c,moon,gaze*side+1.25,-2.1,1.31)
    } else {
      path(c,'M-4 0 Q0 4 5-1',null,ink,1.9)
      path(c,'M-3 2Q0 5 4 1',null,'#d8ba94',.8)
    }
    c.restore()
  }
  path(c,'M-3 5Q0 4 3 5L0 8Z','#dc876a',ink,.95)
  path(c,'M-4 10Q0 11 0 8Q0 11 4 10',null,ink,.93)
  c.restore()
}

export function littlePaw(c, x, y, size = 1) {
  c.save()
  c.translate(x,y)
  c.scale(size,size)
  oval(c,ink,0,0,5.8,4.1)
  oval(c,'#9c8674',0,-.3,5.04,3.25)
  for (const dx of [-1.5,1.5]) line(c,stripe,.9,[dx,.4,dx+.36,3])
  c.restore()
}
