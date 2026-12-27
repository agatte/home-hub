import { writable } from 'svelte/store'

export const page = writable({ url: new URL('https://homehub.invalid/'), params: { groupId: '' } })
