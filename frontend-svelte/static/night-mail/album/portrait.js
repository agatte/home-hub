import { line, oval, path, random, rect, shape, star, wash } from '../ink.js'
import { coast, ink, cream, gold, ember, copper, teal, cut, within } from './portrait-sky.js'
import { mascot } from './portrait-fig.js'

/** @typedef {CanvasRenderingContext2D} Press */
const claret='#89222a', red='#bf2925', flame='#ff7950', sea='#163954'
const sky='#338199', oak='#592a2d'

/** @param {Press} c @param {boolean} fancy */
function streamers(c,fancy) {
  const ends='M289 619C220 618 143 465 -20 491L50 541L-12 594C134 543 133 661 251 673Z M278 608C157 597 100 709 -27 635L14 689L-28 731C106 778 162 692 255 705Z'
  path(c,ends,ember,ink,8)
  within(c,ends,()=>{
    path(c,'M5 575C126 510 149 625 223 621L247 693L180 665C162 593 50 539 7 607M0 727Q49 755 151 684Q171 666 273 617V705L66 771Z',claret)
    path(c,'M30 505Q100 467 201 591Q90 497 30 505M47 665Q136 679 225 602Q150 684 47 665',flame)
    for(let j=0;j<13;j++){
      cut(c,j%3 ? red : flame,61+j*5,548+j,9,24+j*.8,2.5,-2)
      cut(c,j%4 ? red : flame,31+j*7,713-j,13,-22-j*.4,2,-3)
    }
    if(fancy) {
      path(c,'M1 569C118 529 160 643 227 645M-5 719Q76 750 151 685L211 653',null,gold,9)
      path(c,'M30 553Q111 523 166 609M-1 704Q79 735 134 678',null,cream,2)
      for(let i=0;i<5;i++)shape(c,cream,[58+i*18,518+i*i*2,68+i*18,509+i*i*2,78+i*18,518+i*i*2,68+i*18,526+i*i*2])
    }
  })
}

/** @param {Press} c */
function jacket(c) {
  const coat='M97 902Q110 714 215 655L306 583L562 580L677 655Q750 712 752 928H92Z'
  path(c,coat,sea,ink,9)
  within(c,coat,()=>{
    path(c,'M133 844Q193 697 277 684L227 754L272 727L308 767L317 730L463 909L630 729L687 785L654 724L715 778L744 866L363 915Z',ink)
    path(c,'M304 612L557 622L565 701L517 807L439 872L356 747L324 727Z',cream)
    path(c,'M313 653L534 621L516 738L507 710L475 744L478 717L448 759L445 729L414 745L418 726L389 748L383 709L353 726L354 695L319 692Z','#d99a63')
    path(c,'M321 611L382 754L454 887L304 823L240 732L299 720L233 695L278 611Z M566 578L641 661L603 719L658 712L602 789L480 890L517 767Z',teal,ink,7)
    path(c,'M343 672L431 851L288 753L320 737L264 691L312 711M570 641L531 821L607 743L578 741L631 669Z',sea)
    path(c,'M264 684L316 718L277 742L421 863M608 627L635 674L582 724L631 726L550 818',null,gold,4)
    for(let j=0;j<11;j++) {
      cut(c,j%3 ? sky : gold,198+j*4,705+j*4,-43+j,58,3,6)
      cut(c,j%3 ? sky : gold,644+j*4,670+j*4,21,55,3,-7)
    }
  })
  for(const [x,y] of [[335,743],[575,717]]) {
    oval(c,ink,x,y,18)
    oval(c,copper,x,y,14)
    oval(c,gold,x,y-3,12)
    star(c,x,y-3,9,cream)
  }
}

/** @param {Press} c @param {boolean} fancy */
function scarf(c,fancy) {
  const band='M240 554C325 611 534 633 604 545Q642 576 622 603Q634 646 584 650C509 705 357 733 228 645Z'
  path(c,band,claret,ink,7)
  within(c,band,()=>{
    path(c,'M252 537Q465 682 617 529L639 571Q563 632 452 642Q576 642 650 586C575 682 414 710 299 661Z',ember)
    path(c,'M298 583Q432 671 611 560Q571 608 472 621L506 627Q414 648 298 583M336 654Q417 699 553 656Q441 710 336 654',flame)
    cut(c,red,321,622,118,31,7,28)
    cut(c,claret,331,626,75,26,5,20)
    for(let i=0;i<12;i++)cut(c,red,512+i*9,657-i*3,13,-14,2.7,2)
    if(fancy) {
      path(c,'M343 676C462 722 585 656 635 600',null,gold,9)
      path(c,'M339 663C470 712 587 643 636 588',null,cream,2)
    }
  })
  path(c,'M216 601Q239 565 275 574Q311 567 345 611L332 659L287 695Q228 683 215 642Z',red,ink,8)
  path(c,'M220 626Q265 649 280 683L249 668M274 584Q264 614 307 652L339 613L309 650L278 635L241 610Z',claret)
  path(c,'M220 615Q251 539 306 606Q288 594 267 600L306 655L282 675Q284 638 220 615',ember)
  cut(c,flame,231,608,56,-26,6,-18)
  for(let i=0;i<8;i++)cut(c,claret,235+i*5,628+i*3,15,24,2.5,3)
  if(fancy){
    oval(c,ink,285,626,31)
    oval(c,gold,285,626,26)
    oval(c,claret,285,626,19)
    star(c,285,626,22,cream,.92)
    oval(c,gold,285,626,6)
  }
}

