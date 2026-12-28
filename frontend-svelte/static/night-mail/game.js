import { lanternIsles } from './isles.js'
import { saveKey } from './voyage.js'

lanternIsles({
  read: () => JSON.parse(localStorage.getItem(saveKey) || 'null'),
  keep: book => localStorage.setItem(saveKey, JSON.stringify(book))
})
