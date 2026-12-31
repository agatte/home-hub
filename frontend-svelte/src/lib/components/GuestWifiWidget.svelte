<script context="module">
  // Only consume a direct Home Bar handoff once per document, never on
  // reload, history traversal, or a return to Household via the SPA.
  let consumed = false

  function homeBarInvite() {
    const url = new URL(window.location.href)
    if (consumed || url.pathname !== '/quiet-atlas/household' ||
        url.searchParams.get('invite') !== 'wifi' || url.hash !== '#household-guests') return false
    const navigation = /** @type {PerformanceNavigationTiming | undefined} */ (performance.getEntriesByType?.('navigation')[0])
    if (navigation && (navigation.type !== 'navigate' || !new URL(navigation.name).searchParams.has('invite'))) return false
    const bar = new URL(url.origin)
    bar.port = url.protocol === 'https:' ? '8444' : '8001'
    if (document.referrer !== bar.origin + '/') return false
    consumed = true
    return true
  }
</script>

<script>
  import { onDestroy, onMount, tick } from 'svelte'
  import QRCode from 'qrcode'
  import { Wifi } from 'lucide-svelte'
  import { apiGet } from '$lib/api.js'
  import { requestDetail, requestFailure } from '$lib/requestErrors.js'
  import { portal } from '$lib/utils/portal.js'

  export let cardClickable = false
  export let quietAtlas = false
  /** @type {{ configured: boolean, ssid?: string, password?: string, security?: string, qr_payload?: string, guest_app_configured?: boolean } | null} */
  let info = null
  let error = ''
  let invitationError = ''
  let invitationExpires = 0
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let expiryTimer
  let disposed = false
  let version = 0
  let modalOpen = false
  /** @type {HTMLButtonElement | undefined} */
  let trigger
  let qrDataUrl = ''
  let urlQrDataUrl = ''
  let opening = false
  /** @type {HTMLButtonElement | undefined} */
  let closeBtn

  /** @param {KeyboardEvent} e */
  function handleKeydown(e) {
    if (!modalOpen) return
    if (e.key === 'Escape') closeModal()
    if (e.key === 'Tab' && closeBtn) {
      const next = closeBtn.parentElement?.querySelector('button.wifi-link:enabled')
      if (!next || (e.shiftKey && document.activeElement === closeBtn) ||
          (!e.shiftKey && document.activeElement === next)) {
        e.preventDefault()
        if (e.shiftKey && next instanceof HTMLButtonElement) next.focus()
        else closeBtn.focus()
      }
    }
  }

  function clearInvitation() {
    clearTimeout(expiryTimer)
    invitationExpires = 0
    urlQrDataUrl = ''
  }

  function checkExpiry() {
    if (!invitationExpires || Date.now() < invitationExpires) return
    clearInvitation()
    invitationError = 'Guest invitation expired. Request another when you’re ready.'
  }

  function closeModal() {
    modalOpen = false
    trigger?.focus()
    clearInvitation()
    qrDataUrl = ''
  }

  onDestroy(() => {
    disposed = true
    clearInvitation()
  })

  async function fetchInfo() {
    const read = ++version
    try {
      const resp = await apiGet('/api/guest/wifi')
      if (disposed || read !== version) return null
      if (typeof resp?.configured !== 'boolean' || (resp.status !== undefined && resp.status !== 'ok') ||
          (resp.configured && (typeof resp.ssid !== 'string' || !resp.ssid.trim() ||
            typeof resp.qr_payload !== 'string' || !resp.qr_payload.trim()))) {
        error = 'Guest Wi-Fi details are incomplete. Refresh before showing a code.'
      } else {
        info = resp
        error = ''
        return resp
      }
    } catch (failure) {
      const detail = requestDetail(failure, 'Check the connection and refresh.')
      if (disposed || read !== version) return null
      error = 'Couldn’t load guest Wi-Fi. ' + (window.location.pathname.startsWith('/guest')
        ? 'Ask your host to show the Wi-Fi code.' : detail)
    }
    info = null
    return null
  }

  async function drawInvitation(closed) {
    // Count the request and rendering time too. Never issue another invite
    // because the old one expired or the response was lost.
    const started = Date.now()
    let invite
    const controller = new AbortController()
    const deadline = setTimeout(() => controller.abort(), 10000)
    try {
      const reply = await fetch('/api/guest/invite', { method: 'POST', signal: controller.signal })
      if (!reply.ok) {
        const reason = reply.status === 503
          ? 'Check guest access in Network settings. (503)'
          : requestFailure('POST', '/api/guest/invite', reply.status).detail
        invitationError = 'Guest invitation unavailable. ' + reason
        return
      }
      invite = await reply.json()
      if (invite?.status !== 'ok' || typeof invite.join_url !== 'string' ||
          !Number.isSafeInteger(invite.expires_in) || invite.expires_in <= 0 ||
          invite.expires_in * 1000 > 2_147_483_647) throw new Error()
      const url = new URL(invite.join_url)
      if (!['https:', 'http:'].includes(url.protocol) || !/\/join\/[^/]+$/.test(url.pathname)) throw new Error()
    } catch {
      invitationError = 'Couldn’t confirm the guest invitation. ' + (controller.signal.aborted
        ? 'The request timed out. Check guest access before requesting another.'
        : 'Check guest access before requesting another.')
      return
    } finally {
      clearTimeout(deadline)
    }
    try {
      if (closed()) return
      const image = await QRCode.toDataURL(invite.join_url, {
        width: 200,
        margin: 1,
        color: { dark: '#000000', light: '#ffffff' },
      })
      if (closed()) return
      invitationExpires = started + invite.expires_in * 1000
      if (Date.now() >= invitationExpires) return checkExpiry()
      urlQrDataUrl = image
      expiryTimer = setTimeout(checkExpiry, invitationExpires - Date.now())
    } catch {
      invitationError = 'The invitation was created, but HomeHub couldn’t display its code.'
    }
  }

  export async function openModal() {
    if (opening || disposed) return
    const replacing = modalOpen
    const closed = () => disposed || !modalOpen
    opening = true
    qrDataUrl = ''
    clearInvitation()
    invitationError = ''
    try {
      // Refresh on every open so a long-lived kiosk/browser can never reuse
      // stale SSID credentials or a stale WIFI: QR payload.
      const currentInfo = await fetchInfo()
      if (replacing && closed()) return
      if (!currentInfo?.configured || !currentInfo.qr_payload) {
        closeModal()
        if (!disposed && quietAtlas) document.getElementById('wifi-heading')?.scrollIntoView({block:'center'})
        return
      }

      try {
        qrDataUrl = await QRCode.toDataURL(currentInfo.qr_payload, {
          width: 360,
          margin: 1,
          color: { dark: '#000000', light: '#ffffff' },
        })
      } catch {
        qrDataUrl = ''
      }
      if (disposed || (replacing && closed())) {
        qrDataUrl = ''
        return
      }
      modalOpen = true
      await tick()
      if (closed()) return
      closeBtn?.focus()
      const isGuestApp = window.location.pathname.startsWith('/guest')
      if (!isGuestApp && currentInfo.guest_app_configured === true && !closed()) await drawInvitation(closed)
    } finally {
      opening = false
    }
  }

  onMount(() => {
    if (quietAtlas && homeBarInvite()) void openModal()
    else void fetchInfo()
  })