/** @param {Press} c @param {number} x @param {number} y @param {number} d */
function paw(c,x,y,d) {
  c.save()
  c.translate(x,y)
  c.scale(d,1)
  c.rotate(.082)
  const sock=d===1
  const light=sock ? '#fffae1' : sky, shade=sock ? '#d39862' : ink
  path(c,'M-96 8Q-122 -59 -46 -121L22 -94L39 -54Q-17 -58 -59 23Z',teal,ink,8)
  path(c,'M-89 -7Q-81 -69 -33 -85L-6 -68Q-52 -49 -63 7Z',sea)
  cut(c,gold,-97,-7,68,-79,5,-35)
  cut(c,gold,-89,-4,70,-74,2,-31)
  path(c,'M-83 7C-84 -50 -35 -83 6 -72Q54 -68 80 -25Q106 19 75 39Q59 50 36 43Q14 58 -16 45Q-41 51 -61 34Q-84 34 -83 7Z',sock?cream:sea,ink,8)
  path(c,'M-77 -1Q-75 -36 -49 -48Q-53 -28 -57 -23L-38 -40L-31 -10Q-24 -28 0 -39L39 -27L27 -43Q63 -35 80 -7Q65 -35 29 -53Q-4 -72 -32 -57Q-74 -43 -77 -1Z',light)
  path(c,'M-81 -2Q-73 27 -46 11Q-42 39 -13 28Q-4 36 21 31Q48 24 52 11Q75 30 86 3Q86 35 53 39Q14 53 -27 40Q-79 35 -81 -2Z',shade)
  path(c,'M-44 37Q-58 9 -39 -15Q-51 14 -36 39M-9 47Q-18 14 -2 -7Q-14 17 -2 46M43 42Q58 13 36 -15Q51 15 35 43',ink)
  for(let j=0;j<9;j++)cut(c,j%3?shade:light,-24+j*6,-55,8,18,2.3,-3)
  c.restore()
}

/** @param {Press} c */
function firstLetter(c) {
  c.save()
  c.translate(430,817)
  c.rotate(-.075)
  rect(c,ink,-162,-73,327,158)
  rect(c,wash(c,-67,75,cream,'#e8b875','#ffdf9d'),-155,-66,310,143)
  for(let i=0;i<17;i++)for(const y of [-64,70]){
    shape(c,i%2 ? teal : red,[-152+i*18,y+5,-147+i*18,y,-138+i*18,y,-143+i*18,y+5])
  }
  path(c,'M-151 69L0 -23L151 69',null,copper,3)
  path(c,'M-152 -53L0 36L152 -53',cream,copper,4)
  oval(c,oak,0,18,40,42)
  oval(c,ember,0,15,40,41)
  oval(c,red,0,15,34)
  oval(c,claret,0,15,29)
  cut(c,flame,-37,9,58,-25,5,-28)
  star(c,0,15,27,gold,.91)
  star(c,0,15,15,cream,.9)
  c.restore()
}

/** @param {Press} c @param {number} count */
function deck(c,count) {
  path(c,'M-4 857Q406 790 804 843V930H-4Z',wash(c,812,925,'#a45532',oak,ink),ink,10)
  path(c,'M-6 870Q402 805 805 857',null,gold,7)
  path(c,'M-6 882Q402 819 805 870',null,copper,3)
  for(let i=0;i<51;i++){
    const x=11+i*16
    cut(c,i%2 ? '#392235' : '#965037',x,896+12*Math.sin(i*.338),69,-.8,2.5,-5)
  }
  for(let i=0;i<9;i++) {
    const x=34+92*i,y=861+39*((x-445)/410)**2
    oval(c,ink,x,y,12)
    oval(c,copper,x,y,9)
    oval(c,gold,x-2,y-2,6)
    cut(c,oak,x-5,y+3,11,-7,2)
  }
  if(count>=24) firstLetter(c)
  paw(c,251,835,1)
  paw(c,609,821,-1)
}

/** Fig, pilot of the Starling. Full bleed, 800 × 920. Count is the number of finds.
 * @param {Press} c @param {number} count */
export function portrait(c,count) {
  const r=random(602)
  c.save()
  c.beginPath()
  c.rect(0,0,800,920)
  c.clip()
  c.lineCap=c.lineJoin='round'
  coast(c,random(152),count)
  streamers(c,count>=5)
  jacket(c)
  mascot(c,count)
  scarf(c,count>=5)
  deck(c,count)
  for(let i=0;i<4600;i++)rect(c,i%3 ? '#ffe6a52b' : '#020c2429',r(0,800),r(0,920),r(.4,2.5),r(.5,2))
  c.restore()
}
