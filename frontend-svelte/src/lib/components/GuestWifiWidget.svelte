<script>
  import { onMount, tick } from 'svelte'
  import QRCode from 'qrcode'
  import { Wifi } from 'lucide-svelte'
  import { apiGet } from '$lib/api.js'
  import { portal } from '$lib/utils/portal.js'

  export let cardClickable = false
  export let quietAtlas = false
  /** @type {{ configured: boolean, ssid?: string, password?: string, security?: string, qr_payload?: string, guest_app_configured?: boolean } | null} */
  let info = null
  let error = false
  let modalOpen = false
  let qrDataUrl = ''
  let urlQrDataUrl = ''
  let opening = false
  /** @type {HTMLButtonElement | undefined} */
  let closeBtn

  /** @param {KeyboardEvent} e */
  function handleKeydown(e) {
    if (e.key === 'Escape' && modalOpen) modalOpen = false
  }

  async function fetchInfo() {
    try {
      const resp = await apiGet('/api/guest/wifi')
      info = resp
      error = false
      return resp
    } catch {
      info = null
      error = true
      return null
    }
  }

  export async function openModal() {
    if (opening) return
    opening = true
    urlQrDataUrl = ''
    try {
      // Refresh on every open so a long-lived kiosk/browser can never reuse
      // stale SSID credentials or a stale WIFI: QR payload.
      const currentInfo = await fetchInfo()
      if (!currentInfo?.configured || !currentInfo.qr_payload) return

      try {
        qrDataUrl = await QRCode.toDataURL(currentInfo.qr_payload, {
          width: 360,
          margin: 1,
          color: { dark: '#000000', light: '#ffffff' },
        })
      } catch {
        qrDataUrl = ''
      }
      const isGuestApp = window.location.pathname.startsWith('/guest')
      if (!isGuestApp && currentInfo.guest_app_configured) {
        try {
          const response = await fetch('/api/guest/invite', { method: 'POST' })
          const invite = response.ok ? await response.json() : null
          if (invite?.join_url) {
            urlQrDataUrl = await QRCode.toDataURL(invite.join_url, {
              width: 200,
              margin: 1,
              color: { dark: '#000000', light: '#ffffff' },
            })
          }
        } catch {
          urlQrDataUrl = ''
        }
      }
      modalOpen = true
      await tick()
      closeBtn?.focus()
    } finally {
      opening = false
    }
  }

  onMount(() => {
    fetchInfo()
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
        <div class="wifi-empty">Service unavailable</div>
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
      <button type="button" class="wifi-link" on:click={openModal}>
        Show QR &rarr;
      </button>
    {/if}
  {:else if info && !info.configured}
    <div class="wifi-hint">Set GUEST_WIFI_SSID + GUEST_WIFI_PASSWORD in .env</div>
  {/if}
</div>

<svelte:window on:keydown={handleKeydown} />

{#if modalOpen && info?.configured}
  <div
    class="wifi-modal-backdrop"
    class:hh-portal-surface={quietAtlas}
    class:qa-wifi={quietAtlas}
    use:portal
    on:click|self={() => (modalOpen = false)}
    role="presentation"
  >
    <button
      type="button"
      class="wifi-modal-close"
      bind:this={closeBtn}
      on:click={() => (modalOpen = false)}
      aria-label="Close guest WiFi"
    >
      ✕
    </button>
    <div class="wifi-modal-content" role="dialog" aria-label="Guest WiFi">
      <div class="wifi-modal-title">Guest WiFi</div>
      <div class="wifi-modal-subtitle">Scan to join guest Wi-Fi</div>
      {#if qrDataUrl}
        <img class="wifi-modal-image" src={qrDataUrl} alt="QR code to join guest WiFi" />
      {:else}
        <div class="wifi-modal-fallback">Could not generate QR code.</div>
      {/if}
      <dl class="wifi-modal-creds">
        <div class="wifi-modal-cred">
          <dt>Network</dt>
          <dd>{info.ssid}</dd>
        </div>
      </dl>
      {#if urlQrDataUrl}
        <div class="wifi-modal-step2">
          <div class="wifi-modal-step2-label">Then scan once for drinks, music and lights</div>
          <img class="wifi-modal-image-small" src={urlQrDataUrl} alt="QR code to open the guest app" />
        </div>
      {:else if info.guest_app_configured && !window.location.pathname.startsWith('/guest') && !opening}
        <p role="status">Guest invitation unavailable. Wi-Fi still works.</p>
      {/if}
      {#if info.guest_app_configured && !window.location.pathname.startsWith('/guest')}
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
