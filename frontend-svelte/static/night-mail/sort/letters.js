// Fiction. These pairs reference the bundled atlas by printed name, never a travel book.
function letter(from,town,kind,to,by,body,hint) {
  return {from,town,kind,to,by,body,hint}
}

export const bags=[
  {
    title:'First collection',
    prompt:'The rain washed off the addresses. Pick the town that fits.',
    letters:[
      letter('Kitty Hawk, NC', 'Hope, IN', 'air', 'Ada', 'May',
        'I nearly emptied the flowerpot last night. This morning there’s a curl of green where I put my finger to dig it up.',
        'What kept May watering an empty pot?'),
      letter('Star, ID', 'Star City, IN', 'orbit', 'Len', 'Pip',
        'Remember the single light over our porch? I sent it ahead of me. By the time it got to you it had streets and a mayor.',
        'Add a city to the town I left.'),
      letter('Sunrise, FL', 'Aurora, IN', 'sun', 'Captain', 'Tess',
        'At two this morning I went out for coal. There were green curtains moving in the sky. I came back with an empty bucket.',
        'Another name for the northern lights.'),
      letter('Bells, TN', 'Harmony, IN', 'rail', 'Bea', 'Kit',
        'I sang the low part. You came in a third above me. Even the old dog stopped howling to listen.',
        'Two different notes that sound good together.'),
      letter('Oceanside, CA', 'Long Beach, IN', 'water', 'Kit', 'Nell',
        'I walked past the last lifeguard, then three miles more. Still sand between my toes. The water here tastes sweet.',
        'A very long stretch of sand.'),
      letter('North Pole, AK', 'Santa Claus, IN', 'station', 'Sir', 'Ada',
        'Your red coat is mended. I found a little brass bell in the hem and enough soot in the pockets to draw a whole chimney.',
        'Who goes up a chimney in a red coat?')
    ],
    reply:{
      index:0, title:'Hope in a pot',
      body:'I’m glad it came up. I was beginning to think I’d sent you a button.',
      hint:'Find the pot May nearly emptied.'
    }
  },
  {
    title:'Night visitors',
    prompt:'A different creature left each mark. Match the visitor to the town.',
    letters:[
      letter('Omaha, NE', 'Bear, DE', 'orbit', 'Mr Pike', 'Cora',
        'I’m returning the little tent. The visitor unzipped it, ate our honey and left a paw print the size of a dinner plate.',
        'Big enough to open the tent and hungry for honey.'),
      letter('Clover, SC', 'Bee, NE', 'station', 'Lee', 'Jo',
        'Somebody went headfirst into a foxglove. The two little baskets on her legs came out so yellow I laughed.',
        'A flower visitor with a basket of pollen on each leg.'),
      letter('Portland, OR', 'Duck, NC', 'water', 'Ed', 'Una',
        'Your new lodger wants her bath outside. She climbed into my boot tray, quacked once and took off with all nine children.',
        'The nine children probably have webbed feet.'),
      letter('Anchorage, AK', 'Fox, MT', 'air', 'Anna', 'Sam',
        'There’s a red brush lying along the garden wall each morning. At sunrise two black ears turn to check it’s still there.',
        'A reddish cousin of the dog with a very bushy tail.'),
      letter('Little Rock, AR', 'Beaver, OR', 'rail', 'Luis', 'Dot',
        'Our last fence post has gone downstream. We found it holding up a splendid dam. The carpenter slapped the water at us.',
        'A flat tail and very good front teeth.'),
      letter('New Orleans, LA', 'Cricket, NC', 'sun', 'June', 'Max',
        'The tiny fiddler under my bed has finished tuning. Would you tell him our concert hall is closed until breakfast?',
        'A chirping insect whose stage is a floorboard.')
    ],
    reply:{
      index:2, title:'One more tail',
      body:'I filled the blue bowl. Nine little tails went up. Then their mother joined in.',
      hint:'Who borrowed Una’s boot tray?'
    }
  },
  {
    title:'The lunch counter',
    prompt:'Each order is hidden across the words. Read through the spaces.',
    letters:[
      letter('Sugar Land, TX', 'Toast, NC', 'rail', 'June', 'Nan',
        'The parcel went to a station with no name. The porter knew you by the jam on your cuffs.',
        'Read straight through “to a station”. Think of browned bread.'),
      letter('Providence, RI', 'Tea, SD', 'water', 'Ivy', 'Ben',
        'Leave the white apron on my hook. I’ll bring the kettle when the last train is in.',
        'Look inside “white apron”. Something to pour.'),
      letter('Burlington, VT', 'Sandwich, MA', 'sun', 'Ben', 'Art',
        'My cousins from Arkansas and Wichita Falls finally agree on one thing. It belongs between two slices of rye.',
        'Join the last letter of “Arkansas” to “and Wichita”.'),
      letter('Littleton, NH', 'Cocoa, FL', 'station', 'May', 'Lou',
        'My dog Coco ate the marshmallows again. Two cups, please. I’d like to warm both hands at once.',
        'Look at “Coco ate”. What goes under a marshmallow?'),
      letter('Savannah, GA', 'Orange, CA', 'air', 'Art', 'Ivy',
        'Set a place for Angel at the window. He makes a little spiral out of the peel and wears it like a watch.',
        'Look inside “for Angel”. Think of citrus.'),
      letter('Newark, NJ', 'Chili, NM', 'orbit', 'Lou', 'June',
        'At the beach I like a bowl so hot my glasses steam up. Put the beans in twice, please.',
        'Find the order in “beach I like”.')
    ],
    reply:{
      index:4, title:'Minute hand',
      body:'Angel left his watch behind. At half past three it was still making the whole carriage smell lovely.',
      hint:'Who made a watch out of peel?'
    }
  },
  {
    title:'Weather on the line',
    prompt:'Use the weather in each letter to find its town.',
    letters:[
      letter('Phoenix, AZ', 'Snowflake, AZ', 'sun', 'Len', 'Walt',
        'I got all six little arms onto the page before it melted. P.S. Please send another black mitten.',
        'One tiny, six-sided piece of winter.'),
      letter('Casper, WY', 'Thunderbolt, GA', 'air', 'Kit', 'Mina',
        'The sky came unstitched in one bright crooked line. The sound took its time getting here.',
        'A single flash and a very loud report.'),
      letter('Springfield, IL', 'Windy Hills, KY', 'orbit', 'Mina', 'Paul',
        'Four climbs to your door. The first cost me a hat. The second gave me a different one. I’ve tied this one on.',
        'Two words. Think of the moving air and the climbs.'),
      letter('Las Vegas, NV', 'Rainbow, CA', 'rail', 'Walt', 'Jean',
        'It stopped raining at the station. Every paint pot in my box is up there, in the right order, in one long arch.',
        'A curve of colours after rain.'),
      letter('Boston, MA', 'Frost, MN', 'water', 'Bess', 'Pete',
        'By dawn a white fern had grown across the outside of my window. One warm thumb made a little hole in the leaves.',
        'A thin coat of ice crystals.'),
      letter('Syracuse, NY', 'Sunshine, CO', 'station', 'Paul', 'Bess',
        'The cat keeps moving his bed six inches to the right. He’ll be through the wall by four if the sky stays clear.',
        'Fig likes to follow a warm patch on the rug.')
    ],
    reply:{
      index:2, title:'Exchange of hats',
      body:'Do come again. I have your first hat. The one you’re wearing belongs to our weathervane.',
      hint:'Find the hill where Paul lost his hat.'
    }
  },
  {
    title:'A seat in the band',
    prompt:'Match the sound in each letter to a name on the rack.',
    letters:[
      letter('Tacoma, WA', 'Bell, CA', 'water', 'Finn', 'Sid',
        'I let the rope go on the third stroke and rose clear off the floor. Your tower is much taller than I thought.',
        'What rings when you pull a rope in a tower?'),
      letter('Madison, WI', 'Tuba City, AZ', 'rail', 'Nan', 'Mac',
        'A lost kitten rode all the way to your concert in the great brass funnel. At my lowest note he purred back.',
        'A great coil of brass that plays down low.'),
      letter('Cleveland, OH', 'Reed, AR', 'air', 'Mac', 'Elle',
        'I’ve enclosed a thin little tongue of cane. Tie it to the mouthpiece. Your clarinet will get its voice back.',
        'The bit of a clarinet that vibrates.'),
      letter('Hartford, CT', 'Viola, WI', 'orbit', 'Sid', 'Ola',
        'Your fiddle’s big sister is safe with me. The low C is so dark and soft I’m learning to play everything on that string.',
        'Between the violin and the cello.'),
      letter('Birmingham, AL', 'Triangle, VA', 'station', 'Ola', 'Vic',
        'Three sides, one open corner. I counted a hundred and twelve bars of rest, sneezed and missed my only note.',
        'Tap the metal shape with a little steel rod.'),
      letter('Jackson, MS', 'Singer, LA', 'sun', 'Elle', 'Nan',
        'Our soloist forgot every word. Then the baby in the front row opened her mouth and gave us a perfect high A.',
        'Which performer brings only a voice?')
    ],
    reply:{
      index:4, title:'Another bar',
      body:'We waited one more bar for you. Everyone thought the sneeze was marked in the score.',
      hint:'Whose only note came after 112 bars?'
    }
  },
  {
    title:'After midnight',
    prompt:'Read the first letter of each word. Leave out the greeting and signature.',
    letters:[
      letter('Washington, DC', 'Earth, TX', 'station', 'Kit', 'Sal',
        'Everybody aboard remembers the hammock.',
        'The E in Everybody, the A in aboard. Keep going.'),
      letter('Roswell, NM', 'Mars, PA', 'air', 'Bo', 'Fig',
        'Mice aboard. Request supplies.',
        'Four words. Four initials.'),
      letter('Newport, ME', 'Jupiter, FL', 'water', 'Uma', 'Pip',
        'Just unpacked. Please investigate the escaping rabbit.',
        'Take one initial from each word, starting with J.'),
      letter('Minneapolis, MN', 'Orion, IL', 'orbit', 'Pip', 'Jay',
        'Our roof is open now.',
        'Start with O and R.'),
      letter('Denver, CO', 'Venus, TX', 'rail', 'Jay', 'Uma',
        'Very early. Nobody up. Snowing.',
        'Read the starts of all five words, including Snowing.'),
      letter('Dover, DE', 'Vega, TX', 'sun', 'Nan', 'Bo',
        'Visit every greenhouse again.',
        'One letter each from four words.')
    ],
    reply:{
      index:1, title:'Guests for lunch',
      body:'Two sandwiches enclosed. I’ve marked the smaller one for the mice, but I expect they’ll ignore that.',
      hint:'Look for the short request for supplies.'
    }
  },
  {
    title:'Connections',
    prompt:'Match the journey in the message to a place on the line.',
    letters:[
      letter('Kansas City, MO', 'Junction, UT', 'rail', 'Hope', 'Fern',
        'There were three sets of tracks at breakfast. By lunch the trains had traded passengers and gone three different ways.',
        'Where lines meet and separate.'),
      letter('Lansing, MI', 'Tunnel Hill, GA', 'sun', 'Lark', 'Sol',
        'We ducked into the hillside in summer. When the little arch of daylight grew big again, everyone was wearing a coat.',
        'A dark passage cut through high ground.'),
      letter('Charleston, WV', 'Ferry, AK', 'orbit', 'Rita', 'Bert',
        'The bus driver set the brake and went up to feed the gulls. A mile from shore and we were still in our seats.',
        'A boat that takes the whole bus across.'),
      letter('Baltimore, MD', 'Stagecoach, NV', 'water', 'Bert', 'Rita',
        'Four fresh horses at each stop. By the third change even the mailbags wanted to stretch their legs.',
        'A coach that makes its journey in stages.'),
      letter('Louisville, KY', 'Airway Heights, WA', 'air', 'Sol', 'Hope',
        'The pilot tipped a wing and there was our roof, no bigger than your thumbnail. I could still pick out the red chimney.',
        'Two words. A route through the air, high above us.'),
      letter('Bismarck, ND', 'Railroad, PA', 'station', 'Fern', 'Lark',
        'A road with two steel ribbons and a thousand wooden ties. We followed it all night and never touched the steering wheel.',
        'What kind of road runs on rails?')
    ],
    reply:{
      index:2, title:'A scarf at sea',
      body:'We found your scarf on the upper deck. The driver says the gulls have promised to leave it alone.',
      hint:'Find the passenger who crossed the water in a bus.'
    }
  },
  {
    title:'The paper garden',
    prompt:'Every place is hiding in the garden. Follow the plants.',
    letters:[
      letter('Tulsa, OK', 'Sunflower, MS', 'sun', 'Dot', 'Sol',
        'I handed out the last of the striped seeds today. The yellow head above the fence was taller than the postman.',
        'A tall golden flower with a dark, seedy middle.'),
      letter('Wichita, KS', 'Violet, LA', 'station', 'Sol', 'Dot',
        'I pressed one purple flower from the shady bank. Now the dictionary smells like April.',
        'A flower that lends its name to a shade of purple.'),
      letter('Boulder, MT', 'Daisy, GA', 'orbit', 'Ivy', 'Al',
        'He loves me, he loves me not. I ran out of white petals with one golden button left, so I counted it too.',
        'A yellow centre and a ring of simple white petals.'),
      letter('Allentown, PA', 'Rose, OK', 'water', 'Al', 'Lou',
        'You put a red bloom in my buttonhole. I keep finding bits of the thorn in my best shirt. I wore it all the way home.',
        'Red petals and a very prickly stem.'),
      letter('Sioux Falls, SD', 'Blossom, TX', 'rail', 'Lou', 'Min',
        'The apple trees have covered the tracks in pink and white confetti. I tucked a little bit of next September in here for you.',
        'What grows on a branch before it bears fruit?'),
      letter('Cedar Rapids, IA', 'Willow, AK', 'air', 'Min', 'Ivy',
        'The old tree is fishing again. Long green lines in the river and nothing caught in fifty years.',
        'A tree with weeping branches.')
    ],
    reply:{
      index:5, title:'It bit',
      body:'It caught something. My hat. We need the long ladder, and I owe you fifty years of apologies.',
      hint:'Who wrote about the fishing tree?'
    }
  },
  {
    title:'Last collection',
    prompt:'Look for the pieces of a letter’s journey in the names below.',
    letters:[
      letter('Bells, TN', 'Stamps, AR', 'rail', 'Bea', 'Kit',
        'I stuck six tiny pictures on the parcel. The clerk weighed it and said it needed a seventh.',
        'Tiny pictures that pay for postage.'),
      letter('Salt Lake City, UT', 'Page, AZ', 'air', 'Kit', 'Bea',
        'The number at the foot went straight from 45 to 47. Look under the cat. He likes to sit on the one we’re missing.',
        'One numbered side of a leaf.'),
      letter('Fort Wayne, IN', 'Story, WY', 'station', 'May', 'Ada',
        'It started with a pot of dirt, went round the world and ended with a bean. The children want to hear it again.',
        'Something you can tell with a beginning, a middle and an end.'),
      letter('Richmond, VA', 'Reading, PA', 'orbit', 'Ada', 'Pip',
        'Your last chapter kept me up till four. The library wants its book back. Would you mind coming to say the big words?',
        'What you’re doing with this letter now.'),
      letter('Hilo, HI', 'Seal Beach, CA', 'water', 'Len', 'Nell',
        'I pressed the brass paw into a drop of red wax. It kept the envelope shut even when the tide got into my basket.',
        'Wax closes the envelope. Where does the tide meet sand?'),
      letter('Kitty Hawk, NC', 'Home, WA', 'sun', 'Nell', 'May',
        'I can find the key in the dark. The first stair creaks. The kettle has just started singing. This is as far as I go.',
        'Where you were trying to get to all along.')
    ],
    reply:{
      index:5, title:'Nobody was asleep',
      body:'I left the porch light on. Your key turned so quietly. The first stair gave you away.',
      hint:'Find the writer with a key and a creaking stair.'
    }
  }
]
