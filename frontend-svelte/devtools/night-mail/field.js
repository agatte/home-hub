import { lanternIsles } from '../../static/night-mail/isles.js'
import { launch } from '../../static/night-mail/post/listening.js'
import { el } from '../../static/night-mail/post/controls.js'
import { refreshSky } from './sky-pull.js'
import { localPosition } from './here.js'

// One file, two illustrated pages. The saved DOM keeps the trip, the
// island game and any open letter alive without writing to the device.
// Only one page's styles, controls and animation loop are active.
const desk = document.body
const back = document.createElement('body')
const template = el('island-page',HTMLTemplateElement)
back.append(template.content)
const sheet = el('island-sheet',HTMLStyleElement)
const chart = el('desk-sheet',HTMLStyleElement)
const link = el('night-mail',HTMLAnchorElement)
const title = document.title

function switchTo(islands) {
  sheet.media = islands ? 'all' : 'not all'
  chart.media = islands ? 'not all' : 'all'
  document.body = islands ? back : desk
  document.title = islands ? 'Night Mail · The Lantern Isles' : title
}

function connect({ suspend, resume, sail }) {
  let isles, book = null
  link.hidden = false
  link.onclick = e => {
    e.preventDefault()
    suspend()
    switchTo(true)
    if (isles) {
      isles.resume()
      return
    }
    isles = lanternIsles({
      read: () => book,
      keep(value) { book = value }
    })
    el('start').focus()
    if (!sail) {
      el('listening-post').hidden = true
      el('sixth-letter').hidden = true
    }
    for (const id of ['home','listening-post','sixth-letter']) {
      el(id).onclick = event => {
        event.preventDefault()
        isles.suspend()
        switchTo(false)
        resume()
        link.focus({preventScroll:true})
        if (id !== 'home') sail()
      }
    }
  }
}

launch(refreshSky, {
  locate: localPosition(window),
  desk: connect, away: () => document.body !== desk,
  noChart: () => connect({suspend() {}, resume() {}, sail: null})
})