</script>

<div class="wifi-content">
  <div class="wifi-main">
    <div class="wifi-icon">
      <Wifi size={28} strokeWidth={1.5} />
    </div>
    <div class="wifi-text">
      <div class="wifi-title">Guest WiFi</div>
      {#if info?.configured}
        <div class="wifi-ssid">{info.ssid}</div>
      {:else if error}
        <div class="wifi-empty" role="status">{error}</div>
      {:else if info && !info.configured}
        <div class="wifi-empty">Not configured</div>
      {:else}
        <div class="wifi-empty">Loading...</div>
      {/if}
    </div>
  </div>

  {#if info?.configured}
    {#if cardClickable}
      <span class="wifi-link">Show QR &rarr;</span>
    {:else}
      <button type="button" class="wifi-link" bind:this={trigger} aria-disabled={opening} on:click={openModal}>
        Show QR &rarr;
      </button>
    {/if}
  {:else if info && !info.configured}
    <div class="wifi-hint">A guest Wi-Fi code hasn’t been set up for this home.</div>
  {/if}
</div>

<svelte:window on:keydown={handleKeydown} on:focus={checkExpiry} />
<svelte:document on:visibilitychange={checkExpiry} />

{#if modalOpen && info?.configured}
  <div
    class="wifi-modal-backdrop"
    class:hh-portal-surface={quietAtlas}
    class:qa-wifi={quietAtlas}
    use:portal
    on:click|self={closeModal}
    role="presentation"
  >
    <button
      type="button"
      class="wifi-modal-close"
      bind:this={closeBtn}
      on:click={closeModal}
      aria-label="Close guest WiFi"
    >
      ✕
    </button>
    <div class="wifi-modal-content" role="dialog" aria-label="Guest WiFi">
      <div class="wifi-modal-title">Guest WiFi</div>
      {#if qrDataUrl}
        <div class="wifi-modal-subtitle">Scan to join guest Wi-Fi</div>
        <img class="wifi-modal-image" src={qrDataUrl} alt="QR code to join guest WiFi" />
      {:else}
        <div class="wifi-modal-fallback" role="status">{opening ? 'Preparing Wi-Fi code…' : 'HomeHub couldn’t create the Wi-Fi code. Ask your host for connection details.'}</div>
      {/if}
      <dl class="wifi-modal-creds">
        <div class="wifi-modal-cred">
          <dt>Network</dt>
          <dd>{info.ssid}</dd>
        </div>
      </dl>
      {#if urlQrDataUrl}
        <div class="wifi-modal-step2">
          <div class="wifi-modal-step2-label">{qrDataUrl ? 'Then scan once' : 'Scan once'} for drinks, music and lights</div>
          <img class="wifi-modal-image-small" src={urlQrDataUrl} alt="QR code to open the guest app" />
        </div>
      {:else if invitationError && !opening}
        <p role="status">{invitationError}</p>
      {/if}
      {#if info.guest_app_configured === true && !window.location.pathname.startsWith('/guest')}
        <button type="button" class="wifi-link" disabled={opening} on:click={openModal}>
          {opening ? 'Creating invitation…' : urlQrDataUrl ? 'New code for next guest' : 'Retry invitation'}
        </button>
      {/if}
    </div>
  </div>
{/if}

<style>
  .wifi-content {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .wifi-main {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .wifi-icon {
    color: var(--accent);
    flex-shrink: 0;
  }

  .wifi-text {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }

  .wifi-title {
    font-family: var(--font-display);
    font-size: 22px;
    line-height: 1;
    color: var(--text-primary);
  }

  .wifi-ssid {
    font-family: var(--font-body);
    font-size: 13px;
    color: var(--text-secondary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .wifi-empty {
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--text-muted);
  }

  .wifi-hint {
    font-family: var(--font-body);
    font-size: 11px;
    color: var(--text-muted);
    line-height: 1.4;
  }

  .wifi-link {
    appearance: none;
    background: none;
    border: none;
    padding: 0;
    align-self: flex-start;
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--accent);
    cursor: pointer;
    transition: color 0.15s;
  }

  .wifi-link:hover {
    color: var(--text-primary);
  }

  .wifi-modal-backdrop {
    position: fixed;
    inset: 0;
    z-index: 1000;
    background: rgba(0, 0, 0, 0.88);
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 24px;
  }

  .wifi-modal-content {
    background: #fff;
    color: #000;
    border-radius: 20px;
    padding: 32px 36px;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 14px;
    max-width: 440px;
    width: 100%;
    box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5);
  }

  .wifi-modal-title {
    font-family: var(--font-display);
    font-size: 32px;
    line-height: 1;
    text-align: center;
    letter-spacing: 0.02em;
  }

  .wifi-modal-subtitle {
    font-family: var(--font-body);
    font-size: 14px;
    color: #555;
    text-align: center;
  }

  .wifi-modal-image {
    width: 320px;
    height: 320px;
    display: block;
    margin: 4px 0;
  }

  .wifi-modal-fallback {
    font-family: var(--font-body);
    font-size: 13px;
    color: #b00;
    padding: 24px;
  }

  .wifi-modal-creds {
    margin: 4px 0 0;
    width: 100%;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .wifi-modal-cred {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 16px;
    border-top: 1px solid #eee;
    padding-top: 8px;
  }

  .wifi-modal-cred dt {
    font-family: var(--font-body);
    font-size: 12px;
    color: #777;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    margin: 0;
  }

  .wifi-modal-cred dd {
    font-family: var(--font-body);
    font-size: 18px;
    font-weight: 500;
    color: #111;
    margin: 0;
    text-align: right;
    word-break: break-all;
  }

  .wifi-modal-step2 {
    margin-top: 8px;
    padding-top: 14px;
    border-top: 1px solid #eee;
    width: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
  }

  .wifi-modal-step2-label {
    font-family: var(--font-body);
    font-size: 12px;
    color: #777;
    text-transform: uppercase;
    letter-spacing: 0.06em;
  }

  .wifi-modal-image-small {
    width: 160px;
    height: 160px;
    display: block;
  }

  .wifi-modal-close {
    position: fixed;
    top: 16px;
    right: 16px;
    z-index: 1001;
    width: 48px;
    height: 48px;
    border-radius: 50%;
    background: rgba(0, 0, 0, 0.7);
    color: #fff;
    border: 2px solid rgba(255, 255, 255, 0.4);
    font-size: 22px;
    line-height: 1;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: background 0.15s, transform 0.15s;
  }

  .wifi-modal-close:hover {
    background: rgba(0, 0, 0, 0.9);
    transform: scale(1.05);
  }

  /* Portaled owner dialog shares shell tokens without inheriting owner chrome. */
  .qa-wifi {background:rgba(12,18,16,.82);backdrop-filter:blur(12px);overflow:auto;}
  .qa-wifi .wifi-modal-content {background:var(--hh-card-background);color:var(--hh-ink);border:1px solid var(--hh-line);border-radius:var(--hh-radius-panel);font-family:var(--hh-font);max-height:calc(100dvh - 48px);overflow:auto;box-sizing:border-box;}
  .qa-wifi .wifi-modal-content > * {flex-shrink:0}
  .qa-wifi .wifi-modal-content {overscroll-behavior:contain}
  .qa-wifi .wifi-link {
    min-height:44px;width:100%;align-self:center;border:1px solid var(--hh-line);
    border-radius:12px;background:var(--hh-control);color:var(--hh-accent);
    font:600 15px/1.3 var(--hh-font);padding:10px 12px;text-align:center
  }
  .qa-wifi .wifi-link:focus-visible {outline:3px solid var(--hh-focus);outline-offset:2px}
  .qa-wifi .wifi-link:disabled {opacity:.72}
  .qa-wifi .wifi-modal-content {padding:clamp(16px,3dvh,28px);gap:clamp(8px,1.4dvh,14px)}
  .qa-wifi .wifi-modal-step2 {margin-top:0;padding-top:10px}
  .qa-wifi .wifi-modal-step2-label {text-align:center;text-transform:none;letter-spacing:normal;font-size:15px}
  .qa-wifi .wifi-modal-image {width:clamp(160px,30dvh,300px)}
  .qa-wifi .wifi-modal-image-small {width:clamp(144px,21dvh,200px)}
  @media(max-height:650px) {
    .qa-wifi .wifi-modal-title {font-size:25px}
    .qa-wifi .wifi-modal-image {margin:0}
    .qa-wifi .wifi-modal-cred {padding-top:4px}
    .qa-wifi .wifi-modal-step2 {padding-top:6px;gap:5px}
  }
  .qa-wifi .wifi-modal-title {font-family:var(--hh-display);color:var(--hh-ink);}
  .qa-wifi .wifi-modal-subtitle,.qa-wifi .wifi-modal-cred dt,.qa-wifi .wifi-modal-step2-label {color:var(--hh-muted);font-family:var(--hh-font);}
  .qa-wifi .wifi-modal-cred dd {color:var(--hh-ink);font-family:var(--hh-font);}
  .qa-wifi .wifi-modal-cred,.qa-wifi .wifi-modal-step2 {border-color:var(--hh-line);}
  .qa-wifi .wifi-modal-image,.qa-wifi .wifi-modal-image-small {background:#fff;padding:8px;border-radius:8px;max-width:100%;height:auto;aspect-ratio:1;box-sizing:border-box;}
  .qa-wifi .wifi-modal-close {background:var(--hh-control);color:var(--hh-ink);border:1px solid var(--hh-line);}
  .qa-wifi .wifi-modal-close:focus-visible {outline:3px solid var(--hh-focus);outline-offset:3px;}
  .qa-wifi .wifi-modal-fallback {color:#ffb5a5;}
  @media (max-width: 480px) {
    .wifi-modal-backdrop {
      padding: 12px;
    }
    .wifi-modal-image {
      width: 260px;
      height: 260px;
    }
    .wifi-modal-content {
      padding: 24px 20px;
    }
    .qa-wifi .wifi-modal-content {max-height:calc(100dvh - 24px);}
  }
</style>
