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