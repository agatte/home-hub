export const ownerLockChannelName = 'homehub-owner-session'
export const ownerLockEvent = 'homehub-owner-locked'

export function notifyOwnerLocked() {
  window.dispatchEvent(new Event(ownerLockEvent))
  try {
    const channel = new BroadcastChannel(ownerLockChannelName)
    channel.postMessage('locked')
    channel.close()
  } catch { /* An authorized cache is also gated by periodic owner reads. */ }
}

/** Subscribe for this tab and other owner windows. @param {() => void} clear */
export function observeOwnerLock(clear) {
  window.addEventListener(ownerLockEvent, clear)
  /** @type {BroadcastChannel | undefined} */
  let channel
  try {
    channel = new BroadcastChannel(ownerLockChannelName)
    channel.onmessage = event => { if (event.data === 'locked') clear() }
  } catch { /* Same-window events and server checks remain active. */ }
  return () => {
    window.removeEventListener(ownerLockEvent, clear)
    channel?.close()
  }
}