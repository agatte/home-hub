import { arizona, arizonaLife, california, sunbeams } from './timber.js'
import { alabama, exhaust, arkansas, glints } from './rockets.js'
import { dakota, nebraska, flight } from './prairie.js'
import { wisconsin, ohio, music } from './midway.js'

export const graver = {
  AZ:{draw:arizona,live:arizonaLife,x:600,y:270,name:'Last One There',
    alt:'A roadrunner races past a towering cactus below red mesas.',
    hint:'Look between the thorns.',note:'I let the bird get a head start.'},
  CA:{draw:california,live:sunbeams,x:420,y:341,name:'Among Giants',
    alt:'A camper stops where the sun breaks through the redwoods.',
    hint:'Check the curtains.',note:'I counted the rings until I forgot which year I was in.'},
  AL:{draw:alabama,live:exhaust,x:565,y:379,name:'Post to the Moon',
    alt:'A silver rocket leaves the gantry on a billow of golden fire.',
    hint:'Look for a window in the scaffolding.',note:'I asked for a moon rock and got a bag of crumbs.'},
  AR:{draw:arkansas,live:glints,x:218,y:376,name:'The Light Below',
    alt:'A brass lamp sets off a whole cavern of quartz and emerald reflections.',
    hint:'On the warm side of a mineral shelf.',note:'I found a spare star in the cellar.'},
  ND:{draw:dakota,x:160,y:324,name:'Northern Delivery',
    alt:'Aurora curtains hang above a snowy mailbox and the lights of a grain elevator.',
    hint:'I am waiting for a letter.',note:'I put the northern lights in an envelope but they leaked out the sides.'},
  NE:{draw:nebraska,live:flight,x:644,y:482,name:'The Long Way Back',
    alt:'Two sandhill cranes cross the winding Platte in the morning light.',
    hint:'Down among the reeds.',note:'I counted two long shadows for every pair of wings.'},
  WI:{draw:wisconsin,x:196,y:394,name:'The Cream Line',
    alt:'A curious dairy cow looms over a milk can in a summer pasture.',
    hint:'At the lip of the can.',note:'I volunteered to check the cream.'},
  OH:{draw:ohio,live:music,x:382,y:346,name:'After the Encore',
    alt:'A red archtop guitar stands in a pool of light by the lake.',
    hint:'Try the amplifier.',note:'I played one string very quietly and the whole lake hummed.'}
}
